# Created by @shuklaji
"""Transactional storage and publication of knowledge snapshots."""

import json
from copy import copy
from dataclasses import asdict

from core.knowledge import Fact, Knowledge


def load_knowledge(db):
    return Knowledge(Fact(**json.loads(payload)) for payload, in db.execute("SELECT payload FROM knowledge"))


def manage(banks, command, argument):
    from core.knowledge import parse_facts

    with banks.lock:
        with banks.storage.connect() as db:
            if command == "/listcontext":
                rows = db.execute("SELECT id,payload FROM knowledge ORDER BY id LIMIT 30 OFFSET ?",
                                  (max(0, int(argument or 0)),))
                return "\n".join(f"{identifier} · {fact['topic']} · {fact['attribute']}"
                                 for identifier, payload in rows if (fact := json.loads(payload))) or "No facts on this page."
            if command == "/viewcontext":
                row = db.execute("SELECT payload FROM knowledge WHERE id=?", (argument,)).fetchone()
                return row[0] if row else "Fact not found."
            if command in {"/addcontext", "/editcontext"}:
                facts = parse_facts(argument)
                for fact in facts:
                    payload = json.dumps(asdict(fact), ensure_ascii=False)
                    if command == "/addcontext":
                        if db.execute("SELECT 1 FROM knowledge WHERE id=?", (fact.id,)).fetchone():
                            raise ValueError("Fact ID exists. Use Edit Fact.")
                        db.execute("INSERT INTO knowledge VALUES (?,?)", (fact.id, payload))
                    elif not db.execute("UPDATE knowledge SET payload=? WHERE id=?", (payload, fact.id)).rowcount:
                        raise ValueError("Fact ID does not exist.")
                count = len(facts)
            elif command == "/rmcontext":
                count = db.execute("DELETE FROM knowledge WHERE id=?", (argument,)).rowcount
            else:
                if argument != "CLEAR":
                    raise ValueError("Type CLEAR to confirm.")
                count = db.execute("DELETE FROM knowledge").rowcount
            index = load_knowledge(db)
        matcher = copy(banks.matcher)
        matcher.knowledge = index
        banks.matcher = matcher
        return f"{count} fact(s) updated."
