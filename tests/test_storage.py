# Created by @shuklaji

from concurrent.futures import ThreadPoolExecutor

import pytest

from database.models import Entry
from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.csv_import import parse_csv, parse_manual


def test_csv_manual_conflicts_and_recovery(tmp_path):
    path = tmp_path / "quiz.sqlite3"
    banks = BankManager(Storage(path))
    entries = parse_csv(b'question,answer,aliases\n"Prize, amount",One,Pool|Reward\n')
    bank, count, duplicates, conflicts = banks.add("sample", entries * 2)
    assert (count, duplicates, conflicts) == (1, 1, [])
    assert banks.matcher.match("Pool").answer == "One"
    other, _, _, conflicts = banks.add("manual", parse_manual("Q: Pool\nA: Two\n\nQ: Date\nA: Monday"))
    assert conflicts == [1]
    assert banks.matcher.match("Pool").reason == "ambiguous"
    banks = BankManager(Storage(path))
    assert banks.matcher.match("Pool").reason == "ambiguous"
    assert banks.delete("banks", bank)
    entry_id, = banks.matcher.match("Pool").entries
    assert banks.delete("entries", entry_id)
    assert banks.matcher.match("Date").answer == "Monday"
    assert banks.list_banks() == [(other, "manual", 1)]


@pytest.mark.parametrize("data", [b"question,answer\n", b"question,answer\nx,",
                                    b"question,answer\nx,y,z", b"question,answer\nx,\xff",
                                    b"question,answer,answer\nx,y,z"])
def test_invalid_csv(data):
    with pytest.raises(ValueError):
        parse_csv(data)


def test_concurrent_updates(tmp_path):
    banks = BankManager(Storage(tmp_path / "quiz.sqlite3"))
    def add(number):
        banks.add(str(number), [Entry(f"Question {number}", str(number))])

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(add, range(32)))
    assert len(banks.list_banks()) == 32
    assert all(banks.matcher.match(f"Question {i}").answer == str(i) for i in range(32))


def test_persistent_reservation(tmp_path):
    path = tmp_path / "quiz.sqlite3"
    storage = Storage(path)
    assert storage.record(-100, 1, 10, 10)
    assert storage.record(-100, 1, 11, 11)
    assert not storage.reserve(-100, 1, 10)
    assert storage.reserve(-100, 1, 11)
    assert not Storage(path).record(-100, 1, 12, 12)


def test_existing_message_database_gets_fingerprint_column(tmp_path):
    import sqlite3
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE messages (
            chat_id INTEGER, message_id INTEGER, revision INTEGER, reserved INTEGER DEFAULT 0,
            observed_at INTEGER, PRIMARY KEY(chat_id,message_id))""")
        db.execute("INSERT INTO messages VALUES (-100,1,10,1,10)")
    storage = Storage(path)
    assert not storage.record(-100, 1, 11, 11, "new")
    assert storage.record(-100, 2, 10, 10, "first")
    assert storage.record(-100, 2, 10, 10, "edit")
    assert not storage.reserve(-100, 2, 10, "first")
    assert storage.reserve(-100, 2, 10, "edit")
