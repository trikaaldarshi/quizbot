# Created by @shuklaji

"""Telegram text and inline-keyboard administration panel."""

import asyncio
import csv
import re
import secrets
import time
from pathlib import PurePath

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import (
    InputRichBlockBlockQuotation,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockTable,
    InputRichMessage,
    Message, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand, BotCommandScopeChat,
    ReplyKeyboardMarkup, ReplyKeyboardRemove, KeyboardButton,
    KeyboardButtonRequestChat, KeyboardButtonRequestUsers,
    RichBlockTableCell,
    RichMessageButton,
    RichTextCustomEmoji,
    RichTextUrl,
)
from telethon.tl.types import User

from core.metrics import EventLog
from handlers.csv_import import parse_csv
from handlers.bank_panel import BankPanel
from handlers.groups import resolve_group, resolve_user

MENU = {
    "test_on": ("Test ON", "🧪", None, "primary"),
    "test_off": ("Test OFF", "🧪", None, "danger"),
    "manage_banks": ("Manage Banks", "📚", None, "primary"),
    "statistics": ("Statistics", "📊", "5870930636742595124", "primary"),
    "knowledge": ("Context Knowledge", "📚", None, "primary"),
    "reply_on": ("Reply ON", "▶", None, "success"),
    "reply_off": ("Reply OFF", "■", None, "danger"),
    "upload_context": ("Upload JSON", "", None, "primary"),
    "delete_csv": ("Delete CSV", "", None, "danger"),
    "delete_context": ("Delete Context", "", None, "danger"),
    "review_upload": ("Done / Review", "", None, "primary"),
    "import_upload": ("Import All Valid", "", None, "success"),
    "bank_prev": ("Previous", "", None, "primary"),
    "bank_next": ("Next", "", None, "primary"),
    "delete_selected": ("Delete Selected", "", None, "danger"),
    "delete_all": ("Delete All", "", None, "danger"),
    "commit_delete": ("Confirm Delete", "", None, "danger"),
    "group_prev": ("Previous Groups", "◀", None, "primary"),
    "group_next": ("Next Groups", "▶", None, "primary"),
    "host_prev": ("Previous Hosts", "◀", None, "primary"),
    "host_next": ("Next Hosts", "▶", None, "primary"),
    "preview": ("Start Preview", "▶", "5870921127685001066", "success"),
    "stop": ("Emergency Stop", "🛑", "5213125716408808971", "danger"),
    "hosts": ("Hosts", "⭐️", "6086888571707339638", "primary"),
    "groups": ("Groups", "👥", "6311899902595047244", "primary"),
    "settings": ("Settings", "⚙", "6215316464748995732", "primary"),
    "csv": ("Upload CSV", "🗂", "5766994197705921104", "primary"),
    "banks": ("Question Banks", "🔎", "5818687127000452892", "primary"),
    "context": ("Event Context", "🔄", "6215242857599477683", "primary"),
    "test": ("Test Question", "👀", "6215345988354187078", "primary"),
    "phone_login": ("Login by Phone", "📸", "6217445123555336373", "primary"),
    "session": ("Login & Session", "📸", "6217445123555336373", "primary"),
    "status": ("Status & Logs", "📊", "5870930636742595124", "primary"),
    "help": ("Help", "ℹ️", "6215374700210561803", "primary"),
    "health": ("Health Check", "💚", "6201713259645507075", "primary"),
    "home": ("Back", "◀️", "5877629862306385808", "link"),
    "confirm": ("Confirm", "✅", "5357069174512303778", "success"),
    "cancel": ("Cancel", "✖️", "5974083768233760323", "danger"),
}
HOME = ("reply_on", "test_on", "csv", "upload_context", "manage_banks", "status")
BOT_COMMANDS = {
    "start": "Show the dashboard", "reply": "Start or stop automatic group replies",
    "test": "Start or stop private test diagnostics", "addgroup": "Set the target group ID",
    "addhosts": "Add host usernames or IDs", "rmhosts": "Remove host usernames or IDs",
    "listhosts": "List the active group's hosts", "addcsv": "Upload CSV banks",
    "addcontext": "Upload JSON banks", "delcsv": "Manage and delete CSV banks",
    "delcontext": "Manage and delete JSON banks", "banks": "List imported banks",
    "status": "Show mode, counts and latency", "logs": "Read recent diagnostics",
    "settings": "Manage the Telegram session", "ping": "Measure Telegram RPC latency",
    "cancel": "Cancel the current operation", "context": "Show or change the event context",
}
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
    "refresh_health": "Run Check",
}
ACTIONS = {
    "drop_group": ("Remove Group", "Enter a group ID or username."),
    "revoke_reply": ("Revoke Reply Authorization", "Enter a configured group ID."),
    "add_knowledge": ("Preview Knowledge Import", "Send JSON, structured text or a .json/.txt file."),
    "view_knowledge": ("View Fact", "Enter a fact ID."),
    "edit_knowledge": ("Edit Fact", "Send a JSON fact with its existing ID."),
    "remove_knowledge": ("Remove Fact", "Enter a fact ID."),
    "clear_knowledge": ("Clear Knowledge", "Type CLEAR to review deletion."),
    "test_knowledge": ("Test Knowledge", "Enter a question."),
    "add_host": ("Add Host", "Send @username or USER_ID for the selected group. Legacy GROUP_ID USER_ID also works."),
    "remove_host": ("Remove Host", "Send USER_ID for the selected group. Legacy GROUP_ID USER_ID also works."),
    "add_group": ("Add Group", "Send the group ID, @username or username. Use /dialogs to list accessible groups."),
    "reply": ("Authorize Group Replies", "Send GROUP_ID only if the organizer has authorized automated replies."),
    "add_answer": ("Add Q&A", "Send Q: question and A: answer on separate lines."),
    "delete_bank": ("Delete Bank", "Send BANK_ID."),
    "delete_answer": ("Delete Answer", "Send ENTRY_ID. Test Question displays entry IDs."),
    "set_context": ("Set Context", "Send CATEGORY followed by EVENT_VERSION."),
}
ACTION_STYLES.update({key: (None, None, "primary") for key in ACTIONS if key not in ACTION_STYLES})
SCREENS = {
    "knowledge": ("/listcontext", ("add_knowledge", "view_knowledge", "edit_knowledge", "remove_knowledge", "clear_knowledge", "test_knowledge")),
    "hosts": ("/listhosts", ("add_host", "pick_hosts", "remove_host")),
    "groups": ("/listgroups", ("add_group", "pick_group", "reply", "revoke_reply", "drop_group")),
    "banks": ("/listcsv", ("add_answer", "delete_bank", "delete_answer")),
    "context": ("/context", ("set_context", "clear_context")),
    "status": ("/status", ("logs", "ping")),
    "logs": ("/logs", ("raw_logs",)),
    "ping": ("/ping", ()),
    "help": ("/help", ()),
}
INPUT_COMMANDS = {
    "remove_host": "/deladmin", "add_group": "/setgroup", "add_answer": "/addans",
    "delete_bank": "/delcsv", "delete_answer": "/delans", "set_context": "/context", "test": "/test",
}


