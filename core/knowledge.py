# Created by @shuklaji
"""Deterministic, source-cited lookup of reviewed local topic facts."""

import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, fields
from functools import lru_cache

from rapidfuzz.distance import Levenshtein

from core.normalizer import normalize

ATTRIBUTES = {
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


class Knowledge:
    def __init__(self, facts):
        self.scopes = defaultdict(lambda: defaultdict(list))
        self.names = defaultdict(set)
        self.terms = defaultdict(set)
        self.aliases = defaultdict(set)
        self.symbols = defaultdict(list)
        for fact in facts:
            scope = normalize(fact.topic), normalize(fact.event_version)
            attribute = normalize(fact.attribute)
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

    def _match(self, key, active):
        padded = f" {key} "
        words = set(key.split())
        names = {name for word in words for name in self.terms.get(word, ()) if f" {name} " in padded}
        scope = tuple(map(normalize, active)) if active else None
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
        answers = []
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
            answers.append(f"{attribute.capitalize()}: {value}{condition}\nSource: {sources}")
        answer = "\n\n".join(answers)
        return (answer, "knowledge") if len(answer) <= 4000 else (None, "answer_too_long")
