# Created by @shuklaji
import asyncio
import csv
from datetime import UTC, datetime
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.types import Chat, Message, User
import pytest

from core.knowledge import Fact, Knowledge
from core.matcher import Matcher
from core.normalizer import clean_question, normalize
from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.bulk_banks import delete_banks, import_files, list_banks, parse_upload, review_files
from handlers.csv_import import parse_csv
from handlers.panel import HOME, Panel
from test_context_overhaul import setup


def context_file(number, count=1, verified=True):
    return json.dumps({"facts": [dict(
        id=f"example-{number}-{index}", topic=f"Asset {number}", entity=f"Asset {number}",
        event_type="example", attribute=f"attribute {index}", value="Fictional value",
        source="Fictional fixture", event_version="2026", verified=verified) for index in range(count)]}).encode()


def csv_file(question, answer, alias="example alias"):
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(("question", "answer", "aliases"))
    writer.writerow((question, answer, alias))
    return output.getvalue().encode()


def add(manager, kind, files):
    return import_files(manager, kind, review_files(manager, kind, files), lambda: True)


@pytest.mark.parametrize("count", [1, 10])
def test_bulk_independent_banks_and_restart(tmp_path, count):
    storage = Storage(tmp_path / "quiz.db")
    manager = BankManager(storage)
    csvs = [parse_upload("csv", f"csv-{i}.csv", csv_file(f"test question {i}", str(i), f"alias {i}"))
            for i in range(count)]
    facts = [parse_upload("context", f"context-{i}.json", context_file(i, 200)) for i in range(count)]
    assert len(add(manager, "csv", csvs)) == count
    assert len(add(manager, "context", facts)) == count
    restarted = BankManager(storage)
    assert restarted.matcher.match("alias 0").answer == "0"
    csv_rows = list_banks(restarted, "csv")
    context_rows = list_banks(restarted, "context")
    assert len(csv_rows) == len(context_rows) == count
    assert sum(row[2] for row in context_rows) == count * 200
    assert all(row[3] == 200 and row[4] for row in context_rows)
    assert delete_banks(restarted, "csv", [row[0] for row in csv_rows], lambda: True) == count
    assert len(list_banks(restarted, "context")) == count
    assert not restarted.matcher.match("alias 0").answer
    assert delete_banks(restarted, "context", [context_rows[0][0]], lambda: True) == 1
    assert len(list_banks(BankManager(storage), "context")) == count - 1


def test_review_errors_duplicates_and_conflicts(tmp_path):
    manager = BankManager(Storage(tmp_path / "quiz.db"))
    first = parse_upload("csv", "first.csv", csv_file("Some question", "A"))
    second = parse_upload("csv", "second.csv", csv_file("Some question", "B"))
    invalid = parse_upload("csv", "broken.csv", b"invalid text")
    reviewed = review_files(manager, "csv", [first, first, second, invalid])
    assert reviewed[0].conflicts == reviewed[2].conflicts == 1
    assert reviewed[2].duplicates == 1
    assert reviewed[1].error and reviewed[3].error
    assert len(import_files(manager, "csv", reviewed, lambda: True)) == 2
    assert manager.matcher.match("example alias").reason == "ambiguous"
    assert review_files(manager, "csv", [first])[0].error
    fact = parse_upload("context", "one.json", context_file(1))
    changed = parse_upload("context", "two.json", context_file(1, verified=False))
    assert review_files(manager, "context", [fact, changed])[1].error.startswith("Duplicate fact IDs")
    add(manager, "context", [fact])
    assert review_files(manager, "context", [changed])[0].error.startswith("Duplicate fact IDs")


def test_legacy_unbanked_facts_migrate(tmp_path):
    import sqlite3
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE knowledge(id TEXT PRIMARY KEY,payload TEXT NOT NULL)")
        row = json.loads(context_file(1))["facts"][0]
        db.execute("INSERT INTO knowledge VALUES (?,?)", (row["id"], json.dumps(row)))
    manager = BankManager(Storage(path))
    bank, = list_banks(manager, "context")
    assert bank[1:] == ("Legacy knowledge", 1, 1, "Legacy date unavailable")


