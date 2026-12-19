# Created by @shuklaji

import json
from threading import Lock

from core.matcher import Matcher
from core.normalizer import normalize
from core.validator import validate
from database.models import Entry
from handlers.knowledge import load_knowledge


class BankManager:
    def __init__(self, storage):
        self.storage = storage
        self.lock = Lock()
        with storage.connect() as db:
            self.matcher = self._load(db)

    @staticmethod
    def _load(db):
        def records():
            for entry_id, bank, payload in db.execute("SELECT entries.id,bank_id,payload FROM entries"):
                values = json.loads(payload)
                for key in ("aliases", "keywords", "exclude"):
                    values[key] = tuple(values[key])
                yield entry_id, bank, Entry(**values)

        matcher = Matcher(records())
        matcher.bank_names = dict(db.execute("SELECT id,name FROM banks"))
        ids = {row[0] for row in db.execute("SELECT id FROM banks WHERE name LIKE '[Fixed Terms] %'")}
        matcher.fixed = Matcher(row for row in ((r.entry_id, r.bank_id, r.entry)
                                for rows in matcher.exact.values() for r in rows) if row[1] in ids) if ids else None
        matcher.knowledge = load_knowledge(db)
        return matcher

    def add(self, name, entries):
        unique = {}
        for number, entry in enumerate(entries, 1):
            validate(entry)
            key = (normalize(entry.question), entry.answer, entry.category,
                   tuple(sorted(map(normalize, entry.aliases))),
                   tuple(sorted(map(normalize, entry.keywords))),
                   tuple(sorted(map(normalize, entry.exclude))), entry.source, entry.event_version)
            unique.setdefault(key, (number, entry))
        if not unique:
            raise ValueError("empty bank")
        with self.lock:
            with self.storage.connect() as db:
                bank = self.storage.insert(db, name, [entry for _, entry in unique.values()])
                updated = self._load(db)
            self.matcher = updated
        conflicts = []
        for number, entry in unique.values():
            keys = map(normalize, (entry.question, *entry.aliases))
            for key in keys:
                candidates = (*updated.exact.get(key, ()), *updated.aliases.get(key, ()))
                if any(record.entry.answer != entry.answer
                       for record in candidates):
                    conflicts.append(number)
                    break
        return bank, len(unique), len(entries) - len(unique), conflicts

    def delete(self, table, identifier):
        statement = {"banks": "DELETE FROM banks WHERE id=?", "entries": "DELETE FROM entries WHERE id=?"}[table]
        with self.lock:
            with self.storage.connect() as db:
                removed = db.execute(statement, (identifier,)).rowcount
                updated = self._load(db) if removed else self.matcher
            self.matcher = updated
        return bool(removed)

    def list_banks(self):
        with self.storage.connect() as db:
            return db.execute("""
                SELECT banks.id,name,count(entries.id) FROM banks
                LEFT JOIN entries ON bank_id=banks.id GROUP BY banks.id ORDER BY banks.id
                """).fetchall()
