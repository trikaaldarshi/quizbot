# Created by @shuklaji
"""Deterministic, source-cited lookup of reviewed local topic facts."""

import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, fields
from functools import lru_cache
from datetime import date

from rapidfuzz.distance import Levenshtein

from core.normalizer import normalize

ATTRIBUTES = {
    "maximum leverage": ("maximum leverage", "max leverage", "highest leverage"),
    "tick size": ("tick size", "price increment"),
    "cumulative trading volume": ("cumulative trading volume",),
    "minimum trading volume": ("minimum trading volume", "required trading volume"),
    "delisting date": ("delisting date", "when will", "when is", "removed", "cease"),
    "delisting time": ("delisting time", "what time", "at what time", "utc"),
    "settlement date": ("settlement date", "when settle", "when will positions settle"),
    "settlement time": ("settlement time",),
    "active orders": ("active orders", "active order", "pending orders", "open orders"),
    "conditional orders": ("conditional orders", "conditional order", "trigger orders"),
    "settlement rules": ("settlement rules", "positions settled", "positions be settled", "positions settle", "settle open positions"),
    "settlement price": ("settlement price", "price calculation"),
    "registration deadline": ("registration deadline", "last day to register", "registration close"),
    "campaign end date": ("campaign end date", "campaign end", "event end"),
    "individual reward": ("individual reward", "per person reward"),
    "maximum reward": ("maximum reward", "max reward", "earn up to"),
    "total prize pool": ("total prize pool", "overall prize pool"),
    "minimum eligibility": ("minimum eligibility", "minimum requirement"),
    "daily reward": ("daily reward", "reward per day"),
}
SYMBOL = re.compile(r"\b[a-z0-9]{2,}(?:usdt|usdc|usd)\b")
CONSTRAINTS = {
    "spot", "derivatives", "futures", "perpetual", "individual", "team", "squad", "daily",
    "total", "minimum", "maximum", "before", "after", "not", "except", "without",
    "eligible", "ineligible", "registration", "deadline", "start",
}
ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")


@dataclass(frozen=True)
class Fact:
    id: str
    topic: str
    entity: str
    event_type: str
    attribute: str
    value: str
    source: str
    event_version: str
    units: str = ""
    conditions: str = ""
    synonyms: tuple = ()
    verified: bool = False


def parse_facts(text):
    if len(text.encode()) > 512_000:
        raise ValueError("Knowledge input exceeds 500 KB.")
    if text.lstrip().startswith(("{", "[")):
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("facts", [data])
    else:
        data = []
        for block in re.split(r"\n\s*\n", text.strip()):
            row = {}
            for line in block.splitlines():
                key, colon, value = line.partition(":")
                if not colon or key.strip() not in {field.name for field in fields(Fact)}:
                    raise ValueError("Review this text and label its facts using the import specification.")
                row[key.strip()] = value.strip()
            row["verified"] = row.get("verified", "").casefold() == "true"
            row["synonyms"] = [part.strip() for part in row.get("synonyms", "").split("|") if part.strip()]
            data.append(row)
    if not isinstance(data, list) or not 1 <= len(data) <= 200:
        raise ValueError("Supply 1 to 200 facts.")
    output = []
    for row in data:
        if not isinstance(row, dict):
            raise ValueError("Each fact must be an object.")
        row = dict(row)
        synonyms = row.pop("synonyms", [])
        if not isinstance(synonyms, list) or any(not isinstance(v, str) or len(v) > 100 for v in synonyms):
            raise ValueError("Synonyms must be short strings.")
        try:
            fact = Fact(**row, synonyms=tuple(synonyms))
        except TypeError:
            raise ValueError("Check the required fact fields.") from None
        for key, value in asdict(fact).items():
            if key not in {"verified", "synonyms"} and (
                    not isinstance(value, str) or len(value) > 1000 or
                    (key not in {"units", "conditions"} and not value.strip())):
                raise ValueError("Fact fields must be short, nonempty strings.")
        if not ID.fullmatch(fact.id) or type(fact.verified) is not bool:
            raise ValueError("Check fact ID and verification flag.")
        if len(normalize(fact.topic).split()) == 0 or not normalize(fact.entity) or not normalize(fact.attribute):
            raise ValueError("Topic, entity and attribute need searchable text.")
        output.append(fact)
    if len({fact.id for fact in output}) != len(output):
        raise ValueError("Fact IDs must be unique in the import.")
    return output


MONTHS = "january february march april may june july august september october november december".split()
MONTH_NUMBERS = {name: i for i, name in enumerate(MONTHS, 1)}
MONTH_NUMBERS.update({name[:3]: i for i, name in enumerate(MONTHS, 1)})
DATE_WORDS = re.compile(r"\b(" + "|".join(MONTH_NUMBERS) + r") (\d{1,2})(?: (20\d{2}))?\b")