COMMAND_MODES = {
    "/addcontext": "add_knowledge",
    "/editcontext": "edit_knowledge", "/rmcontext": "remove_knowledge",
    "/clearcontext": "clear_knowledge", "/viewcontext": "view_knowledge", "/testcontext": "test_knowledge",
    "/addans": "add_answer", "/delans": "delete_answer",
}
READ_COMMANDS = {"/addgroup", "/addhosts", "/rmhosts", "/listhosts", "/listcontext", "/reply",
                 "/context", "/test", "/listcsv", "/statistics", "/logs", "/ping", "/banks"}

SCREEN_COMMANDS = {
    "/start": "home", "/menu": "home", "/settings": "settings", "/status": "status",
    "/cancel": "cancel", "/help": "help", "/addcsv": "csv",
    "/delcsv": "delete_csv", "/delcontext": "delete_context",
}


def parse_command(text):
    parts = (text or "").split(maxsplit=1)
    if not parts or not parts[0].startswith("/"):
        return "", ""
    return parts[0].partition("@")[0].casefold(), parts[1].strip() if len(parts) == 2 else ""


def emergency_command(command, argument):
    return (command, argument) if (command, argument) in {("/stop", ""), ("/reply", "off"), ("/test", "off")} else None


def emoji(icon, identifier):
    return RichTextCustomEmoji(custom_emoji_id=identifier, alternative_text=icon)