def test_panel_commands_and_queue_deletion(tmp_path):
    async def scenario():
        commands = setup(tmp_path)
        bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=20)),
                              edit_message_text=AsyncMock(),
                              download=AsyncMock(return_value=BytesIO(csv_file("Example question", "Fictional answer"))))
        panel = Panel(bot, commands, None)
        chat = Chat(id=7, type="private")
        user = User(id=7, first_name="Owner", is_bot=False)
        def message(text=None, document=None):
            return SimpleNamespace(chat=chat, from_user=user, text=text, document=document)
        async def button(key):
            event = SimpleNamespace(message=Message(message_id=20, chat=chat, date=datetime.now(UTC)),
                                    from_user=user, data=f"qb:{panel.revision}:{key}", answer=AsyncMock())
            await panel.on_callback(event)
            event.answer.assert_awaited_once()
        await panel.on_message(message("/menu"))
        markup = bot.send_message.await_args.kwargs["reply_markup"]
        assert [len(row) for row in markup.inline_keyboard] == [2, 2, 2, 2, 2, 1]
        for command in ("/settings", "/status", "/help", "/context", "/context clear", "/test test", "/reply status"):
            await panel.on_message(message(command))
        for key in HOME:
            await panel.navigate("home")
            await button(key)
            await panel.navigate("cancel")
        await panel.on_message(message("/start"))
        await panel.on_message(message("/addcsv"))
        await panel.on_message(message(document=SimpleNamespace(file_name="one.csv", file_size=70)))
        assert len(panel.upload_queues["csv"]) == 1
        await panel.on_message(message("/reply@quizpulse off"))
        assert not commands.listener.reply_enabled
        await panel.on_message(message("/addcsv"))
        assert len(panel.upload_queues["csv"]) == 1
        await button("review_upload")
        await button("import_upload")
        assert commands.banks.matcher.match("Example question").answer == "Fictional answer"
        await panel.on_message(message("/addcontext"))
        assert panel.input_mode == "upload_context"
        await panel.on_message(message("/stop"))
        assert commands.listener.mode == "stopped"
        await panel.on_message(message("/reply on"))
        assert commands.listener.mode == "stopped" and commands.listener.reply_enabled
        await panel.on_message(message("/delcontext"))
        await panel.on_message(message("/delcsv"))
        await button("delete_all")
        await panel.on_message(message("/cancel"))
        assert len(list_banks(commands.banks, "csv")) == 1
        await button("mark_bank:1:1")
        await button("delete_selected")
        await button("commit_delete")
        assert not list_banks(commands.banks, "csv")
    asyncio.run(scenario())


def test_prefixes_keep_factual_numbers_and_symbols():
    for prefix in ("Q1:", "Q1.", "Q1)", "q7:", "**Q8.**", "Q (3)—"):
        clean = clean_question(f"{prefix} What is the 7% cap for BTCUSDT &amp; ETHUSDT?")
        assert normalize(clean) == "what is the 7 % cap for btcusdt ethusdt"
    assert clean_question("Question about 7?") == "Question about 7?"


def fact(identifier, entity, kind, attribute, value, *, topic=None, edition="fictional-batch", units="", verified=True):
    return Fact(identifier, topic or entity, entity, kind, attribute, value, "Fictional source",
                edition, units, verified=verified)


def test_reverse_multiclue_batch_and_edition_isolation():
    records = [
        fact("a-date", "DEMOUSDT", "perpetual listing", "listing date", "2026-10-01"),
        fact("a-lev", "DEMOUSDT", "perpetual listing", "maximum leverage", "20", units="x"),
        fact("b-date", "MOCKUSDT", "perpetual listing", "listing date", "2026-10-01"),
        fact("b-lev", "MOCKUSDT", "perpetual listing", "maximum leverage", "10x"),
        fact("c-date", "SAMPLEUSDT", "perpetual listing", "listing date", "2026-10-02"),
        fact("c-lev", "SAMPLEUSDT", "perpetual listing", "maximum leverage", "20x"),
        fact("old-lev", "DEMOUSDT", "perpetual listing", "maximum leverage", "50x", edition="old"),
        fact("alpha-a", "Example A", "Alpha listing", "listed asset", "Example A"),
        fact("alpha-b", "Example B", "Alpha listing", "listed asset", "Example B"),
    ]
    knowledge = Knowledge(records)
    query = normalize("Which perpetual contract was newly listed on October 1, 2026, offering up to 20x leverage?")
    answer, reason = knowledge.match(query, None)
    assert reason == "knowledge" and "DEMOUSDT" in answer and "MOCKUSDT" not in answer
    assert knowledge.match(normalize("Which perpetual contract was listed October 1, 2026?"), None)[0] is None
    assert knowledge.match("what is the maximum leverage", None)[0] is None
    assert "50x" in knowledge.match("what is the maximum leverage", ("DEMOUSDT", "old"))[0]
    plural = "which tokens recently listed on alpha"
    assert knowledge.match(plural, None)[1] == "relative_scope_required"
    answer, _ = knowledge.match(plural, ("batch", "fictional-batch"))
    assert "Example A" in answer and "Example B" in answer
    incomplete = Knowledge(records + [fact("unreviewed", "Example C", "Alpha listing", "listed asset", "Example C", verified=False)])
    assert incomplete.match(plural, ("batch", "fictional-batch"))[1] == "incomplete_entity_list"


