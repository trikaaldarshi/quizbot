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
    listener = Listener(client, storage, banks, Mock(), 30)
    listener.publish_preview = AsyncMock()
    return listener, client


def event(message=1, sender=42, text="Q: What is the prize?", age=0, edit=False):
    date = datetime.now(UTC) - timedelta(seconds=age)
    return SimpleNamespace(chat_id=-100, sender_id=sender, id=message, date=date,
                           edit_date=datetime.now(UTC) if edit else None, raw_text=text,
                           get_input_chat=AsyncMock(return_value=-100))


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
        assert listener.publish_preview.await_count == 65
        client.send_message.assert_not_awaited()
        restarted = Listener(client, listener.storage, listener.banks, Mock(), 30)
        assert restarted.mode == "stopped"
        restarted.activate("reply", -100)
        await restarted.handle(burst[0])
        await restarted.handle(event(403))
        assert client.send_message.await_count == 1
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


def test_uncertain_send_and_stop(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("reply", -100)
        client.send_message.side_effect = ConnectionError
        await listener.handle(event())
        await listener.handle(event(edit=True))
        assert client.send_message.await_count == 1
        commands = Commands(client, 7, listener, listener.banks, listener.storage, Mock())
        await commands.execute("/stop", "")
        assert listener.mode == "stopped"

    asyncio.run(scenario())


def test_context_persists_and_applies_to_listener(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        client.is_connected = Mock(return_value=True)
        listener.banks.add("events", [
            Entry("What is the prize?", "July prize", category="Spot Arena", event_version="2026-07"),
            Entry("What is the prize?", "August prize", category="Spot Arena", event_version="2026-08"),
        ])
        commands = Commands(client, 7, listener, listener.banks, listener.storage, Mock())

        await commands.execute("/context", "Spot Arena 2026-07")
        assert "Spot Arena (2026-07)" in await commands.execute("/status", "")
        assert "July prize" in await commands.execute("/test", "What is the prize?")
        restarted = Listener(client, listener.storage, listener.banks, Mock(), 30)
        assert restarted.context == ("Spot Arena", "2026-07")
        assert restarted.mode == "stopped"
        restarted.publish_preview = AsyncMock()
        restarted.activate("preview")
        await restarted.handle(event(text="Q: Spot Arena 2026-08: What is the prize?"))
        assert "August prize" in restarted.publish_preview.await_args.args[0]
        await commands.execute("/context", "clear")
        assert await commands.execute("/context", "") == "Active context: none"
        assert listener.storage.get_context() is None

    asyncio.run(scenario())


def test_numbered_question_prefixes(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("reply", -100)
        valid = ("Q:", "Q1:", "Q2:", "Q3:", "Q4:", "q5:", "Q6:", "Q42:")
        invalid = ("Q0:", "Q01:", "Announcement Q3:", "Question 3:")
        for number, prefix in enumerate((*valid, *invalid), start=1):
            await listener.handle(event(number, text=f"{prefix} What is the prize?"))
        assert [call.kwargs["reply_to"] for call in client.send_message.await_args_list] == list(range(1, len(valid) + 1))

    asyncio.run(scenario())


def test_custom_question_format_applies_and_survives_restart(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("reply", -100)
        listener.set_question_format("Ques {n}: | Question: | Quiz.")
        for number, prefix in enumerate(("Ques 78:", "Question:", "QUIZ.", "Q3:", "Quiz!"), 1):
            await listener.handle(event(number, text=f"{prefix} What is the prize?"))
        assert [call.kwargs["reply_to"] for call in client.send_message.await_args_list] == [1, 2, 3]
        restarted = Listener(client, listener.storage, listener.banks, Mock(), 30)
        assert restarted.question_format == "Ques {n}: | Question: | Quiz."
        assert restarted.question_pattern.match("ques 999: What is the prize?")[1] == "What is the prize?"

    asyncio.run(scenario())


def test_settings_change_suppresses_waiting_reply(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("reply", -100)
        await listener.send_lock.acquire()
        task = asyncio.create_task(listener.handle(event()))
        await asyncio.sleep(0)
        commands = Commands(client, 7, listener, listener.banks, listener.storage, Mock())
        await commands.execute("/context", "New event 2027")
        listener.send_lock.release()
        await task
        client.send_message.assert_not_awaited()

    asyncio.run(scenario())


def test_stop_wins_over_pending_start(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        pending = asyncio.Event()
        async def get_me():
            await pending.wait()
            return SimpleNamespace(id=7)
        client.get_me = get_me
        commands = Commands(client, 7, listener, listener.banks, listener.storage, Mock())
        task = asyncio.create_task(commands.execute("/reply", "on"))
        await asyncio.sleep(0)
        listener.activate("stopped")
        pending.set()
        assert "Monitoring changed" in await task
        assert listener.mode == "stopped"

    asyncio.run(scenario())


def test_bank_change_suppresses_waiting_reply(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.activate("reply", -100)
        await listener.send_lock.acquire()
        task = asyncio.create_task(listener.handle(event()))
        await asyncio.sleep(0)
        listener.banks.delete("banks", 1)
        listener.send_lock.release()
        await task
        client.send_message.assert_not_awaited()

    asyncio.run(scenario())


def test_latest_edit_in_same_second_replaces_pending_answer(tmp_path):
    async def scenario():
        listener, client = setup_listener(tmp_path)
        listener.banks.add("other", [Entry("What is the other prize?", "Two")])
        listener.activate("reply", -100)
        await listener.send_lock.acquire()
        first = event(edit=True)
        second = event(text="Q: What is the other prize?", edit=True)
        second.edit_date = first.edit_date
        pending = asyncio.create_task(listener.handle(first))
        await asyncio.sleep(0)
        edited = asyncio.create_task(listener.handle(second))
        await asyncio.sleep(0)
        listener.send_lock.release()
        await asyncio.gather(pending, edited)
        client.send_message.assert_awaited_once_with(-100, "Two", reply_to=1, parse_mode=None)

    asyncio.run(scenario())
