# Created by @shuklaji

"""Owner-only Telegram Rich Message control panel."""

import asyncio
import csv
import re
from pathlib import PurePath

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InputRichBlockBlockQuotation,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockTable,
    InputRichMessage,
    Message,
    ReplyKeyboardMarkup, ReplyKeyboardRemove, KeyboardButton,
    KeyboardButtonRequestChat, KeyboardButtonRequestUsers,
    RichBlockTableCell,
    RichMessageButton,
    RichTextCustomEmoji,
    RichTextUrl,
)
from telethon.tl.types import User

from core.listener import DEFAULT_QUESTION_FORMAT
from handlers.csv_import import parse_csv

MENU = {
    "preview": ("Start Preview", "▶", "5870921127685001066", "success"),
    "stop": ("Emergency Stop", "🛑", "5213125716408808971", "danger"),
    "hosts": ("Quiz Hosts", "⭐️", "6086888571707339638", "primary"),
    "groups": ("Groups", "👥", "6311899902595047244", "primary"),
    "settings": ("Settings", "⚙", "6215316464748995732", "primary"),
    "fixed": ("Fixed Terms", "🔎", "5818687127000452892", "primary"),
    "csv": ("Upload CSV", "🗂", "5766994197705921104", "primary"),
    "banks": ("Question Banks", "🔎", "5818687127000452892", "primary"),
    "context": ("Event Context", "🔄", "6215242857599477683", "primary"),
    "test": ("Test Question", "👀", "6215345988354187078", "primary"),
    "phone_login": ("Login by Phone", "📸", "6217445123555336373", "primary"),
    "session": ("Login & Session", "📸", "6217445123555336373", "primary"),
    "status": ("Status & Logs", "📊", "5870930636742595124", "primary"),
    "help": ("Help", "ℹ️", "6215374700210561803", "primary"),
    "health": ("Health Check", "💚", "6201713259645507075", "primary"),
    "format": ("Question Format", "⚙", "6215316464748995732", "primary"),
    "home": ("Back", "◀️", "5877629862306385808", "link"),
    "confirm": ("Confirm", "✅", "5357069174512303778", "success"),
    "cancel": ("Cancel", "✖️", "5974083768233760323", "danger"),
}
HOME = (
    "preview", "stop", "hosts", "groups", "csv", "banks", "context",
    "test", "session", "status", "format", "health", "help", "fixed", "settings",
)
ACTION_STYLES = {
    "pick_group": ("👥", "6311899902595047244", "primary"),
    "pick_hosts": ("⭐️", "6086888571707339638", "primary"),
    "add_host": ("➕", "6215170388616291021", "success"),
    "add_group": ("➕", "6215170388616291021", "success"),
    "add_answer": ("➕", "6215170388616291021", "success"),
    "remove_host": (None, None, "danger"),
    "reply": ("▶️", "6102907657260114249", "primary"),
    "delete_bank": (None, None, "danger"),
    "delete_answer": (None, None, "danger"),
    "set_format": ("✏️", "6086830628303545708", "primary"),
    "reset_format": ("🔄", "6217268849507573473", "primary"),
    "set_context": ("✏️", "6086830628303545708", "primary"),
    "clear_context": ("🔄", "6217268849507573473", "primary"),
    "raw_logs": ("📋", "5312445916005826522", "primary"),
    "logs": ("📋", "5312445916005826522", "primary"),
    "ping": ("📡", "6019336759140165949", "primary"),
    "refresh_health": ("🔄", "6217268849507573473", "success"),
}
ACTION_LABELS = {
    "raw_logs": "Raw JSON Logs", "pick_group": "Select Group", "pick_hosts": "Select Hosts",
    "clear_context": "Clear Context", "logs": "Recent Logs", "ping": "Telegram Ping",
    "refresh_health": "Run Check", "reset_format": "Reset Default",
}
ACTIONS = {
    "add_host": ("Add Host", "Send @username or USER_ID for the selected group. Legacy GROUP_ID USER_ID also works."),
    "remove_host": ("Remove Host", "Send USER_ID for the selected group. Legacy GROUP_ID USER_ID also works."),
    "add_group": ("Add Group", "Send the group ID, @username or username. Use /dialogs to list accessible groups."),
    "reply": ("Enable Group Replies", "Send GROUP_ID only if the organizer has authorized automated replies."),
    "add_answer": ("Add Q&A", "Send Q: question and A: answer on separate lines."),
    "delete_bank": ("Delete Bank", "Send BANK_ID."),
    "delete_answer": ("Delete Answer", "Send ENTRY_ID. Test Question displays entry IDs."),
    "set_format": ("Change Format", "Send the prefix as it appears in the group. "
                   "Use {n} for the question number. Separate alternatives with |. "
                   "Example: Ques {n}: | Question:"),
    "set_context": ("Set Context", "Send CATEGORY followed by EVENT_VERSION."),
}
SCREENS = {
    "hosts": ("/admins", ("add_host", "pick_hosts", "remove_host")),
    "groups": ("/admins", ("add_group", "pick_group", "reply")),
    "banks": ("/listcsv", ("add_answer", "delete_bank", "delete_answer")),
    "context": ("/context", ("set_context", "clear_context")),
    "status": ("/status", ("health", "logs", "ping")),
    "logs": ("/logs", ("raw_logs",)),
    "ping": ("/ping", ()),
    "help": ("/help", ()),
}
INPUT_COMMANDS = {
    "remove_host": "/deladmin", "add_group": "/setgroup", "add_answer": "/addans",
    "delete_bank": "/delcsv", "delete_answer": "/delans", "set_context": "/context", "test": "/test",
}


