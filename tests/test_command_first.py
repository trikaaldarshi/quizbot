# Created by @shuklaji
import asyncio
import itertools
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from aiogram.types import Chat, Document, Message, Update, User as BotUser
from telethon.errors import UserNotParticipantError
from telethon.tl.types import Chat as SessionChat, User

from core.listener import Listener
from core.match_output import reply_text
from database.storage import Storage
from handlers.knowledge import manage
from test_context_overhaul import SAMPLE, setup
from test_registered_commands import TelegramRoutes


def test_group_switch_and_multiple_hosts(tmp_path):
    async def scenario():
        commands = setup(tmp_path)
        route = TelegramRoutes(commands)
        await route.text("/test on")

        def resolve(ref):
            if ref == -999:
                raise ValueError("Unavailable group")
            if ref == -100:
                return SessionChat(id=100, title="Original quiz", photo=None, participants_count=4,
                                   date=datetime.now(UTC), version=1)
            if ref == -555:
                return SessionChat(id=555, title="New quiz", photo=None, participants_count=4,
                                   date=datetime.now(UTC), version=1)
            if ref == "@host1":
                return User(id=10, first_name="Example")
            return User(id=int(ref))

        commands.client.get_entity.side_effect = resolve

        async def permissions(group, peer):
            if getattr(peer, "id", None) == 31:
                raise UserNotParticipantError(None)

        commands.client.get_permissions.side_effect = permissions
        await route.text("/addgroup -100")
        assert "already configured" in route.output and commands.listener.mode == "test"
        await route.text("/addgroup -999")
        assert commands.listener.target_group == -100 and commands.listener.mode == "test"
        await route.text("/addgroup @quiz")
        assert commands.listener.target_group == -100
        await route.text("/addgroup -555")
        assert commands.listener.target_group == -555 and commands.listener.mode == "stopped"
        assert not commands.listener.hosts[-555]
        assert commands.storage.hosts()[-100] == {42}
        await route.text("/addhosts @host1 10 20 31")
        assert "added" in route.output and "not a member" in route.output
        assert commands.storage.hosts()[-555] == {10, 20}
        await route.text("/rmhosts @host1 20")
        assert not commands.storage.hosts()[-555]
        await route.text("/reply on")
        assert commands.listener.mode == "stopped"
    asyncio.run(scenario())


def test_legacy_target_and_mode_migration(tmp_path):
    commands = setup(tmp_path)
    storage = commands.storage
    storage.save_reply_settings(True, False)
    selected = Listener(commands.client, storage, commands.banks, commands.log, 30)
    assert (selected.target_group, selected.saved_mode, selected.mode) == (-100, "off", "stopped")
    with storage.connect() as db:
        db.execute("DELETE FROM selected_group")
    assert Storage(storage.path).monitoring_target() == (None, "", "off")
    storage.select_group(-100, "Quiz", "")
    asyncio.run(commands.monitor("test", "on"))
    restarted = Listener(commands.client, Storage(storage.path), commands.banks, commands.log, 30)
    assert restarted.saved_mode == "test" and restarted.mode == "stopped"


