# Created by @shuklaji
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Chat as BotChat, Message, User as BotUser
from datetime import datetime, UTC
from telethon.tl.types import User

from core.knowledge import Knowledge, parse_facts
from core.listener import Listener
from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.commands import Commands
from handlers.knowledge import manage
from handlers.panel import Panel

SAMPLE = Path(__file__).resolve().parents[1] / "examples/knowledge-delisting.json"
SCOPE = ("DEMOUSDT Delisting", "2030-04")


def test_reviewed_knowledge_resolution():
    facts = parse_facts(SAMPLE.read_text())
    index = Knowledge(facts)
    for question, expected in (
        ("when will demousdt be removed", "2030-04-15"),
        ("what time will trading cease", "08:00 UTC"),
        ("what happens to pending orders", "Cancelled"),
        ("how will open positions be settled", "settled automatically"),
        ("what is the active and conditional order treatment", "Conditional orders"),
        ("when will demxusdt be removed", "2030-04-15"),
    ):
        answer, reason = index.match(question, SCOPE)
        assert reason == "knowledge", (question, reason)
        assert expected in answer and "Fictional training example" in answer
    assert index.match("when will demousdt be removed", None)[0]
    for question, scope in (
        ("when will otherusdt be removed", None),
        ("when will demousdt and otherusdt be removed", SCOPE),
        ("when will demousdt be removed", (SCOPE[0], "2030-05")),
        ("when will demousdt be removed at 09:00", SCOPE),
        ("when will spot demousdt be removed", SCOPE),
        ("what is the settlement price", SCOPE),
    ):
        assert index.match(question, scope)[0] is None, question


def test_knowledge_snapshot_and_conflicts(tmp_path):
    banks = BankManager(Storage(tmp_path / "state.db"))
    manage(banks, "/addcontext", SAMPLE.read_text())
    query = "When will DEMOUSDT be removed?"
    assert "2030-04-15" in banks.matcher.match(query).answer
    old = banks.matcher
    old.match(query)
    assert old.knowledge.match.cache_info().hits > 0
    data = json.loads(SAMPLE.read_text())["facts"][0]
    data.update(id="other-date", value="2030-04-16", source="Another fictional source")
    manage(banks, "/addcontext", json.dumps(data))
    assert banks.matcher is not old
    assert banks.matcher.match(query).reason == "conflicting_facts"
    manage(banks, "/rmcontext", "other-date")
    assert "2030-04-15" in banks.matcher.match(query).answer
    assert BankManager(banks.storage).matcher.match(query).answer


def setup(tmp_path):
    storage = Storage(tmp_path / "state.db")
    storage.select_group(-100, "Quiz", "quiz")
    storage.select_group(-200, "Second", "")
    storage.select_group(-300, "No hosts", "")
    storage.select_group(-400, "No authorization", "")
    storage.select_group(-100, "Quiz", "quiz")
    with storage.connect() as db:
        db.executemany("INSERT INTO hosts VALUES (?,?)", ((-100, 42), (-200, 42), (-400, 42)))
    client = SimpleNamespace(is_connected=lambda: True, get_permissions=AsyncMock(), get_me=AsyncMock(return_value=User(id=8)),
                             get_entity=AsyncMock(side_effect=lambda user: User(id=int(user), first_name="Host")))
    log = Mock()
    banks = BankManager(storage)
    listener = Listener(client, storage, banks, log, 30)
    return Commands(client, 7, listener, banks, storage, log)


def test_reply_settings_restore_and_emergency_stop(tmp_path):
    async def scenario():
        command = setup(tmp_path)
        for group in (-100, -200, -300):
            await command.execute("/authorizegroup", f"{group} on")
        await command.execute("/start", "")
        result = await command.execute("/reply", "on")
        assert "-300: no hosts" in result
        assert "-400: organizer authorization required" in result
        assert command.listener.replying_to(-100) and command.listener.replying_to(-200)
        restarted = Listener(command.client, command.storage, command.banks, command.log, 30)
        assert restarted.reply_enabled and not restarted.replying_to(-100)
        restarted.activate("multi")
        await restarted.validate_reply_groups()
        assert restarted.replying_to(-100)
        generation = command.listener.generation
        await command.execute("/rmhosts", "-100 42")
        assert command.listener.generation > generation and not command.listener.hosts[-100]
        await command.execute("/rmgroup", "-200")
        assert not command.listener.replying_to(-200)
        await command.execute("/stop", "")
        assert command.storage.reply_settings()[:2] == (True, True)
        await command.execute("/reply", "off")
        assert command.storage.reply_settings()[:2] == (False, True)
    asyncio.run(scenario())