def emoji(icon, identifier):
    return RichTextCustomEmoji(custom_emoji_id=identifier, alternative_text=icon)


def rich_button(key):
    if key.startswith("select_group:"):
        return RichMessageButton(text="Select " + key.split(":", 1)[1], style="primary", callback_data="qb:" + key)
    if key in MENU:
        label, icon, identifier, style = MENU[key]
    else:
        label = ACTIONS[key][0] if key in ACTIONS else ACTION_LABELS[key]
        icon, identifier, style = ACTION_STYLES[key]
    text = [emoji(icon, identifier), f" {label}"] if identifier else label
    return RichMessageButton(text=text, style=style, callback_data=f"qb:{key}")


def article(title, body="", actions=(), *, rows=(), contact=None, show_credit=False):
    blocks = [InputRichBlockSectionHeading(text=[emoji("🚀", "5866355487255039002"), " Quizbot"], size=1),
              InputRichBlockSectionHeading(text=title, size=2)]
    if show_credit:
        blocks.append(InputRichBlockBlockQuotation(blocks=[InputRichBlockParagraph(text=[
            "Created by ", RichTextUrl(text="@shuklaji", url="https://t.me/shuklaji"),
        ])]))
    if body:
        blocks.extend(InputRichBlockParagraph(text=body[offset:offset + 3000])
                      for offset in range(0, len(body), 3000))
    if rows:
        cells = [[RichBlockTableCell(text=value, align="left", valign="middle", is_header=i == 0)
                  for value in row] for i, row in enumerate(rows)]
        blocks.append(InputRichBlockTable(cells=cells, is_bordered=True, is_striped=True))
    for i in range(0, len(actions), 2):
        blocks.append(InputRichBlockButtons(buttons=[rich_button(key) for key in actions[i:i + 2]]))
    if contact:
        blocks.append(InputRichBlockButtons(buttons=[RichMessageButton(
            text="Contact Manager", url=contact, style="primary")]))
    return InputRichMessage(blocks=blocks, skip_entity_detection=True)