def clues(text):
    """Typed date and value clues. Yearless dates are separate lookup keys."""
    values = set()
    for match in DATE_WORDS.finditer(text):
        year = int(match[3]) if match[3] else None
        try:
            value = date(year or 2000, MONTH_NUMBERS[match[1]], int(match[2]))
        except ValueError:
            continue
        values.add(("date", value.isoformat() if year else value.strftime("%m-%d")))
    for match in re.finditer(r"\b20\d{2}-\d{2}-\d{2}\b", text):
        values.add(("date", match[0]))
    for match in re.finditer(r"\b(\d+(?:\.\d+)?) (x|usdt|usd|usdc|utc|%)\b|\b(\d+(?:\.\d+)?) (%)", text):
        values.add(("value", f"{match[1] or match[3]} {match[2] or match[4]}"))
    for match in re.finditer(r"\b(\d{1,2})(?::(\d{2}))? (am|pm) utc\b|\b(\d{1,2}):(\d{2}) utc\b", text):
        hour = (int(match[1]) % 12 + (12 if match[3] == "pm" else 0)) if match[1] else int(match[4])
        values.add(("time", f"{hour:02}:{int(match[2] or match[5] or 0):02}"))
    return values


def event_kind(text):
    words = set(text.split())
    if words & {"delisting", "delisted", "settled", "delist"}:
        return "delisting"
    if words & {"listing", "listed", "listings"}:
        return "listing"
    if "competition" in words or "campaign" in words:
        return "campaign"
    return None


class KnowledgeAnswer(str):
    """Detailed diagnostic text with independently rendered reply data."""

    def __new__(cls, diagnostic, reply, facts):
        result = super().__new__(cls, diagnostic)
        result.reply = reply
        result.facts = tuple(facts)
        return result