def rich_button(key, revision=None):
    data = f"qb:{revision}:{key}" if revision else f"qb:{key}"
    if key.startswith("mark_bank:"):
        return RichMessageButton(text=key.split(":", 2)[2], style="primary", callback_data=data)
    if key.startswith("unqueue:"):
        return RichMessageButton(text=f"Remove {int(key.split(':')[1])+1}", style="danger", callback_data=data)
    if key.startswith("drop_host:"):
        return RichMessageButton(text="Remove " + key.split(":", 1)[1], style="danger", callback_data=data)
    if key.startswith("select_group:"):
        return RichMessageButton(text="Select " + key.split(":", 1)[1], style="primary", callback_data=data)
    if key in MENU:
        label, icon, identifier, style = MENU[key]
    else:
        label = ACTIONS[key][0] if key in ACTIONS else ACTION_LABELS[key]
        icon, identifier, style = ACTION_STYLES[key]
    text = [emoji(icon, identifier), f" {label}"] if identifier else label
    return RichMessageButton(text=text, style=style, callback_data=data)


def article(title, body="", actions=(), *, rows=(), contact=None, show_credit=False, revision=None):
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
        blocks.append(InputRichBlockButtons(buttons=[rich_button(key, revision) for key in actions[i:i + 2]]))
    if contact:
        blocks.append(InputRichBlockButtons(buttons=[RichMessageButton(
            text="Contact Manager", url=contact, style="primary")]))
    return InputRichMessage(blocks=blocks, skip_entity_detection=True)