def test_picker_cleanup_late_updates_confirmation_and_removal(tmp_path):
    async def scenario():
        commands = setup(tmp_path)
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=10)),
                              send_message=AsyncMock(return_value=SimpleNamespace(message_id=10)),
                              edit_message_text=AsyncMock())
        panel = Panel(bot, commands, "tg://user?id=7")
        chat = BotChat(id=7, type="private")
        user = BotUser(id=7, is_bot=False, first_name="Owner")
        message = Message(message_id=10, date=datetime.now(UTC), chat=chat, from_user=user)
        def callback(key, revision=None):
            return SimpleNamespace(message=message, from_user=user,
                                   data=f"qb:{revision or panel.revision}:{key}", answer=AsyncMock())
        await panel.render()
        await panel.on_callback(callback("pick_hosts"))
        request = panel.picker[0]
        await panel.on_callback(callback("cancel"))
        assert panel.message_id == 10 and panel.pending is None and panel.picker is None
        assert "received" not in bot.send_message.await_args.kwargs["text"]
        def shared(identifier):
            return SimpleNamespace(chat=chat, from_user=user, text=None,
                users_shared=SimpleNamespace(request_id=identifier,
                    users=[SimpleNamespace(user_id=9), SimpleNamespace(user_id=10)]))
        await panel.on_message(shared(request))
        assert panel.pending is None
        await panel.on_callback(callback("pick_hosts"))
        await panel.on_message(shared(panel.picker[0]))
        assert panel.message_id == 10 and commands.storage.hosts()[-100] == {42}
        confirm = callback("confirm")
        await panel.on_callback(confirm)
        await panel.on_callback(confirm)
        assert commands.storage.hosts()[-100] == {9, 10, 42}
        await panel.on_callback(callback("remove_host"))
        await panel.on_callback(callback("drop_host:9"))
        await panel.on_callback(callback("drop_host:10"))
        await panel.on_callback(callback("confirm"))
        assert commands.storage.hosts()[-100] == {42}
        assert bot.send_message.await_args.kwargs["protect_content"] is False
    asyncio.run(scenario())


def test_failed_edit_uses_forwardable_inline_panel(tmp_path):
    async def scenario():
        commands = setup(tmp_path)
        bot = SimpleNamespace(
            edit_message_text=AsyncMock(side_effect=TelegramBadRequest(method=None, message="Edit failed")),
            send_rich_message=AsyncMock(side_effect=TelegramBadRequest(method=None, message="Rich unavailable")),
            send_message=AsyncMock(return_value=SimpleNamespace(message_id=11)),
        )
        panel = Panel(bot, commands, "tg://user?id=7")
        panel.message_id = 10
        await panel.render()
        assert panel.message_id == 11
        assert bot.send_message.await_args.kwargs["protect_content"] is False
        assert bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard
    asyncio.run(scenario())


def test_multiple_groups_and_pending_reply_cancellation(tmp_path):
    from database.models import Entry

    async def scenario():
        commands = setup(tmp_path)
        commands.banks.add("sample", [Entry("What is the reward?", "Fixture answer")])
        listener = commands.listener
        commands.client.send_message = AsyncMock()
        await commands.execute("/authorizegroup", "-100 on")
        await commands.execute("/authorizegroup", "-200 on")
        await commands.execute("/start", "")
        await commands.execute("/reply", "on")

        def event(group, identifier):
            return SimpleNamespace(chat_id=group, id=identifier, sender_id=42, raw_text="Q: What is the reward?",
                                   date=datetime.now(UTC), edit_date=None, get_input_chat=AsyncMock(return_value=group))

        await listener.handle(event(-100, 1))
        await listener.handle(event(-200, 2))
        assert [call.args[0] for call in commands.client.send_message.await_args_list] == [-100, -200]
        waiting = asyncio.Event()
        release = asyncio.Event()
        pending = event(-100, 3)

        async def destination():
            waiting.set()
            await release.wait()
            return -100

        pending.get_input_chat = destination
        task = asyncio.create_task(listener.handle(pending))
        await asyncio.wait_for(waiting.wait(), 3)
        await commands.execute("/reply", "off")
        release.set()
        await task
        assert commands.client.send_message.await_count == 2
    asyncio.run(scenario())


