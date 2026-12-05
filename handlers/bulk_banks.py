# Created by @shuklaji
"""Review and commit independent external bank files."""
import csv
import hashlib
import json
from collections import defaultdict
from copy import copy
from dataclasses import asdict, dataclass

from core.knowledge import parse_facts
from core.normalizer import normalize
from handlers.csv_import import parse_csv
from handlers.knowledge import load_knowledge

MAX_FILES = 10
MAX_CSV_BYTES = 20 * 1024 * 1024
MAX_CONTEXT_BYTES = 512_000


@dataclass(frozen=True)
class Upload:
    name: str
    digest: str
    records: tuple
    error: str = ""


@dataclass(frozen=True)
class Review:
    file: Upload
    error: str
    questions: int
    aliases: int = 0
    duplicates: int = 0
    conflicts: int = 0
    verified: int = 0


def parse_upload(kind, name, content):
    digest = hashlib.sha256(content).hexdigest()
    try:
        limit = MAX_CSV_BYTES if kind == "csv" else MAX_CONTEXT_BYTES
        if not 0 < len(content) <= limit:
            raise ValueError("File size exceeds the upload limit or file is empty.")
        if kind == "csv":
            rows = parse_csv(content)
        else:
            text = content.decode("utf-8-sig")
            json.loads(text)
            rows = parse_facts(text)
        return Upload(name, digest, tuple(rows))
    except (ValueError, csv.Error) as exc:
        return Upload(name, digest, (), str(exc)[:150])


def csv_keys(row):
    return {normalize(value) for value in (row.question, *row.aliases)}


def review(db, matcher, kind, files):
    table = "csv_imports" if kind == "csv" else "knowledge_banks"
    digests = {digest for digest, in db.execute(f"SELECT digest FROM {table}")}
    fact_ids = {identifier for identifier, in db.execute("SELECT id FROM knowledge")} if kind != "csv" else set()
    pending = defaultdict(set)
    for file in files:
        if not file.error and kind == "csv":
            for row in file.records:
                for key in csv_keys(row):
                    pending[key].add(row.answer)
    reviews = []
    seen_questions = set()
    for file in files:
        error = file.error or ("Duplicate file." if file.digest in digests else "")
        if not error and kind != "csv":
            ids = {fact.id for fact in file.records}
            if ids & fact_ids:
                error = "Duplicate fact IDs: " + ", ".join(sorted(ids & fact_ids)[:4])
            else:
                fact_ids.update(ids)
        if error:
            reviews.append(Review(file, error, 0))
            continue
        digests.add(file.digest)
        if kind == "csv":
            duplicates = conflicts = 0
            for row in file.records:
                question = normalize(row.question)
                if question in matcher.exact or question in seen_questions:
                    duplicates += 1
                seen_questions.add(question)
                for key in csv_keys(row):
                    existing = (*matcher.exact.get(key, ()), *matcher.aliases.get(key, ()))
                    if len(pending[key]) > 1 or any(hit.entry.answer != row.answer for hit in existing):
                        conflicts += 1
                        break
            reviews.append(Review(file, "", len(file.records), sum(len(row.aliases) for row in file.records),
                                  duplicates, conflicts))
        else:
            reviews.append(Review(file, "", len(file.records), verified=sum(f.verified for f in file.records)))
    return reviews


def review_files(manager, kind, files):
    with manager.lock, manager.storage.connect() as db:
        return review(db, manager.matcher, kind, files)


def import_files(manager, kind, reviewed, authorized):
    results = []
    with manager.lock:
        with manager.storage.connect() as db:
            if not authorized():
                return results
            # Recheck exact bytes and IDs against the committed snapshot before writing.
            accepted = [item.file for item in reviewed if not item.error]
            for item in review(db, manager.matcher, kind, accepted):
                file = item.file
                if item.error:
                    results.append(f"{file.name}: skipped · {item.error}")
                    continue
                if kind == "csv":
                    rows = list(dict.fromkeys(file.records))
                    bank = manager.storage.insert(db, file.name, rows)
                    db.execute("INSERT INTO csv_imports(bank_id,digest) VALUES (?,?)", (bank, file.digest))
                    count = len(rows)
                else:
                    bank = db.execute("INSERT INTO knowledge_banks(name,digest) VALUES (?,?)",
                                      (file.name, file.digest)).lastrowid
                    db.executemany("INSERT INTO knowledge(id,payload,bank_id) VALUES (?,?,?)",
                                   ((fact.id, json.dumps(asdict(fact), ensure_ascii=False), bank)
                                    for fact in file.records))
                    count = len(file.records)
                results.append(f"{file.name}: bank {bank} · {count} imported")
            matcher = rebuild(manager, db, kind)
        manager.matcher = matcher
    return results


def rebuild(manager, db, kind):
    if kind == "csv":
        return manager._load(db)
    matcher = copy(manager.matcher)
    matcher.knowledge = load_knowledge(db)
    return matcher


def list_banks(manager, kind):
    with manager.storage.connect() as db:
        if kind == "csv":
            return db.execute("""SELECT b.id,b.name,count(e.id),0,coalesce(i.imported_at,'Legacy date unavailable')
                FROM banks b LEFT JOIN entries e ON e.bank_id=b.id LEFT JOIN csv_imports i ON i.bank_id=b.id
                GROUP BY b.id ORDER BY b.id""").fetchall()
        return db.execute("""SELECT b.id,b.name,count(k.id),
                coalesce(sum(json_extract(k.payload,'$.verified')=1),0),
                coalesce(b.imported_at,'Legacy date unavailable')
                FROM knowledge_banks b LEFT JOIN knowledge k ON k.bank_id=b.id
                GROUP BY b.id ORDER BY b.id""").fetchall()


def delete_banks(manager, kind, identifiers, authorized):
    table = "banks" if kind == "csv" else "knowledge_banks"
    with manager.lock:
        with manager.storage.connect() as db:
            if not authorized():
                return 0
            count = sum(db.execute(f"DELETE FROM {table} WHERE id=?", (identifier,)).rowcount
                        for identifier in identifiers)
            matcher = rebuild(manager, db, kind) if count else manager.matcher
        manager.matcher = matcher
    return count