class Panel(BankPanel):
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
        self.revision = None
        self.picker = None
        self.group_page = 0
        self.host_page = 0
        self.removed_selection = set()
        self.back = "home"
        self.screen_text = ""
        self.custom_button_icons = True
        self.upload_queues = {"csv": [], "context": []}
        self.upload_review = None
        self.bank_kind = "csv"
        self.bank_selection = set()
        self.bank_page = 0
        self.bank_deletion = None

    def authorized(self, chat, user):
        return (
            chat.type == "private" and user is not None and user.id == chat.id == self.owner
            and (self.has_access is None or self.has_access(self.owner))
        )

    async def render(self, title="Control Panel", body="", actions=HOME, *, rows=()):
        self.showing_home = actions == HOME
        if self.showing_home:
            title = "⚡ QUIZPULSE" if title == "Control Panel" else title
            body = body or "Created by @shuklaji"
            if hasattr(self.commands, "dashboard"):
                body = (await self.commands.dashboard()) + ("\n\n" + body if body else "")
            if self.latest_preview:
                body += f"\n\nLatest private preview\n{self.latest_preview}"
        listener = getattr(self.commands, "listener", None)
        mode = getattr(listener, "mode", "stopped")
        actions = tuple("reply_off" if key == "reply_on" and mode == "reply"
                        else "test_off" if key == "test_on" and mode == "test"
                        else key for key in actions)
        log = getattr(self.commands, "log", None)
        if isinstance(log, EventLog):
            title, body = log.redact(title), log.redact(body)
            rows = tuple(tuple(log.redact(value) for value in row) for row in rows)
        revision = secrets.token_hex(4)
        self.screen_text = "\n".join([title, body, *(" · ".join(row) for row in rows)]).strip()
        def markup():
            buttons = []
            for key in actions:
                button = rich_button(key, revision)
                label = button.text
                identifier = None
                if not isinstance(button.text, str):
                    label = "".join(item for item in button.text if isinstance(item, str)).strip()
                    if self.custom_button_icons:
                        identifier = next((item.custom_emoji_id for item in button.text
                                           if isinstance(item, RichTextCustomEmoji)), None)
                style = button.style if button.style in {"primary", "success", "danger"} else None
                buttons.append(InlineKeyboardButton(text=label, callback_data=button.callback_data,
                                                    style=style, icon_custom_emoji_id=identifier))
            return InlineKeyboardMarkup(inline_keyboard=[buttons[i:i+2] for i in range(0, len(buttons), 2)])

        async def publish(method, **kwargs):
            try:
                return await method(text=self.screen_text[:3900], reply_markup=markup(), **kwargs)
            except TelegramBadRequest as exc:
                error = exc.message.lower()
                if not self.custom_button_icons or not any(
                        phrase in error for phrase in ("emoji", "button_type_invalid", "button type invalid")):
                    raise
                self.custom_button_icons = False
                return await method(text=self.screen_text[:3900], reply_markup=markup(), **kwargs)

        if self.message_id is not None:
            try:
                await publish(self.bot.edit_message_text, chat_id=self.owner, message_id=self.message_id)
                self.revision = revision
                return
            except TelegramBadRequest as exc:
                if "message is not modified" in exc.message.lower():
                    return
                self.message_id = None
        message = await publish(self.bot.send_message, chat_id=self.owner, protect_content=False)
        self.message_id, self.revision = message.message_id, revision

    async def execute(self, command, argument=""):
        from handlers.commands import Commands
        if isinstance(self.commands, Commands):
            return await self.commands.execute(command, argument, authorized=lambda:
                self.has_access is None or self.has_access(self.owner))
        return await self.commands.execute(command, argument)

    async def publish_preview(self, text, generation):
        async with self.lock:
            listener = self.commands.listener
            if listener.mode not in {"preview", "multi"} or listener.generation != generation:
                return
            self.latest_preview = text
            if self.showing_home:
                try:
                    await self.render()
                except TelegramRetryAfter as exc:
                    self.commands.log.event("panel_rate_limited", seconds=exc.retry_after)

    async def publish_test(self, text, generation):
        listener = self.commands.listener
        if isinstance(self.commands.log, EventLog):
            text = self.commands.log.redact(text)
        for offset in range(0, len(text), 1900):
            if listener.mode != "test" or listener.generation != generation:
                return
            await self.bot.send_message(chat_id=self.owner, text=text[offset:offset + 1900],
                                        protect_content=False, link_preview_options={"is_disabled": True})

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
        revision, delimiter, key = callback.data.removeprefix("qb:").partition(":")
        if not delimiter:
            key = revision
            revision = None
        if message.message_id != self.message_id or revision != self.revision:
            await callback.answer("Use the latest panel or send /start.")
            return
        arrival_generation = getattr(self.commands.listener, "generation", 0)
        emergency = {"stop": ("/stop", ""), "reply_off": ("/reply", "off"), "test_off": ("/test", "off")}.get(key)
        result = await self.apply_emergency(emergency) if emergency else None
        try:
            await callback.answer()
        except TelegramBadRequest:
            pass
        async with self.lock:
            if not self.authorized(message.chat, callback.from_user):
                return
            if emergency:
                await self.finish_emergency(result)
                return
            if message.message_id != self.message_id or revision != self.revision:
                return
            if key in {"confirm", "reply_on", "test_on"} and arrival_generation != getattr(self.commands.listener, "generation", 0):
                await self.render("Monitoring changed", "Retry from the current menu.")
                return
            try:
                await self.navigate(key)
            except (ValueError, csv.Error):
                await self.render("Check the supplied values", actions=("cancel", "home"))
            except Exception as exc:
                self.commands.log.event("panel_error", error_type=type(exc).__name__)
                await self.render("Action unavailable", "Check Health Check or try again.", ("health", "home"))

    async def navigate(self, key):
        if self.phone_login and self.input_mode == "phone_login":
            await self.phone_login.cancel()
        if self.input_mode in {"pick_group", "pick_hosts"}:
            await self.restore_keyboard()
        if key in {"home", "cancel"}:
            if self.input_mode and self.input_mode.startswith("upload_"):
                self.upload_queues[self.input_mode.removeprefix("upload_")].clear()
            if self.upload_review:
                self.upload_queues[self.upload_review[0]].clear()
            self.upload_review = self.bank_deletion = None
        elif key != "commit_delete":
            self.bank_deletion = None
        previous = self.pending
        self.pending = None
        self.input_mode = None
        if key.startswith(("mark_bank:", "unqueue:")) or key in {"csv", "upload_context", "review_upload", "import_upload", "delete_csv", "delete_context", "bank_prev", "bank_next", "delete_selected", "delete_all", "commit_delete"}:
            await self.bank_action(key)
        elif key == "cancel" and self.back != "home":
            target, self.back = self.back, "home"
            await self.navigate(target if hasattr(self.commands, "storage") else "home")
        elif key in {"reply_on", "reply_off", "test_on", "test_off"}:
            mode, setting = key.split("_")
            await self.render(body=await self.execute(f"/{mode}", setting))
        elif key == "manage_banks":
            await self.render("Manage Banks", await self.execute("/banks"), ("delete_csv", "delete_context", "home"))
        elif key == "remove_host" and hasattr(self.commands, "storage") and self.commands.storage.selected_group():
            self.back = "hosts"
            self.host_page = 0
            self.removal_group = self.commands.storage.selected_group()
            self.removed_selection.clear()
            await self.render_removal()
        elif key in {"groups", "group_prev", "group_next"} and hasattr(self.commands, "storage"):
            if key == "groups":
                self.group_page = 0
            else:
                self.group_page += 1 if key == "group_next" else -1
            result = (await self.execute("/listgroups")).splitlines()
            start = self.group_page * 8
            actions = list(SCREENS["groups"][1])
            if start:
                actions.append("group_prev")
            if start + 8 < len(result):
                actions.append("group_next")
            await self.render("Groups", "\n".join(result[start:start+8]), (*actions, "home"))
        elif key in {"host_prev", "host_next"}:
            self.host_page += 1 if key == "host_next" else -1
            await self.render_removal()
        elif key.startswith("drop_host:"):
            host = int(key.split(":", 1)[1])
            self.removed_selection ^= {host}
            await self.render_removal()
        elif key.startswith("select_group:"):
            await self.submit("add_group", key.split(":", 1)[1])
        elif key in {"home", "cancel"}:
            await self.render()
        elif key == "confirm" and previous:
            result = await self.execute(*previous)
            target = self.back
            if target in SCREENS and hasattr(self.commands, "storage"):
                command, actions = SCREENS[target]
                await self.render(MENU[target][0], result + "\n\n" + await self.execute(command), (*actions, "home"))
            else:
                await self.render("Result", result, ("home",))
        elif key in {"preview", "stop"}:
            result = await self.execute("/start" if key == "preview" else "/stop")
            await self.render("Monitoring", result, HOME)
        elif key == "raw_logs":
            await self.render("Raw JSON Logs", await self.execute("/logs", "raw"), ("home",))
        elif key == "settings":
            await self.render("Settings", await self.execute("/status"), ("session", "context", "home"))
        elif key in {"pick_group", "pick_hosts"}:
            if key == "pick_hosts" and self.commands.storage.selected_group() is None:
                await self.render("Set Group first", actions=("groups", "home"))
                return
            self.input_mode = key
            self.back = "groups" if key == "pick_group" else "hosts"
            request_id = secrets.randbelow(2**31 - 1) + 1
            self.picker = (request_id, time.monotonic() + 300,
                           self.commands.storage.selected_group() if key == "pick_hosts" else None)
            request = (KeyboardButton(text="Select Group", request_chat=KeyboardButtonRequestChat(
                request_id=request_id, chat_is_channel=False, request_title=True, request_username=True))
                if key == "pick_group" else KeyboardButton(text="Select Hosts", request_users=KeyboardButtonRequestUsers(
                    request_id=request_id, user_is_bot=False, max_quantity=10, request_name=True, request_username=True)))
            try:
                markup = ReplyKeyboardMarkup(keyboard=[[request]], resize_keyboard=True, one_time_keyboard=True)
                if hasattr(self.bot, "send_message"):
                    await self.bot.send_message(chat_id=self.owner, text="Use Telegram’s selection keyboard.",
                                                reply_markup=markup, protect_content=False)
                    await self.render("Telegram selection", "Choose using the reply keyboard.", ("cancel",))
                else:
                    message = await self.bot.send_rich_message(chat_id=self.owner,
                        rich_message=article("Telegram selection", actions=("cancel",)),
                        reply_markup=markup, protect_content=False)
                    self.message_id = message.message_id
            except TelegramBadRequest:
                self.input_mode = "add_group" if key == "pick_group" else "add_host"
                await self.render("Selection unavailable", "Enter a username or ID. /dialogs lists accessible groups.", ("cancel",))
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
            actions = ("phone_login", "settings", "home") if self.phone_login else ("settings", "home")
            await self.render("Login & Session", status, actions)
        elif key == "clear_context":
            await self.render("Event Context", await self.execute("/context", "clear"), ("context", "home"))
        elif key in ACTIONS or key in {"csv", "test"}:
            self.back = ("hosts" if key in {"add_host", "remove_host"} else "groups" if key in
                         {"add_group", "reply", "drop_group", "revoke_reply"} else "knowledge" if
                         key.endswith("_knowledge") else "home")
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
            if message.text in {"/start", "/help", "/menu"}:
                await self.bot.send_message(chat_id=message.chat.id, text="You’re not allowed to use this bot.",
                                            protect_content=False)
            return
        command, argument = parse_command(message.text or getattr(message, "caption", None))
        if command == "/reply" or command == "/test" and argument.casefold() in {"on", "off"}:
            argument = argument.casefold()
        urgent = emergency_command(command, argument)
        arrival_generation = getattr(self.commands.listener, "generation", 0) if command in {"/reply", "/test"} and argument == "on" else None
        result = await self.apply_emergency(urgent) if urgent else None
        async with self.lock:
            if not self.authorized(message.chat, message.from_user):
                return
            if urgent:
                await self.finish_emergency(result)
                return
            if arrival_generation is not None and arrival_generation != self.commands.listener.generation:
                await self.command_error("Monitoring changed before this reply request could run. Send the mode command again.")
                return
            if command:
                await self.route_command(command, argument, message)
                return
            try:
                shared_chat = getattr(message, "chat_shared", None)
                shared_users = getattr(message, "users_shared", None)
                if shared_chat or shared_users:
                    selection = shared_chat or shared_users
                    if not self.picker or selection.request_id != self.picker[0]:
                        return
                    _, deadline, group = self.picker
                    mode = self.input_mode
                    self.input_mode = None
                    await self.restore_keyboard()
                    if time.monotonic() >= deadline:
                        await self.render("Selection expired", "Open the picker again.", (self.back, "home"))
                        return
                    if mode == "pick_group" and shared_chat:
                        await self.submit("add_group", str(shared_chat.chat_id))
                    elif mode == "pick_hosts" and shared_users:
                        if group != self.commands.storage.selected_group():
                            raise ValueError("The selected group changed.")
                        users = {user.user_id: getattr(user, "username", None) for user in shared_users.users}
                        labels = await asyncio.gather(*(resolve_user(self.commands.client, str(user), group, username)
                                                        for user, username in users.items()))
                        if not labels or not self.authorized(message.chat, message.from_user):
                            return
                        self.pending = ("/addhosts", " ".join(str(user) for user, _ in labels))
                        await self.render("Confirm hosts", "\n".join(label for _, label in labels), ("confirm", "cancel"))
                    return
            except Exception as exc:
                self.pending = self.input_mode = self.picker = None
                self.commands.log.event("selection_error", error_type=type(exc).__name__)
                await self.render("Selection unavailable", "Verify userbot access or enter an ID or username.", ("groups", "hosts", "cancel"))
                return
            mode = self.input_mode
            if mode == "phone_login":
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
            if mode is None:
                return
            try:
                if mode.startswith("upload_") and message.document:
                    await self.receive_upload(message)
                elif mode == "add_knowledge" and message.document:
                    suffix = PurePath(message.document.file_name or "").suffix.lower()
                    if suffix not in {".json", ".txt"} or not 0 < (message.document.file_size or 0) <= 512_000:
                        raise ValueError("Send a .json or .txt file no larger than 500 KB.")
                    stream = await self.bot.download(message.document)
                    if not self.authorized(message.chat, message.from_user):
                        return
                    await self.submit(mode, stream.getvalue().decode("utf-8-sig"))
                elif message.text:
                    await self.submit(mode, message.text.strip())
            except (ValueError, csv.Error):
                hint = ("Review the source text and label each verifiable fact. See Knowledge Import in the README."
                        if mode == "add_knowledge" else "Check the format and try again, or cancel.")
                self.input_mode = mode
                await self.render("Review input", hint, ("cancel",))
            except Exception as exc:
                self.commands.log.event("panel_input_error", error_type=type(exc).__name__)
                await self.render("Action unavailable", "Check Health Check or try again.", ("health", "home"))

    async def apply_emergency(self, command):
        try:
            return await self.execute(*command)
        except Exception as exc:
            self.commands.log.event("emergency_persistence_error", error_type=type(exc).__name__)
            return "Could not save the emergency setting. Check Status and retry before restarting."

    async def finish_emergency(self, result):
        if self.input_mode in {"pick_group", "pick_hosts"}:
            await self.restore_keyboard()
        if self.input_mode == "phone_login":
            await self.phone_login.cancel()
        self.pending = self.input_mode = self.bank_deletion = self.upload_review = None
        await self.render(body=result)

    async def route_command(self, command, argument, message=None):
        known = command in SCREEN_COMMANDS or command in COMMAND_MODES or command in READ_COMMANDS or command in {
            "/stop",
        }
        if not known:
            await self.command_error("Unknown command. Send /help for available commands.")
            return
        if command == "/stop" or (command in SCREEN_COMMANDS or command in {"/dialogs", "/nextgroups"}) and argument and command not in {"/delcsv", "/delcontext"}:
            await self.command_error(f"Usage: {command}")
            return
        if command == "/reply" and argument not in {"on", "off", "status"}:
            await self.command_error("Usage: /reply on, /reply off or /reply status.")
            return
        if command == "/test" and not argument:
            await self.command_error("Usage: /test on or /test off")
            return
        try:
            if command in {"/addcsv", "/addcontext"} and not argument and message is not None:
                replied = getattr(message, "reply_to_message", None)
                document = getattr(message, "document", None) or getattr(replied, "document", None)
                if document:
                    await self.navigate("csv" if command == "/addcsv" else "upload_context")
                    await self.receive_upload(message, document)
                    return
            if command in SCREEN_COMMANDS:
                await self.navigate(SCREEN_COMMANDS[command])
                if command in {"/delcsv", "/delcontext"} and argument:
                    self.bank_selection = {int(item) for item in argument.split()}
                    await self.confirm_deletion()
                return
            if command == "/addcontext" and not argument:
                await self.navigate("upload_context")
                return
            if self.input_mode == "phone_login":
                await self.phone_login.cancel()
            if self.input_mode in {"pick_group", "pick_hosts"}:
                await self.restore_keyboard()
            self.pending = self.input_mode = self.bank_deletion = self.upload_review = None
            target = COMMAND_MODES.get(command)
            if target:
                self.back = ("knowledge" if target.endswith("_knowledge") else
                             "hosts" if target.endswith("_host") else "groups")
                if not argument and target in ACTIONS:
                    await self.navigate(target)
                else:
                    await self.submit(target, argument)
            else:
                result = await self.execute(command, argument)
                if command in {"/reply", "/test"} and argument in {"on", "off"} or command == "/addgroup":
                    await self.render(body=result)
                else:
                    await self.render("QuizPulse", result, ("home",))
        except (ValueError, csv.Error) as exc:
            detail = str(exc) if command in {"/addgroup", "/addhosts", "/rmhosts", "/reply", "/test"} else "Check /help or use the menu."
            await self.command_error(f"Invalid arguments for {command}. {detail}")
        except Exception as exc:
            self.commands.log.event("command_error", error_type=type(exc).__name__)
            await self.command_error("Command unavailable. Check Telegram access and try again.")

    async def command_error(self, text):
        if isinstance(self.commands.log, EventLog):
            text = self.commands.log.redact(text)
        await self.bot.send_message(chat_id=self.owner, text=text, protect_content=False)

    async def host_membership(self, group, user):
        try:
            await self.commands.client.get_permissions(int(group), int(user))
            return "Membership verified"
        except Exception as exc:
            if type(exc).__name__ == "UserNotParticipantError":
                raise ValueError("Host is not a member of the selected group") from None
            return "Membership could not be verified"

    async def render_removal(self):
        group = self.removal_group
        hosts = sorted(self.commands.listener.hosts.get(group, ()))
        self.removed_selection.intersection_update(hosts)
        start = self.host_page * 8
        actions = [f"drop_host:{host}" for host in hosts[start:start + 8]]
        if start:
            actions.append("host_prev")
        if start + 8 < len(hosts):
            actions.append("host_next")
        if self.removed_selection:
            self.pending = ("/rmhosts", " ".join(map(str, sorted(self.removed_selection))))
            actions.append("confirm")
        await self.render("Remove Hosts", "Selected: " + ", ".join(map(str, sorted(self.removed_selection))),
                          (*actions, "cancel"))

    async def restore_keyboard(self):
        self.picker = None
        if hasattr(self.bot, "send_message"):
            try:
                await self.bot.send_message(chat_id=self.owner, text="Selection keyboard closed.",
                                            reply_markup=ReplyKeyboardRemove(), protect_content=False)
            except TelegramBadRequest:
                pass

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
        if mode.endswith("_knowledge"):
            command = {"add_knowledge": "/addcontext", "edit_knowledge": "/editcontext",
                       "remove_knowledge": "/rmcontext", "clear_knowledge": "/clearcontext",
                       "view_knowledge": "/viewcontext", "test_knowledge": "/testcontext"}[mode]
            self.input_mode = None
            if mode in {"view_knowledge", "test_knowledge"}:
                await self.render("Context Knowledge", await self.execute(command, argument), ("knowledge", "home"))
                return
            if mode in {"add_knowledge", "edit_knowledge"}:
                from core.knowledge import parse_facts
                facts = await asyncio.to_thread(parse_facts, argument)
                summary = "\n\n".join(
                    f"{fact.id} · {fact.topic} · {fact.event_version}\n"
                    f"{fact.attribute}: {fact.value} {fact.units} {fact.conditions}\n"
                    f"{fact.source} · {'verified' if fact.verified else 'review required'}"
                    for fact in facts[:12])
                if len(facts) > 12:
                    summary += f"\nShowing the first 12 of {len(facts)} facts."
            else:
                if mode == "clear_knowledge" and argument != "CLEAR":
                    raise ValueError("Type CLEAR.")
                summary = "Delete all stored facts?" if mode == "clear_knowledge" else f"Delete fact {argument}?"
            self.pending = (command, argument)
            await self.render("Confirm knowledge change", summary, ("confirm", "cancel"))
            return
        if mode in {"add_group", "drop_group"}:
            if mode == "drop_group" and argument.lstrip("-").isdigit():
                group, title = int(argument), "Group"
            else:
                group, title, _ = await resolve_group(self.commands.client, argument)
            self.pending = ("/selectgroup" if mode == "add_group" else "/rmgroup", str(group))
            self.input_mode = None
            await self.render("Confirm group change", f"{title} ({group})", ("confirm", "cancel"))
            return
        if mode in {"authorize_group", "revoke_reply", "reply"} and hasattr(self.commands.listener, "reply_enabled"):
            group, *option = argument.split()
            setting = option[0] if option else "off" if mode == "revoke_reply" else "on"
            if int(group) not in self.commands.listener.hosts or setting not in {"on", "off"}:
                raise ValueError("Choose a configured group and on or off.")
            self.pending = ("/authorizegroup", f"{group} {setting}")
            self.input_mode = None
            await self.render("Confirm organizer authorization",
                              f"Group {group} · {setting}. Enable only with the organizer’s permission.",
                              ("confirm", "cancel"))
            return
        if mode in {"add_host", "remove_host"} and len(argument.split()) == 1:
            selected = self.commands.storage.selected_group()
            if selected is None:
                raise ValueError("Set Group first")
            argument = f"{selected} {argument}"
        from handlers.commands import Commands
        if isinstance(self.commands, Commands) and mode in {"add_host", "remove_host"}:
            group, host = argument.split()
            if int(group) not in self.commands.listener.hosts:
                raise ValueError("Select a configured group first.")
            if mode == "remove_host" and host.isdigit():
                user, label = int(host), host
            else:
                user, label = await resolve_user(self.commands.client, host, int(group) if mode == "add_host" else None)
            self.pending = ("/addhosts" if mode == "add_host" else "/rmhosts", str(user))
            self.input_mode = None
            await self.render("Confirm host change", label, ("confirm", "cancel"))
            return
        if mode == "remove_host":
            group, host = argument.split()
            if not host.isdigit():
                entity = await self.commands.client.get_entity("@" + host.lstrip("@"))
                if not isinstance(entity, User) or entity.bot:
                    raise ValueError("Expected a Telegram user")
                argument = f"{group} {entity.id}"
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
        self.owner = Panel(bot, commands, manager_url, phone_login=phone_login)

    async def message(self, message):
        await self.owner.on_message(message)

    async def callback(self, callback):
        await self.owner.on_callback(callback)


def create_dispatcher(bot, commands, manager_url, phone_login=None):
    router = PanelRouter(bot, commands, manager_url, phone_login)
    commands.listener.publish_preview = router.owner.publish_preview
    commands.listener.publish_test = router.owner.publish_test
    dispatcher = Dispatcher()
    dispatcher.message.register(router.message)
    dispatcher.callback_query.register(router.callback, F.data.startswith("qb:"))
    return dispatcher


async def run_panel(token, commands, manager_url, phone_login=None):
    async with Bot(token) as bot:
        dispatcher = create_dispatcher(bot, commands, manager_url, phone_login)
        try:
            async with asyncio.timeout(8):
                await bot.set_my_commands(
                    [BotCommand(command=name, description=description) for name, description in BOT_COMMANDS.items()],
                    scope=BotCommandScopeChat(chat_id=commands.owner),
                )
        except Exception as exc:
            commands.log.event("command_menu_registration_failed", error_type=type(exc).__name__)
        await dispatcher.start_polling(bot, handle_signals=False, close_bot_session=False)