def test_unverified_facts_and_other_editions(tmp_path):
    banks = BankManager(Storage(tmp_path / "knowledge.db"))
    data = json.loads(SAMPLE.read_text())["facts"][0]
    data["verified"] = False
    manage(banks, "/addcontext", json.dumps(data))
    assert banks.matcher.match("When will DEMOUSDT be removed?").answer is None
    data["verified"] = True
    manage(banks, "/editcontext", json.dumps(data))
    data.update(id="next-edition", event_version="2030-05", value="2030-05-15")
    manage(banks, "/addcontext", json.dumps(data))
    assert banks.matcher.match("When will DEMOUSDT be removed?").reason == "ambiguous_topic"
    assert "2030-04-15" in banks.matcher.match("When will DEMOUSDT be removed?", SCOPE).answer
    assert "2030-05-15" in banks.matcher.match("When will DEMOUSDT be removed?", (SCOPE[0], "2030-05")).answer


def test_group_picker_confirmation_and_stale_message(tmp_path):
    from telethon.tl.types import Chat

    async def scenario():
        commands = setup(tmp_path)
        commands.client.get_entity = AsyncMock(return_value=Chat(
            id=555, title="New group", photo=None, participants_count=2,
            date=datetime.now(UTC), version=1))
        bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=10)),
                              send_message=AsyncMock(return_value=SimpleNamespace(message_id=10)), edit_message_text=AsyncMock())
        panel = Panel(bot, commands, "tg://user?id=7")
        chat = BotChat(id=7, type="private")
        user = BotUser(id=7, is_bot=False, first_name="Owner")
        await panel.render()
        await panel.navigate("pick_group")
        event = SimpleNamespace(chat=chat, from_user=user, text=None,
                                chat_shared=SimpleNamespace(request_id=panel.picker[0], chat_id=-555))
        await panel.on_message(event)
        assert -555 not in commands.listener.hosts
        data = f"qb:{panel.revision}:confirm"
        stale = SimpleNamespace(message=Message(message_id=11, date=datetime.now(UTC), chat=chat),
                                from_user=user, data=data, answer=AsyncMock())
        await panel.on_callback(stale)
        stale.answer.assert_awaited_once()
        assert -555 not in commands.listener.hosts
        await panel.on_callback(SimpleNamespace(message=Message(message_id=10, date=datetime.now(UTC), chat=chat),
                                                from_user=user, data=data, answer=AsyncMock()))
        assert commands.storage.selected_group() == -555
        assert -555 not in commands.listener.authorized_groups
    asyncio.run(scenario())


def test_forwardable_output_redacts_known_credentials(tmp_path):
    from core.metrics import EventLog

    async def scenario():
        commands = setup(tmp_path)
        secret = "fictional-test-secret"
        commands.log = EventLog([secret])
        try:
            bot = SimpleNamespace(send_rich_message=AsyncMock(return_value=SimpleNamespace(message_id=10)),
                                  send_message=AsyncMock(return_value=SimpleNamespace(message_id=10)))
            panel = Panel(bot, commands, "tg://user?id=7")
            await panel.render(body=f"Received {secret}")
            assert "[redacted]" in bot.send_message.await_args.kwargs["text"]
            assert secret not in bot.send_message.await_args.kwargs["text"]
            assert bot.send_message.await_args.kwargs["protect_content"] is False
        finally:
            commands.log.close()
    asyncio.run(scenario())
