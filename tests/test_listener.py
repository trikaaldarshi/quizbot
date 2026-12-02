# Created by @shuklaji

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from telethon.errors import FloodWaitError

from core.listener import Listener
from database.models import Entry
from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.commands import Commands


def setup_listener(tmp_path):
    storage = Storage(tmp_path / "state.sqlite3")
    with storage.connect() as db:
        db.execute("INSERT INTO groups VALUES (-100)")
        db.execute("INSERT INTO hosts VALUES (-100, 42)")
    banks = BankManager(storage)
    banks.add("sample", [Entry("What is the prize?", "One")])
    client = SimpleNamespace(send_message=AsyncMock())
    return Listener(client, storage, banks, Mock(), 30), client


def event(message=1, sender=42, text="Q: What is the prize?", age=0, edit=False):
    date = datetime.now(UTC) - timedelta(seconds=age)
    return SimpleNamespace(chat_id=-100, sender_id=sender, id=message, date=date,
                           edit_date=datetime.now(UTC) if edit else None, raw_text=text)


def test_burst_preview_edits_and_restart(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("preview")
        pending = event(400, text="Announcement")
        await listener.handle(pending)
        await listener.handle(event(400, edit=True))
        await listener.handle(event(401, age=120))
        await listener.handle(event(402, sender=53))
        burst = [event(i) for i in range(1, 65)]
        await asyncio.gather(*(listener.handle(item) for item in burst * 2))
        assert client.send_message.await_count == 65
        assert all(call.args[0] == "me" for call in client.send_message.await_args_list)
        restarted = Listener(client, listener.storage, listener.banks, Mock(), 30)
        assert restarted.mode == "stopped"
        restarted.activate("reply", -100)
        await restarted.handle(burst[0])
        await restarted.handle(event(403))
        assert client.send_message.await_count == 66
        assert client.send_message.await_args.args == (-100, "One")

    asyncio.run(scenario())


def test_stop_during_flood_wait(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("reply", -100)

        async def send(*args, **kwargs):
            asyncio.get_running_loop().call_soon(listener.activate, "stopped")
            raise FloodWaitError(request=None, capture=0)

        client.send_message.side_effect = send
        await listener.handle(event())
        assert client.send_message.await_count == 1
        assert listener.mode == "stopped"

    asyncio.run(scenario())


def test_uncertain_send_and_owner_command(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("reply", -100)
        client.send_message.side_effect = ConnectionError
        await listener.handle(event())
        await listener.handle(event(edit=True))
        assert client.send_message.await_count == 1
        commands = Commands(client, 7, listener, listener.banks, listener.storage, Mock())
        await commands.handle(SimpleNamespace(chat_id=7, sender_id=9, out=True, raw_text="/stop"))
        assert listener.mode == "reply"
        await commands.handle(SimpleNamespace(chat_id=7, sender_id=7, out=True, raw_text="/stop"))
        assert listener.mode == "stopped"

    asyncio.run(scenario())


def test_saved_messages_context_persists_and_applies_to_listener(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        client.is_connected = Mock(return_value=True)
        listener.banks.add("events", [
            Entry("What is the prize?", "July prize", category="Spot Arena", event_version="2026-07"),
            Entry("What is the prize?", "August prize", category="Spot Arena", event_version="2026-08"),
        ])
        commands = Commands(client, 7, listener, listener.banks, listener.storage, Mock())

        async def command(text, sender=7):
            await commands.handle(SimpleNamespace(chat_id=7, sender_id=sender, out=True, raw_text=text))

        await command("/context Spot Arena 2026-07", sender=8)
        assert listener.context is None
        await command("/context Spot Arena 2026-07")
        await command("/status")
        assert "Spot Arena (2026-07)" in client.send_message.await_args.args[1]
        await command("/test What is the prize?")
        assert "July prize" in client.send_message.await_args.args[1]
        restarted = Listener(client, listener.storage, listener.banks, Mock(), 30)
        assert restarted.context == ("Spot Arena", "2026-07")
        assert restarted.mode == "stopped"
        restarted.activate("preview")
        await restarted.handle(event(text="Q: Spot Arena 2026-08: What is the prize?"))
        assert "August prize" in client.send_message.await_args.args[1]
        await command("/context clear")
        await command("/context")
        assert client.send_message.await_args.args == ("me", "Active context: none")
        assert listener.storage.get_context() is None

    asyncio.run(scenario())