def test_authoritative_csv_admin_patterns():
    path = os.environ.get("QUIZBOT_COMPAT_CSV")
    if not path:
        pytest.skip("External bank unavailable.")
    rows = parse_csv(Path(path).read_bytes())
    matcher = Matcher((i, 1, row) for i, row in enumerate(rows, 1))
    assert matcher.match("q7: What is the tick size for DISUSDT TradFi Perpetual?").answer == "0.01"
    assert matcher.match("Q8. What is the maximum leverage for FETUSDT?").answer == "75x"
    assert matcher.match("Q8: What is the maximum leverage?").answer is None
    scope = ("FETUSDT", "2026-12-04")
    assert matcher.match("Q8) What is the maximum leverage?", scope).answer == "75x"
    # A reviewed test batch explicitly groups the two sourced listing rows.
    listings = [row for row in rows if row.question.startswith("What is the listed asset for ")
                and row.category.endswith("Alpha listing")]
    assert {row.answer for row in listings} == {"Kor Protocol", "PONS"}
    matcher.knowledge = Knowledge(Fact(str(i), row.category, row.answer, "Alpha listing",
                                       "listed asset", row.answer, row.source, "supplied-alpha", verified=True)
                                  for i, row in enumerate(listings))
    answer = matcher.match("q7: which tokens recently listed on Alpha ?", ("batch", "supplied-alpha")).answer
    assert "Kor Protocol" in answer and "PONS" in answer


def test_admin_question_batch_with_available_evidence():
    path = os.environ.get("QUIZBOT_COMPAT_CSV")
    if not path:
        pytest.skip("External bank unavailable.")
    rows = parse_csv(Path(path).read_bytes())
    matcher = Matcher((i, 1, row) for i, row in enumerate(rows, 1))
    listings = [row for row in rows if row.question.startswith("What is the listed asset for ")
                and row.category.endswith("Alpha listing")]
    matcher.knowledge = Knowledge(Fact(str(i), row.category, row.answer, "Alpha listing",
                                       "listed asset", row.answer, row.source, "supplied-alpha", verified=True)
                                  for i, row in enumerate(listings))
    questions = (Path(__file__).parent / "fixtures/admin_questions.txt").read_text().splitlines()
    assert len(questions) == 42
    for number, question in enumerate(questions, 1):
        scope = ("batch", "supplied-alpha") if number == 32 else None
        result = matcher.match(question, scope)
        if number == 32:
            assert result.method == "knowledge" and all(row.answer in result.answer for row in listings)
        elif number == 33:
            assert result.answer == "0.01"
        else:
            # This bank supplies no verified answer to these specific wordings.
            assert result.answer is None, (number, result)


def test_related_facts_keep_dates_and_conditions_distinct():
    facts = [
        fact("one-close", "DEMO stock", "perpetual competition", "campaign end date", "2026-10-29"),
        fact("one-reward", "DEMO stock", "perpetual competition", "total reward pool", "100000", units="USDT"),
        fact("two-close", "MOCK stock", "perpetual competition", "campaign end date", "2026-10-29"),
        fact("two-reward", "MOCK stock", "perpetual competition", "total reward pool", "90000", units="USDT"),
        fact("three-close", "ODD token", "spot delisting", "delisting date", "2026-10-28"),
        fact("three-deposits", "ODD token", "spot delisting", "deposit deadline", "2026-10-27"),
    ]
    k = Knowledge(facts)
    answer, _ = k.match(normalize("Which company's perpetual contract is featured in the competition ending on October 29, 2026 with up to 100,000 USDT in rewards?"), None)
    assert "DEMO stock" in answer and "MOCK stock" not in answer
    text = "Which token's Spot trading pair is scheduled to be delisted on October 28, 2026, with deposits halting on October 27, 2026?"
    answer, _ = k.match(normalize(text), None)
    assert "ODD token" in answer
    assert k.match(normalize(text.replace("October 27", "October 26")), None)[0] is None


def test_delete_pagination_keeps_stable_selection(tmp_path):
    async def scenario():
        commands = setup(tmp_path)
        manager = commands.banks
        add(manager, "csv", [parse_upload("csv", f"{i}.csv", csv_file(f"Question {i}", str(i), f"alias {i}"))
                             for i in range(10)])
        bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=20)),
                              edit_message_text=AsyncMock())
        panel = Panel(bot, commands, None)
        await panel.navigate("delete_csv")
        await panel.navigate("mark_bank:1:1")
        await panel.navigate("bank_next")
        assert panel.bank_page == 1
        await panel.navigate("mark_bank:9:9")
        await panel.navigate("delete_selected")
        assert panel.bank_deletion == ("csv", (1, 9))
        await panel.navigate("commit_delete")
        assert {row[0] for row in list_banks(manager, "csv")} == {2, 3, 4, 5, 6, 7, 8, 10}
    asyncio.run(scenario())