class Panel:
    def __init__(self, bot, commands, manager_url, *, user_id=None, has_access=None, phone_login=None):
        self.bot = bot
        self.commands = commands
        self.owner = commands.owner if user_id is None else user_id
        self.has_access = has_access
        self.phone_login = phone_login
        self.manager_url = manager_url
        self.message_id = None
        self.input_mode = None
        self.pending = None
        self.dialog_offset = 0
        self.latest_preview = ""
        self.showing_home = False
        self.lock = asyncio.Lock()

    def authorized(self, chat, user):
        return (
            chat.type == "private" and user is not None and user.id == chat.id == self.owner
            and (self.has_access is None or self.has_access(self.owner))
        )

    async def render(self, title="Control Panel", body="", actions=HOME, *, rows=()):
        self.showing_home = actions == HOME
        if self.showing_home and self.latest_preview:
            body = f"{body}\n\nLatest private preview\n{self.latest_preview}" if body else self.latest_preview
        content = article(title, body, actions, rows=rows, show_credit=self.showing_home)
        if self.message_id is not None:
            try:
                await self.bot.edit_message_text(chat_id=self.owner, message_id=self.message_id,
                                                 rich_message=content)
                return
            except TelegramBadRequest as exc:
                if "message is not modified" in exc.message.lower():
                    return
                if "message to edit not found" not in exc.message.lower():
                    raise
        message = await self.bot.send_rich_message(chat_id=self.owner, rich_message=content,
                                                   protect_content=False)
        self.message_id = message.message_id

    async def execute(self, command, argument=""):
        from handlers.commands import Commands
        if isinstance(self.commands, Commands):
            return await self.commands.execute(command, argument, authorized=lambda:
                self.has_access is None or self.has_access(self.owner))
        return await self.commands.execute(command, argument)

    async def publish_preview(self, text, generation):
        async with self.lock:
            listener = self.commands.listener
            if listener.mode != "preview" or listener.generation != generation:
                return
            self.latest_preview = text
            if self.showing_home:
                await self.render()

    async def health(self):
        with self.commands.storage.connect() as db:
            db.execute("SELECT 1").fetchone()
        try:
            async with asyncio.timeout(5):
                account = await self.commands.client.get_me()
                if account is None or getattr(account, "bot", False):
                    raise ValueError("Session needs authentication")
                ping = await self.execute("/ping")
        except Exception as exc:
            ping = f"Unavailable ({type(exc).__name__})"
        listener = self.commands.listener
        return (
            ("Check", "Result"), ("Database", "Available"), ("Telegram RPC", ping),
            ("Monitoring", listener.mode), ("Event context", self.commands.context_label()),
        )

    async def on_callback(self, callback):
        message = callback.message
        if not isinstance(message, Message) or not self.authorized(message.chat, callback.from_user):
            await callback.answer("You’re not allowed to use this bot", show_alert=True)
            return
        arrival_generation = getattr(self.commands.listener, "generation", 0)
        if callback.data == "qb:stop":
            # Apply emergency stop before network I/O or a long-running panel action.
            self.commands.listener.activate("stopped")
        await callback.answer()
        async with self.lock:
            if not self.authorized(message.chat, callback.from_user):
                return
            key = callback.data.removeprefix("qb:")
            if key in {"preview", "confirm"} and arrival_generation != self.commands.listener.generation:
                return
            if message.message_id != self.message_id:
                return
            try:
                await self.navigate(key)
            except (ValueError, csv.Error):
                await self.render("Check the supplied values", actions=("home",))
            except Exception as exc:
                self.commands.log.event("panel_error", error_type=type(exc).__name__)
                await self.render("Action unavailable", "Check Health Check or try again.", ("health", "home"))

    async def navigate(self, key):
        if self.phone_login and self.input_mode == "phone_login":
            await self.phone_login.cancel()
        if self.input_mode in {"pick_group", "pick_hosts"}:
            await self.restore_keyboard()
        previous = self.pending
        self.pending = None
        self.input_mode = None
        if key.startswith("select_group:"):
            await self.submit("add_group", key.split(":", 1)[1])
        elif key in {"home", "cancel"}:
            await self.render(body=(
                "Welcome to Quizbot\n\n"
                "Connect your Telegram account from Login & Session, then configure Groups and Quiz Hosts. "
                "Upload your verified CSV question bank and use Test Question to check retrieval.\n\n"
                "Start Preview displays matched answers privately here. Enable Group Replies from Groups "
                "when the organizer authorizes automated participation.\n\n"
                "Use Question Format to change question prefixes, Event Context to choose an edition, "
                "and Health Check to inspect connectivity. Emergency Stop pauses monitoring immediately."
            ))
        elif key == "confirm" and previous:
            await self.render("Action complete", await self.execute(*previous), ("home",))
        elif key in {"preview", "stop"}:
            result = await self.execute("/start" if key == "preview" else "/stop")
            await self.render("Monitoring", result, HOME)
        elif key == "raw_logs":
            await self.render("Raw JSON Logs", await self.execute("/logs", "raw"), ("home",))
        elif key == "settings":
            await self.render("Settings", await self.execute("/status"), ("groups", "hosts", "format", "context", "home"))
        elif key in {"pick_group", "pick_hosts"}:
            if key == "pick_hosts" and self.commands.storage.selected_group() is None:
                await self.render("Set Group first", actions=("groups", "home"))
                return
            self.input_mode = key
            request = (KeyboardButton(text="Select Group", request_chat=KeyboardButtonRequestChat(
                request_id=4101, chat_is_channel=False, request_title=True, request_username=True))
                if key == "pick_group" else KeyboardButton(text="Select Hosts", request_users=KeyboardButtonRequestUsers(
                    request_id=4102, user_is_bot=False, max_quantity=10, request_name=True, request_username=True)))
            try:
                message = await self.bot.send_rich_message(chat_id=self.owner,
                    rich_message=article("Telegram selection", "Use the selection keyboard below.", ("cancel",)),
                    reply_markup=ReplyKeyboardMarkup(keyboard=[[request]], resize_keyboard=True, one_time_keyboard=True),
                    protect_content=False)
                self.message_id = message.message_id
            except TelegramBadRequest:
                self.input_mode = "add_group" if key == "pick_group" else "add_host"
                await self.render("Selection unavailable", "Enter a username or ID. /dialogs lists accessible groups.", ("cancel",))
        elif key == "fixed":
            self.input_mode = "fixed"
            await self.render("Fixed Terms", "Upload your terms CSV with question and answer headers. "
                              "Use aliases for abbreviations. Delete any bank from Question Banks → Delete Bank.",
                              ("banks", "cancel"))
        elif key in SCREENS:
            command, actions = SCREENS[key]
            title = MENU[key][0] if key in MENU else ACTION_LABELS[key]
            await self.render(title, await self.execute(command), (*actions, "home"))
        elif key in {"health", "refresh_health"}:
            await self.render("Health Check", actions=("refresh_health", "home"), rows=await self.health())
        elif key == "phone_login" and self.phone_login:
            self.input_mode = "phone_login"
            prompt = await self.phone_login.begin()
            if self.phone_login.stage is None:
                self.input_mode = None
            await self.render("Login by Phone", prompt, ("cancel",))
        elif key == "session":
            try:
                async with asyncio.timeout(5):
                    account = await self.commands.client.get_me()
                connected = account is not None and not getattr(account, "bot", False)
            except Exception:
                connected = False
            status = "Connected" if connected else "Session needs setup or is unavailable"
            actions = ("phone_login", "health", "home") if self.phone_login else ("health", "home")
            await self.render("Login & Session", status, actions)
        elif key in {"format", "reset_format"}:
            listener = self.commands.listener
            if key == "reset_format":
                listener.set_question_format(DEFAULT_QUESTION_FORMAT)
            await self.render("Question Format", f"Active: {listener.question_format}",
                              ("set_format", "reset_format", "home"))
        elif key == "clear_context":
            await self.render("Event Context", await self.execute("/context", "clear"), ("context", "home"))
        elif key in ACTIONS or key in {"csv", "test"}:
            title, prompt = (ACTIONS[key] if key in ACTIONS else
                             (MENU[key][0], {"csv": "Send a UTF-8 CSV as a Telegram document.",
                                             "test": "Send the question to test."}[key]))
            self.input_mode = key
            await self.render(title, prompt, ("cancel",))
        else:
            await self.render()

    async def on_message(self, message):
        if message.chat.type != "private":
            return
        if not self.authorized(message.chat, message.from_user):
            if message.text in {"/start", "/help"}:
                content = article(
                    [emoji("✋", "6215291760097109341"), " You’re not allowed to use this bot"],
                    contact=self.manager_url,
                )
                await self.bot.send_rich_message(chat_id=message.chat.id, rich_message=content)
            return
        async with self.lock:
            if not self.authorized(message.chat, message.from_user):
                return
            try:
                shared_chat = getattr(message, "chat_shared", None)
                shared_users = getattr(message, "users_shared", None)
                if self.input_mode == "pick_group" and shared_chat and shared_chat.request_id == 4101:
                    await self.restore_keyboard()
                    await self.submit("add_group", str(shared_chat.chat_id))
                    return
                if self.input_mode == "pick_hosts" and shared_users and shared_users.request_id == 4102:
                    group = self.commands.storage.selected_group()
                    ids = sorted({user.user_id for user in shared_users.users})
                    if not group or not ids or any(user <= 0 for user in ids):
                        raise ValueError("Select valid hosts")
                    membership = [await self.host_membership(group, user) for user in ids]
                    await self.restore_keyboard()
                    self.pending = ("/addhosts", f"{group} " + " ".join(map(str, ids)))
                    self.input_mode = None
                    await self.render("Confirm hosts", f"Group {group}\nHost IDs: {ids}\n" + "\n".join(membership), ("confirm", "cancel"))
                    return
                if message.text in {"/dialogs", "/nextgroups"}:
                    if message.text == "/dialogs":
                        self.dialog_offset = 0
                    dialogs = [d async for d in self.commands.client.iter_dialogs() if d.is_group]
                    page = dialogs[self.dialog_offset:self.dialog_offset + 10]
                    self.dialog_offset += 10
                    self.input_mode = "add_group"
                    await self.render("Accessible groups", "\n".join(f"{d.id}  {d.title}" for d in page)
                                      + "\nSelect a group below. /nextgroups shows the next page.",
                                      (*tuple(f"select_group:{d.id}" for d in page), "cancel"))
                    return
            except Exception as exc:
                self.commands.log.event("selection_error", error_type=type(exc).__name__)
                await self.render("Selection unavailable", "Verify userbot access or enter an ID or username.", ("groups", "hosts", "cancel"))
                return
            mode = self.input_mode
            if mode == "phone_login" and message.text not in {"/start", "/help", "/cancel"}:
                deletion_failed = False
                try:
                    await self.bot.delete_message(chat_id=message.chat.id, message_id=message.message_id)
                except Exception:
                    deletion_failed = True
                # A cosmetic progress edit must not prevent the Telegram request.
                try:
                    await self.render("Login by Phone", "Contacting Telegram… Please wait.", ("cancel",))
                except TelegramBadRequest:
                    pass
                result = await self.phone_login.submit(message.text or "")
                if deletion_failed:
                    result += "\nYour input message could not be deleted. Delete it manually."
                if self.phone_login.stage is None:
                    self.input_mode = None
                await self.render("Login by Phone", result,
                                  ("cancel",) if self.input_mode else ("session", "home"))
                return
            if mode == "phone_login" and message.text == "/cancel":
                await self.navigate("cancel")
                return
            if message.text in {"/start", "/help"} or mode is None:
                if message.text in {"/start", "/help"}:
                    if message.text == "/start":
                        self.message_id = None
                    await self.navigate("help" if message.text == "/help" else "home")
                return
            try:
                if mode in {"csv", "fixed"}:
                    await self.import_csv(message)
                elif message.text:
                    await self.submit(mode, message.text.strip())
            except (ValueError, csv.Error):
                await self.render("Invalid input", "Check the format and try again, or cancel.", ("cancel",))
            except Exception as exc:
                self.commands.log.event("panel_input_error", error_type=type(exc).__name__)
                await self.render("Action unavailable", "Check Health Check or try again.", ("health", "home"))

    async def host_membership(self, group, user):
        try:
            await self.commands.client.get_permissions(int(group), int(user))
            return "Membership verified"
        except Exception as exc:
            if type(exc).__name__ == "UserNotParticipantError":
                raise ValueError("Host is not a member of the selected group") from None
            return "Membership could not be verified"

    async def restore_keyboard(self):
        message = await self.bot.send_rich_message(chat_id=self.owner,
            rich_message=article("Selection received"), reply_markup=ReplyKeyboardRemove(), protect_content=False)
        self.message_id = message.message_id

    async def import_csv(self, message):
        document = message.document
        if not document or PurePath(document.file_name or "").suffix.lower() != ".csv":
            raise ValueError("Expected a CSV document")
        if document.file_size is None or document.file_size > 20 * 1024 * 1024:
            raise ValueError("CSV exceeds Telegram Bot API download limit")
        stream = await self.bot.download(document)
        entries = await asyncio.to_thread(parse_csv, stream.getvalue())
        if not self.authorized(message.chat, message.from_user):
            return
        name = PurePath(document.file_name).name
        if self.input_mode == "fixed":
            name = "[Fixed Terms] " + name
        bank, count, duplicates, conflicts = await asyncio.to_thread(self.commands.banks.add, name, entries)
        self.input_mode = None
        await self.render("Import complete", actions=("banks", "home"), rows=(
            ("Result", "Value"), ("Bank ID", str(bank)), ("Saved", str(count)),
            ("Duplicates", str(duplicates)), ("Conflicts", ", ".join(map(str, conflicts))[:1000] or "None"),
        ))

    async def submit(self, mode, argument):
        if mode == "add_group":
            from telethon import utils
            from telethon.tl.types import Channel, Chat
            reference = int(argument) if argument.lstrip("-").isdigit() else argument.lstrip("@")
            entity = await self.commands.client.get_entity(reference)
            if not isinstance(entity, (Channel, Chat)) or (isinstance(entity, Channel) and not entity.megagroup):
                raise ValueError("Select an accessible group")
            await self.commands.client.get_permissions(entity, "me")
            self.pending = ("/selectgroup", str(utils.get_peer_id(entity)))
            self.input_mode = None
            await self.render("Confirm group", entity.title, ("confirm", "cancel"))
            return
        if mode in {"add_host", "remove_host"} and len(argument.split()) == 1:
            selected = self.commands.storage.selected_group()
            if selected is None:
                raise ValueError("Set Group first")
            argument = f"{selected} {argument}"
        if mode == "remove_host":
            group, host = argument.split()
            if not host.isdigit():
                entity = await self.commands.client.get_entity("@" + host.lstrip("@"))
                if not isinstance(entity, User) or entity.bot:
                    raise ValueError("Expected a Telegram user")
                argument = f"{group} {entity.id}"
        if mode == "set_format":
            self.commands.listener.set_question_format(argument)
            await self.navigate("format")
            return
        if mode == "add_host":
            group, host = argument.split()
            if not host.isdigit():
                host = "@" + host.lstrip("@")
            if host.startswith("@"):
                if not re.fullmatch(r"@[A-Za-z0-9_]+", host):
                    raise ValueError("Invalid username")
                entity = await self.commands.client.get_entity(host)
                if not isinstance(entity, User) or entity.bot:
                    raise ValueError("Expected a Telegram user")
                host = str(entity.id)
            if int(group) not in self.commands.listener.hosts or int(host) <= 0:
                raise ValueError("Expected a configured group and valid user")
            self.pending = ("/addadmin", f"{group} {host}")
            membership = await self.host_membership(group, host)
            summary = f"Add user {host} as a quiz host for {group}?\n{membership}"
        elif mode == "reply":
            group = int(argument)
            if not self.commands.listener.hosts.get(group):
                raise ValueError("Expected a group with an authorized host")
            self.pending = ("/start", f"reply {group}")
            summary = f"Confirm the organizer authorized automated replies in {group}."
        elif mode in {"delete_bank", "delete_answer"}:
            self.pending = (INPUT_COMMANDS[mode], str(int(argument)))
            summary = f"{ACTIONS[mode][0]} {argument}?"
        else:
            result = await self.execute(INPUT_COMMANDS[mode], argument)
            self.input_mode = None
            await self.render("Result", result, ("home",))
            return
        self.input_mode = None
        await self.render("Confirm action", summary, ("confirm", "cancel"))


