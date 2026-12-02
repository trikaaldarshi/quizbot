# Created by @shuklaji

from dataclasses import replace
from pathlib import Path

import pytest

from core.matcher import Matcher
from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.csv_import import parse_csv

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CATEGORY = "Spot Trading Arena"
VERSION = "2026-07"
SOURCE = "https://announcements.bybit.com/en/article/spot-trading-arena-pick-your-pair-and-compete-for-a-share-of-200-000-usdt--art688c93e839f6/"
ENTRIES = parse_csv((EXAMPLES / "bybit-spot-trading-arena-quiz.csv").read_bytes())


def index(entries):
    return Matcher((i, i, entry) for i, entry in enumerate(entries, 1))


def test_canonical_bank_imports_and_retrieves(tmp_path):
    banks = BankManager(Storage(tmp_path / "quiz.sqlite3"))
    template, = parse_csv((EXAMPLES / "template.csv").read_bytes())
    assert template.answer == "100,000 USDT"
    assert len(ENTRIES) == 14
    assert all(len(row.aliases) == 5 and row.source == SOURCE for row in ENTRIES)
    assert banks.add("Bybit", ENTRIES)[1:] == (14, 0, [])
    matcher = banks.matcher
    for row in ENTRIES:
        for wording in (row.question, *row.aliases):
            assert matcher.match(wording).answer == row.answer
            assert matcher.match(f"{CATEGORY} {VERSION}: {wording}").answer == row.answer
    assert matcher.match("How big was the overall pool?").answer == "200,000 USDT"
    assert matcher.match("Leaderboard pool?").answer == "100,000 USDT"
    assert matcher.match("Minimum trading volume?").answer == "5,000 USDT"
    assert matcher.match("How much did each trader win?").answer is None
    assert matcher.match("Prize pool?").answer is None
    assert matcher.match("Did trading volume count?").answer is None


def test_event_context_and_explicit_override():
    entry = ENTRIES[0]
    second = replace(entry, event_version="2026-08", answer="300,000 USDT")
    third = replace(entry, category="Another Arena", answer="50,000 USDT")
    legacy, = parse_csv(b"question,answer\nOld question,Old answer\n")
    matcher = index([entry, second, third, legacy])
    active = (CATEGORY, VERSION)
    assert matcher.match("Total prize pool?").reason == "ambiguous"
    assert matcher.match("Total prize pool?", active).answer == entry.answer
    assert matcher.match("Total prize pool?", ("spot trading arena", "2026-08")).answer == second.answer
    assert matcher.match(f"{CATEGORY} 2026-08: Total prize pool?", active).answer == second.answer
    assert matcher.match(f"Another Arena {VERSION}: Total prize pool?", active).answer == third.answer
    assert matcher.match(f"{CATEGORY} 2026-09: Total prize pool?", active).reason == "unknown_event"
    assert matcher.match(f"Another Arena 2026-08: Total prize pool?", active).answer is None
    assert matcher.match("Old question", active).answer == "Old answer"
    assert matcher.match(f"{CATEGORY} {VERSION}: Old question", active).answer is None
    assert matcher.match("Total prize pool?", (CATEGORY, "2026-09")).answer is None
    assert index([entry, replace(entry, answer="Other")]).match("Total prize pool?", active).reason == "ambiguous"


def test_external_alias_collision_and_exclusion(tmp_path):
    first, second = ENTRIES[:2]
    collision = replace(second, aliases=("TOTAL PRIZE POOL?!", *second.aliases[1:]))
    banks = BankManager(Storage(tmp_path / "quiz.sqlite3"))
    assert banks.add("conflicts", [first, collision])[3] == [1, 2]
    assert banks.matcher.match("Total prize pool?", (CATEGORY, VERSION)).reason == "ambiguous"
    entry = replace(first, exclude=("overall",))
    assert index([entry]).match("How big was the overall pool?").answer == entry.answer


def test_utf8_bom_quoting_and_preservation(tmp_path):
    data = '\ufeffquestion,answer,aliases,keywords,exclude\r\n"  इनाम कितना?  ","  ₹1,000, ""verified""\nमात्र  ","इनाम?|पुरस्कार?",इनाम|पुरस्कार,team|leaderboard\r\n'
    row, = parse_csv(data.encode())
    assert row.question == "  इनाम कितना?  "
    assert row.answer == '  ₹1,000, "verified"\nमात्र  '
    assert row.aliases == ("इनाम?", "पुरस्कार?")
    assert row.keywords == ("इनाम", "पुरस्कार")
    assert row.exclude == ("team", "leaderboard")
    path = tmp_path / "quiz.sqlite3"
    BankManager(Storage(path)).add("UTF-8", [row])
    assert BankManager(Storage(path)).matcher.match("पुरस्कार?").answer == row.answer
    with pytest.raises(UnicodeDecodeError):
        parse_csv(b"question,answer\nQ,\xff\n")