class Knowledge:
    def __init__(self, facts, bank_names=None):
        self.bank_names = bank_names or {}
        self.scopes = defaultdict(lambda: defaultdict(list))
        self.names = defaultdict(set)
        self.terms = defaultdict(set)
        self.aliases = defaultdict(set)
        self.symbols = defaultdict(list)
        self.related = defaultdict(list)
        self.by_clue = defaultdict(set)
        self.by_event = defaultdict(set)
        self.by_edition = defaultdict(set)
        self.unverified_entities = defaultdict(set)
        for fact in facts:
            scope = normalize(fact.topic), normalize(fact.event_version)
            attribute = normalize(fact.attribute)
            if not fact.verified:
                self.unverified_entities[scope[1], event_kind(normalize(fact.event_type))].add(normalize(fact.entity))
            if fact.verified:
                record = (*scope, normalize(fact.entity), normalize(fact.event_type))
                self.related[record].append(fact)
                kind = event_kind(record[3])
                if kind:
                    self.by_event[kind].add(record)
                self.by_edition[scope[1]].add(record)
                for clue in clues(normalize(f"{fact.value} {fact.units}")):
                    self.by_clue[clue].add(record)
                    if clue[0] == "date" and len(clue[1]) == 10:
                        self.by_clue["date", clue[1][5:]].add(record)
            self.scopes[scope][attribute].append(fact)
            self.aliases[scope].update((normalize(alias), attribute) for alias in fact.synonyms)
            self.aliases[scope].add((attribute, attribute))
            for name in {scope[0], normalize(fact.entity)}:
                self.names[name].add(scope)
                self.terms[name.split()[0]].add(name)
        for name in self.names:
            if SYMBOL.fullmatch(name):
                self.symbols[len(name)].append(name)
        self.match = lru_cache(maxsize=256)(self._match)

    def reverse(self, key, scope, named_scopes):
        words = set(key.split())
        if not words & {"which", "what"} or not words & {
                "contract", "contracts", "company", "token", "tokens", "pair", "pairs", "instrument", "instruments"}:
            return None, "unmatched"
        requested = clues(key)
        date_roles = {}
        for match in DATE_WORDS.finditer(key):
            preceding = key[:match.start()].rsplit(" ", 5)[-5:]
            if any(word.startswith(("deposit", "withdraw")) for word in preceding):
                role = "deposit" if any(word.startswith("deposit") for word in preceding) else "withdrawal"
            elif any(word.startswith(("end", "clos")) for word in preceding):
                role = "end"
            else:
                continue
            for clue in clues(match[0]):
                date_roles[clue] = role
        kind = event_kind(key)
        plural = bool(words & {"contracts", "tokens", "pairs", "instruments"})
        expected = next((n for token, n in (("two", 2), ("three", 3), ("four", 4)) if token in words), None)
        relative = words & {"recently", "latest", "upcoming", "today"} or "this week" in key
        if words & {"not", "except", "without", "before", "after"}:
            return None, "unsupported_reverse_condition"
        if not kind and not requested:
            return None, "unmatched"
        batch = scope and scope[0] == "batch"
        if relative and not requested and not batch:
            return None, "relative_scope_required"
        if ("upcoming" in words or "this week" in key or "today" in words) and not any(
                typ == "date" and len(value) == 10 for typ, value in requested):
            return None, "relative_scope_required"
        postings = [self.by_clue.get(clue, set()) for clue in requested]
        if kind:
            postings.append(self.by_event.get(kind, set()))
        if scope:
            postings.append(self.by_edition.get(scope[1], set()))
        if not postings:
            return None, "unmatched"
        candidates = set.intersection(*map(set, sorted(postings, key=len)))
        if not candidates or len(candidates) > 128:
            return None, "missing_fact" if self.related else "unmatched"
        # Require all clues in the same verified entity/topic/edition/event record.
        compatible = {}
        symbols = set(SYMBOL.findall(key))
        for record in candidates:
            topic, edition, entity, event_type = record
            if named_scopes and (topic, edition) not in named_scopes:
                continue
            if scope and not batch and scope != (topic, edition):
                continue
            if "spot" in words and "spot" not in event_type.split():
                continue
            if words & {"perpetual", "perp"} and not set(event_type.split()) & {"perpetual", "perp"}:
                continue
            if "alpha" in words and "alpha" not in f"{topic} {event_type}".split():
                continue
            if symbols and entity not in symbols:
                continue
            facts = self.related[record]
            matched = {}
            for fact in facts:
                attr = normalize(fact.attribute)
                matched.setdefault(attr, []).append(fact)
            if any(len({(f.value, f.units, f.conditions) for f in facts}) > 1 for facts in matched.values()):
                return None, "conflicting_facts"
            evidence = []
            for clue in requested:
                matches = []
                for fact in facts:
                    attr = normalize(fact.attribute)
                    if clue[0] == "date":
                        attribute_words = set(attr.split())
                        role = date_roles.get(clue)
                        roles = {
                            "deposit": {"deposit", "deposits"},
                            "withdrawal": {"withdrawal", "withdrawals"},
                            "end": {"end", "ending", "deadline", "close"},
                        }
                        if role and not attribute_words & roles[role]:
                            continue
                        if not role and attribute_words & (roles["deposit"] | roles["withdrawal"]):
                            continue
                        if not role and kind == "listing" and not attribute_words & {"listing", "listed"}:
                            continue
                    if clue[0] == "value" and clue[1].endswith(" x") and "leverage" not in attr:
                        continue
                    if clue[0] == "value" and "rewards" in words and not set(attr.split()) & {"reward", "rewards", "pool"}:
                        continue
                    available = clues(normalize(f"{fact.value} {fact.units}"))
                    available |= {("date", val[5:]) for typ, val in available if typ == "date" and len(val) == 10}
                    if clue in available:
                        matches.append(fact)
                if not matches:
                    break
                evidence.extend(matches)
            else:
                if any(fact.conditions for fact in evidence):
                    if any(normalize(fact.conditions) not in key for fact in evidence if fact.conditions):
                        continue
                compatible.setdefault(entity, []).extend(evidence or facts)
        if not compatible:
            return None, "missing_fact"
        if (not plural and len(compatible) != 1) or (expected and len(compatible) != expected):
            return None, "ambiguous_entity"
        if batch and plural and self.unverified_entities.get((scope[1], kind), set()) - compatible.keys():
            return None, "incomplete_entity_list"
        if plural and expected is None and not batch:
            return None, "list_scope_required"
        if plural and not expected and len(compatible) < 2:
            return None, "incomplete_entity_list"
        answers, replies, matched_facts = [], [], []
        for entity, evidence in sorted(compatible.items()):
            first = evidence[0]
            sources = ", ".join(sorted({fact.source for fact in evidence}))
            editions = ", ".join(sorted({fact.event_version for fact in evidence}))
            replies.append(first.entity)
            matched_facts.extend(evidence)
            answers.append(f"{first.entity} · {editions}\nSource: {sources}")
        answer = "\n".join(answers)
        return (KnowledgeAnswer(answer, "\n".join(replies), matched_facts), "knowledge") if len(answer) <= 4000 else (None, "answer_too_long")

    def _match(self, key, active):
        padded = f" {key} "
        words = set(key.split())
        names = {name for word in words for name in self.terms.get(word, ()) if f" {name} " in padded}
        scope = tuple(map(normalize, active)) if active else None
        named_scopes = set().union(*(self.names[name] for name in names))
        reverse, reason = self.reverse(key, scope, named_scopes)
        if reason != "unmatched":
            return reverse, reason
        if scope and scope[0] == "batch":
            edition = scope[1]
            options = {candidate for name in names for candidate in self.names[name] if candidate[1] == edition}
            if len(options) != 1:
                return None, "ambiguous_topic" if options else "unmatched"
            scope = next(iter(options))
        symbols = set(SYMBOL.findall(key))
        unknown = symbols - self.names.keys()
        if unknown:
            # Never correct one valid symbol into another. Only correct an unknown
            # symbol with a unique one-edit result inside the selected event.
            if scope not in self.scopes and not names:
                return None, "unmatched"
            if len(unknown) != 1 or len(symbols) != 1 or scope is None:
                return None, "unknown_entity"
            symbol = next(iter(unknown))
            alternatives = [name for name in self.symbols.get(len(symbol), ())
                            if scope in self.names[name] and Levenshtein.distance(name, symbol, score_cutoff=1) == 1]
            if len(alternatives) != 1:
                return None, "unknown_entity"
            names.add(alternatives[0])
        if len(symbols) > 1 and (names or scope in self.scopes):
            return None, "ambiguous_entity"
        scoped = set().union(*(self.names[name] for name in names))
        if words & {"now", "updated"} and not active and scoped:
            return None, "event_version_required"
        if scope:
            if scoped and scope not in scoped:
                return None, "conflicting_topic"
            scoped = {scope} if scope in self.scopes else set()
        if len(scoped) != 1:
            return None, "ambiguous_topic" if scoped else "unmatched"
        scope = next(iter(scoped))
        topic_words = set(scope[0].split())
        if "delisting" in words and "delisting" not in topic_words:
            return None, "conflicting_topic"
        attributes = {attribute for alias, attribute in self.aliases[scope] if alias and f" {alias} " in padded}
        for attribute, phrases in ATTRIBUTES.items():
            if any(f" {phrase} " in padded for phrase in phrases):
                attributes.add(attribute)
        if "delisting time" in attributes or any(a.startswith("settlement") for a in attributes):
            if "delisting date" in attributes and "date" not in words:
                attributes.discard("delisting date")
        if "settlement" in words and "date" in words:
            attributes.discard("delisting date")
            attributes.add("settlement date")
        if "settlement" in words and "time" in words:
            attributes.discard("delisting time")
            attributes.add("settlement time")
        if "settlement date" in attributes or "settlement time" in attributes:
            attributes.discard("settlement rules")
        if words & {"active", "conditional"} and "orders" in words:
            attributes.update(f"{kind} orders" for kind in words & {"active", "conditional"})
        if "delisting" not in topic_words and "delisting" not in words:
            if not {"delisting date", "delisting time"} & self.scopes[scope].keys():
                attributes -= {"delisting date", "delisting time"}
        if "delisting" in topic_words and not any(a.startswith("settlement") for a in attributes):
            if "time" in words:
                attributes.add("delisting time")
            if "date" in words and "registration" not in words:
                attributes.add("delisting date")
        if not attributes:
            return None, "unmatched"
        if not names and not active:
            return None, "unmatched"
        answers, replies, matched_facts = [], [], []
        numbers = {word for word in words if word[0].isdigit()}
        numbers -= set(scope[1].split())
        for attribute in sorted(attributes):
            facts = [fact for fact in self.scopes[scope].get(attribute, ()) if fact.verified]
            matches = []
            for fact in facts:
                evidence = set(normalize(" ".join((fact.topic, fact.event_type, fact.attribute,
                                                   fact.conditions))).split())
                # Numbers in the question must describe the topic or conditions,
                # rather than proposing a value for the answer.
                if not numbers <= evidence or not (words & CONSTRAINTS) <= evidence:
                    continue
                matches.append(fact)
            values = {(fact.value, fact.units, fact.conditions) for fact in matches}
            if len(values) != 1:
                return None, "conflicting_facts" if values else "missing_fact"
            fact = matches[0]
            value = " ".join(filter(None, (fact.value, fact.units)))
            condition = f" ({fact.conditions})" if fact.conditions else ""
            sources = ", ".join(sorted({item.source for item in matches}))
            reply_value = fact.value + fact.units if fact.units in {"x", "×", "%"} else value
            reply = f"{reply_value}{condition}"
            replies.append(f"{attribute.capitalize()}: {reply}" if len(attributes) > 1 else reply)
            matched_facts.extend(matches)
            answers.append(f"{attribute.capitalize()}: {value}{condition}\nSource: {sources}\nEdition: {fact.event_version}")
        answer = "\n\n".join(answers)
        return (KnowledgeAnswer(answer, "\n".join(replies), matched_facts), "knowledge") if len(answer) <= 4000 else (None, "answer_too_long")
