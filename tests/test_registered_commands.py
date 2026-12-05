# Created by @shuklaji
import asyncio
import itertools
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from core.listener import Listener
from database.models import Entry
from handlers.panel import create_dispatcher
from handlers.phone_login import PhoneLogin
from test_context_overhaul import setup


class TelegramRoutes:
    def __init__(self, commands):
        self.bot = Bot("123456:test")
        self.requests = []
        self.numbers = itertools.count(100)
        self.login = SimpleNamespace(stage=None, submit=AsyncMock(), cancel=AsyncMock())
        self.dispatcher = create_dispatcher(self.bot, commands, None, self.login)
        self.panel = self.dispatcher.message.handlers[0].callback.__self__.owner
        self.bot.session.make_request = self.request

    async def request(self, bot, method, timeout=None):
        self.requests.append(method)
        if type(method).__name__ == "SendMessage":
            return Message(message_id=next(self.numbers), date=datetime.now(UTC),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        return True

    async def text(self, value, sender=7):
        message = Message(message_id=next(self.numbers), date=datetime.now(UTC), text=value,
                          chat=Chat(id=sender, type="private"),
                          from_user=User(id=sender, first_name="Operator", is_bot=False))
        await self.dispatcher.feed_update(self.bot, Update(update_id=next(self.numbers), message=message))

    async def button(self, action):
        callback = CallbackQuery(id=str(next(self.numbers)), chat_instance="test",
                                 from_user=User(id=7, first_name="Operator", is_bot=False),
                                 message=Message(message_id=self.panel.message_id, date=datetime.now(UTC),
                                                 chat=Chat(id=7, type="private")),
                                 data=f"qb:{self.panel.revision}:{action}")
        await self.dispatcher.feed_update(self.bot, Update(update_id=next(self.numbers), callback_query=callback))

    @property
    def output(self):
        return self.requests[-1].text


COMMANDS = (
    ("/reply on", "Group Replies: ON"), ("/reply off", "Group Replies: OFF"),
    ("/reply status", "Group Replies:"), ("/stop", "Monitoring stopped."),
    ("/start", "QuizPulse"), ("/menu", "QuizPulse"), ("/cancel", "QuizPulse"),
    ("/status", "RAM index loaded"), ("/addcsv", "Upload CSV"),
    ("/addcontext", "Upload Context"), ("/delcsv", "CSV Banks"), ("/delcontext", "Context Banks"),
    ("/test Fixture question?", "Fixture answer"), ("/context", "Active context:"),
    ("/settings", "Settings"), ("/help", "Start Preview"),
)
STATES = (
    ("idle", None), ("phone", "phone_login"), ("code", "phone_login"),
    ("password", "phone_login"), ("upload", "upload_csv"), ("delete", None), ("confirm", None),
)


@pytest.mark.parametrize("label,mode", STATES)
@pytest.mark.parametrize("command,expected", COMMANDS)
def test_registered_command_in_each_state(tmp_path, label, mode, command, expected):
    async def scenario():
        service = setup(tmp_path)
        service.banks.add("fixture", [Entry("Fixture question?", "Fixture answer")])
        route = TelegramRoutes(service)
        route.panel.input_mode = mode
        route.login.stage = label
        if label in {"delete", "confirm"}:
            route.panel.bank_selection = {1}
            route.panel.bank_deletion = ("csv", (1,)) if label == "confirm" else None
        await route.text(command)
        assert expected in route.output
        route.login.submit.assert_not_awaited()
        assert service.listener.mode == "stopped"
        if command in {"/reply on", "/reply off", "/stop"}:
            assert service.storage.reply_settings()[:2] == (command == "/reply on", command == "/stop")
        assert service.banks.matcher.match("Fixture question?").answer == "Fixture answer"
    asyncio.run(scenario())


def test_registered_unknown_malformed_and_unauthorized_commands(tmp_path):
    async def scenario():
        service = setup(tmp_path)
        route = TelegramRoutes(service)
        route.panel.input_mode = "phone_login"
        route.login.stage = "password"
        for text, expected in ((" /typo", "Unknown command"), ("/reply", "Usage: /reply"),
                               ("/reply off extra", "Usage: /reply"), ("/stop extra", "Usage: /stop"),
                               ("/test", "Usage: /test"), ("/menu extra", "Usage: /menu")):
            await route.text(text)
            assert expected in route.output
        assert route.panel.input_mode == "phone_login"
        await route.text("/addsudo 90")
        assert service.storage.sudo_users() == {90}
        route.login.submit.assert_not_awaited()
        service.listener.activate("preview")
        for command, _ in COMMANDS:
            generation = service.listener.generation
            await route.text(command, sender=8)
            assert service.listener.generation == generation
        assert service.listener.mode == "preview"
    asyncio.run(scenario())


def test_registered_buttons_and_commands_share_transition(tmp_path):
    async def scenario():
        service = setup(tmp_path)
        route = TelegramRoutes(service)
        await route.text("/menu")
        await route.button("preview")
        assert service.listener.mode == "preview"
        await route.text("/reply on")
        assert service.listener.mode == "multi" and "Replies ON" in route.output
        generation = service.listener.generation
        await route.button("reply_off")
        assert service.listener.generation == generation + 1
        assert service.listener.mode == "preview" and "Replies OFF" in route.output
        await route.button("stop")
        assert service.listener.mode == "stopped"
        await route.text("/reply on")
        restart = Listener(service.client, service.storage, service.banks, service.log, 30)
        assert restart.reply_enabled and restart.emergency_stopped and restart.mode == "stopped"
    asyncio.run(scenario())


def test_registered_emergency_during_upload_and_sqlite_write(tmp_path):
    import threading

    async def scenario():
        service = setup(tmp_path)
        route = TelegramRoutes(service)
        await route.text("/addcsv")
        await service.execute("/start", "")
        entered = threading.Event()
        release = threading.Event()
        save = service.storage.save_reply_settings

        def blocked_save(*args):
            entered.set()
            assert release.wait(3)
            save(*args)

        service.storage.save_reply_settings = blocked_save
        await route.panel.lock.acquire()
        old_on = asyncio.create_task(route.text("/reply on"))
        await asyncio.sleep(0)
        stop = asyncio.create_task(route.text("/stop"))
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            assert service.listener.mode == "stopped"
            assert route.panel.input_mode == "upload_csv"
            assert not stop.done()
        finally:
            release.set()
            route.panel.lock.release()
        await asyncio.gather(old_on, stop)
        assert service.storage.reply_settings()[:2] == (False, True)
        assert route.panel.input_mode is None
    asyncio.run(scenario())


def test_registered_reply_off_cancels_send_waiting_for_destination(tmp_path):
    async def scenario():
        service = setup(tmp_path)
        route = TelegramRoutes(service)
        service.banks.add("fixture", [Entry("Fixture question?", "Fixture answer")])
        await service.execute("/authorizegroup", "-100 on")
        await route.text("/menu")
        await route.button("preview")
        await route.text("/reply on")
        service.client.send_message = AsyncMock()
        reached = asyncio.Event()
        release = asyncio.Event()

        async def destination():
            reached.set()
            await release.wait()
            return -100

        event = SimpleNamespace(chat_id=-100, id=700, sender_id=42, raw_text="Q1: Fixture question?",
                                date=datetime.now(UTC), edit_date=None, get_input_chat=destination)
        work = asyncio.create_task(service.listener.handle(event))
        await asyncio.wait_for(reached.wait(), 2)
        await route.text("/reply off")
        release.set()
        await work
        service.client.send_message.assert_not_awaited()
        assert service.listener.mode == "preview"
        event.id += 1
        await service.listener.handle(event)
        assert "Fixture answer" in route.output
    asyncio.run(scenario())


def test_phone_login_service_rejects_slash_text():
    async def scenario():
        login = PhoneLogin(7, None, None, None)
        login.stage = "password"
        login.advance = AsyncMock()
        assert "commands" in await login.submit("/stop")
        login.advance.assert_not_awaited()
        assert login.stage == "password"
    asyncio.run(scenario())


def test_registered_stop_during_in_flight_phone_login(tmp_path):
    async def scenario():
        service = setup(tmp_path)
        route = TelegramRoutes(service)
        route.panel.input_mode = "phone_login"
        route.login.stage = "code"
        await service.execute("/start", "")
        pending = asyncio.Event()
        release = asyncio.Event()

        async def submit(code):
            pending.set()
            await release.wait()
            return "Fixture login result."

        route.login.submit.side_effect = submit
        login = asyncio.create_task(route.text("1 2 3 4 5"))
        await asyncio.wait_for(pending.wait(), timeout=2)
        stop = asyncio.create_task(route.text("/stop"))

        async def stopped():
            while service.listener.mode != "stopped":
                await asyncio.sleep(0)

        try:
            await asyncio.wait_for(stopped(), timeout=2)
            assert not login.done()
            assert route.panel.lock.locked()
        finally:
            release.set()
        await asyncio.gather(login, stop)
        route.login.submit.assert_awaited_once_with("1 2 3 4 5")
        assert service.storage.reply_settings()[1]
        assert "Monitoring stopped." in route.output
    asyncio.run(scenario())


def test_registered_compatibility_commands(tmp_path):
    from datetime import datetime
    from telethon.tl.types import Chat as SessionChat
    from test_context_overhaul import SAMPLE

    async def scenario():
        service = setup(tmp_path)
        fixture = SessionChat(id=100, title="Fixture group", photo=None, participants_count=2,
                              date=datetime.now(UTC), version=1)
        original = service.client.get_entity.side_effect
        service.client.get_entity.side_effect = lambda reference: fixture if reference == -100 else original(reference)
        route = TelegramRoutes(service)
        commands = (
            ("/addgroup -100", "Confirm group change"), ("/selectgroup -100", "Confirm group change"),
            ("/rmgroup -100", "Confirm group change"), ("/listgroups", "Quiz"),
            ("/addhost 42", "Confirm host change"), ("/rmhost 42", "Confirm host change"),
            ("/listhosts", "42"), ("/addhosts -100 42", "Confirm hosts"),
            ("/addadmin -100 42", "Confirm hosts"), ("/deladmin -100 42", "Confirm host change"),
            ("/authorizegroup -100 on", "Confirm organizer authorization"),
            ("/addcontext " + SAMPLE.read_text(), "Confirm knowledge change"),
            ("/editcontext " + SAMPLE.read_text(), "Confirm knowledge change"),
            ("/listcontext", "No facts"), ("/viewcontext example", "Fact not found"),
            ("/rmcontext example", "Confirm knowledge change"), ("/clearcontext CLEAR", "Confirm knowledge change"),
            ("/testcontext Fixture question?", "NO_ANSWER"), ("/context Example v1", "Example (v1)"),
            ("/context clear", "Active context: none"), ("/listcsv", "No banks"),
            ("/statistics", "Knowledge scopes:"), ("/admins", "42"),
            ("/addans Q: Fixture question?\nA: Fixture answer", "saved"),
            ("/delans 1", "Confirm action"),
        )
        for command, expected in commands:
            await route.text(command)
            assert expected in route.output, command
        await route.text("/addsudo 90")
        await route.text("/rmsudo 90")
        assert not service.storage.sudo_users()
        assert service.storage.hosts()[-100] == {42}
    asyncio.run(scenario())