class PanelRouter:
    def __init__(self, bot, commands, manager_url, phone_login=None):
        self.bot = bot
        self.commands = commands
        self.manager_url = manager_url
        self.sudo = commands.storage.sudo_users()
        self.owner = Panel(bot, commands, manager_url, phone_login=phone_login)
        self.operators = {}

    def panel_for(self, user_id):
        if user_id == self.owner.owner:
            return self.owner
        if user_id not in self.sudo:
            return self.owner  # Reuse the owner's access denial view.
        if user_id not in self.operators:
            self.operators[user_id] = Panel(
                self.bot, self.commands, self.manager_url,
                user_id=user_id, has_access=self.sudo.__contains__,
            )
        return self.operators[user_id]

    async def message(self, message):
        if message.chat.type != "private" or message.from_user is None:
            return
        user_id = message.from_user.id
        if user_id == self.owner.owner and self.owner.input_mode == "phone_login":
            await self.owner.on_message(message)
            return
        parts = (message.text or "").split(maxsplit=1)
        command = parts[0].casefold() if parts else ""
        if command not in {"/addsudo", "/rmsudo"}:
            await self.panel_for(user_id).on_message(message)
            return
        if not self.owner.authorized(message.chat, message.from_user):
            return
        async with self.owner.lock:
            result = self.change_sudo(command, parts[1] if len(parts) == 2 else "")
            await self.owner.render(body=result)

    def change_sudo(self, command, argument):
        if not re.fullmatch(r"[1-9][0-9]{0,15}", argument) or int(argument) >= 2**52:
            return f"Usage: {command} USER_ID"
        user_id = int(argument)
        if user_id == self.owner.owner:
            return "The owner already has permanent access."
        enabled = command == "/addsudo"
        changed = self.commands.storage.set_sudo(user_id, enabled)
        if enabled:
            self.sudo.add(user_id)
            return f"Sudo access granted to {user_id}." if changed else f"{user_id} already has sudo access."
        self.sudo.discard(user_id)
        self.operators.pop(user_id, None)
        return f"Sudo access removed for {user_id}." if changed else f"{user_id} had no sudo access."

    async def callback(self, callback):
        await self.panel_for(callback.from_user.id).on_callback(callback)


async def run_panel(token, commands, manager_url, phone_login=None):
    async with Bot(token) as bot:
        router = PanelRouter(bot, commands, manager_url, phone_login)
        commands.listener.publish_preview = router.owner.publish_preview
        dispatcher = Dispatcher()
        dispatcher.message.register(router.message)
        dispatcher.callback_query.register(router.callback, F.data.startswith("qb:"))
        await dispatcher.start_polling(bot, handle_signals=False, close_bot_session=False)