def test_answer_only_and_private_diagnostics(tmp_path):
    async def scenario():
        commands = setup(tmp_path)
        route = TelegramRoutes(commands)
        from database.models import Entry
        commands.banks.add("Quotes.csv", [Entry(
            "What is the fixture payout?", "Answer: 100,000 USDT\nSource: https://example.test/csv\nEdition: 2030",
            source="https://example.test/csv")])
        manage(commands.banks, "/addcontext", SAMPLE.read_text())
        commands.client.send_message = AsyncMock()
        counter = itertools.count(1)

        async def ask(question):
            event = SimpleNamespace(chat_id=-100, id=next(counter), sender_id=42,
                                    raw_text=f"Q1: {question}", date=datetime.now(UTC),
                                    edit_date=None, get_input_chat=AsyncMock(return_value=-100))
            await commands.listener.handle(event)

        await route.text("/reply on")
        await ask("What is the fixture payout?")
        await ask("When will DEMOUSDT be removed?")
        await ask("What happens to pending orders for DEMOUSDT?")
        await ask("Unknown fixture question about DOGEUSDT?")
        assert [call.args[1] for call in commands.client.send_message.await_args_list] == [
            "100,000 USDT", "2030-04-15", "Cancelled (When trading ceases)",
        ]
        await route.text("/test on")
        assert commands.listener.mode == "test" and not commands.listener.reply_enabled
        await ask("What is the fixture payout?")
        assert "Quotes.csv" in route.output and "https://example.test/csv" in route.output
        assert "Q1: What is the fixture payout?" in route.output
        await ask("When will DEMOUSDT be removed?")
        assert "Fictional training example" in route.output and "Manual knowledge" in route.output
        assert route.requests[-1].protect_content is False
        await ask("Unknown fixture question about DOGEUSDT?")
        assert "NO_ANSWER" in route.output and "Reason:" in route.output
        assert commands.client.send_message.await_count == 3
    asyncio.run(scenario())


def test_csv_reply_retains_dates_units_and_conditions():
    assert reply_text("Answer: 75x only for eligible contracts.\nSource: https://example.test") == (
        "75x only for eligible contracts.")
    assert reply_text("April 15, 2030 at 08:00 UTC") == "April 15, 2030 at 08:00 UTC"


def test_upload_caption_and_reply_reuse_bulk_workflow(tmp_path):
    async def scenario():
        commands = setup(tmp_path)
        route = TelegramRoutes(commands)
        route.bot.download = AsyncMock(side_effect=lambda doc: BytesIO(
            SAMPLE.read_bytes() if doc.file_name.endswith(".json") else b"question,answer\nFixture question?,Fixture answer\n"))
        chat = Chat(id=7, type="private")
        owner = BotUser(id=7, first_name="Owner", is_bot=False)
        csv_doc = Document(file_id="quiz-csv", file_unique_id="csv-1", file_name="questions.csv", file_size=128)
        json_doc = Document(file_id="quiz-json", file_unique_id="json-1", file_name="facts.json", file_size=2048)
        date = datetime.now(UTC)
        attached = Message(message_id=5, date=date, chat=chat, from_user=owner, caption="/addcsv", document=csv_doc)
        replied = Message(message_id=6, date=date, chat=chat, from_user=owner, document=json_doc)
        command = Message(message_id=7, date=date, chat=chat, from_user=owner, text="/addcontext", reply_to_message=replied)
        for index, item in enumerate((attached, command)):
            await route.dispatcher.feed_update(route.bot, Update(update_id=50 + index, message=item))
            await route.button("review_upload")
            await route.button("import_upload")
        assert commands.banks.matcher.match("Fixture question?").answer == "Fixture answer"
        result = commands.banks.matcher.match("When will DEMOUSDT be removed?")
        assert result.answer.reply == "2030-04-15"
        assert "facts.json" in await commands.execute("/banks", "")
    asyncio.run(scenario())


def test_dashboard_retains_icons_and_falls_back(tmp_path):
    async def scenario():
        route = TelegramRoutes(setup(tmp_path))
        initial = route.bot.session.make_request
        attempted = []

        async def request(bot, method, timeout=None):
            if isinstance(method, SendMessage):
                attempted.append(method.reply_markup.inline_keyboard)
                if len(attempted) == 1:
                    assert any(button.icon_custom_emoji_id for row in attempted[0] for button in row)
                    raise TelegramBadRequest(method, "Bad Request: custom emoji not allowed")
            return await initial(bot, method, timeout)

        route.bot.session.make_request = request
        await route.text("/start")
        assert len(attempted) == 2
        assert not any(button.icon_custom_emoji_id for row in attempted[1] for button in row)
        assert [button.text for button in attempted[1][0]] == ["Reply ON", "Test ON"]
        assert route.requests[-1].protect_content is False
    asyncio.run(scenario())
