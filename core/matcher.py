from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter_ns
from types import MappingProxyType

from rapidfuzz.fuzz import ratio

from core.normalizer import normalize, signature
from database.models import Entry

STOP_WORDS = frozenset("what which who how when where is are the a an of in for does do be will to ka ki ke hai kya kitna".split())


@dataclass(frozen=True, slots=True)
class Record:
    bank_id: int
    entry_id: int
    entry: Entry
    key: str
    terms: frozenset[str]
    protected: tuple[str, ...]
    keywords: tuple[str, ...]
    exclusions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Match:
    method: str
    reason: str
    elapsed_ns: int
    answer: str | None = None
    banks: tuple[int, ...] = ()
    score: float | None = None
    entries: tuple[int, ...] = ()


def contains(text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {text} "


class Matcher:
    def __init__(self, entries=()):
        exact, aliases, terms = defaultdict(list), defaultdict(list), defaultdict(list)
        for entry_id, bank_id, entry in entries:
            key = normalize(entry.question)
            words = frozenset(key.split())
            keywords = tuple(map(normalize, entry.keywords))
            record = Record(bank_id, entry_id, entry, key, words - STOP_WORDS,
                            signature(key.split()), keywords, tuple(map(normalize, entry.exclude)))
            exact[key].append(record)
            for alias in set(map(normalize, entry.aliases)) - {key}:
                aliases[alias].append(record)
            searchable = record.terms | frozenset(" ".join(keywords).split())
            for term in searchable:
                terms[record.protected, term].append(record)
        self.exact, self.aliases, self.terms = (
            MappingProxyType({key: tuple(value) for key, value in mapping.items()})
            for mapping in (exact, aliases, terms)
        )

    def match(self, question: str) -> Match:
        started = perf_counter_ns()
        key = normalize(question)
        exact = self.exact.get(key, ())
        aliases = self.aliases.get(key, ())
        if exact or aliases:
            rows = [(row, "exact", None) for row in exact]
            rows.extend((row, "alias", None) for row in aliases)
            return self._resolve(key, rows, started)

        words = frozenset(key.split())
        protected = signature(key.split())
        context = words - STOP_WORDS
        candidates = {}
        for word in context:
            for record in self.terms.get((protected, word), ()):
                candidates[record.entry_id] = record
        plausible = []
        for record in candidates.values():
            if any(contains(key, phrase) for phrase in record.exclusions):
                continue
            score = ratio(key, record.key)
            if record.keywords and all(contains(key, phrase) for phrase in record.keywords):
                if record.terms & context and score >= 65:
                    plausible.append((record, "keyword", score))
            elif len(record.terms & context) >= 2 and score >= 88:
                plausible.append((record, "fuzzy", score))
        return self._resolve(key, plausible, started)

    @staticmethod
    def _resolve(key, candidates, started):
        rows = [row for row in candidates
                if not any(contains(key, phrase) for phrase in row[0].exclusions)]
        if not rows:
            return Match("none", "unmatched", perf_counter_ns() - started)
        banks = tuple(sorted({row.bank_id for row, _, _ in rows}))
        entries = tuple(sorted({row.entry_id for row, _, _ in rows}))
        if len({row.entry.answer for row, _, _ in rows}) > 1:
            return Match("none", "ambiguous", perf_counter_ns() - started,
                         banks=banks, entries=entries)
        priority = {"exact": 3, "alias": 2, "keyword": 1, "fuzzy": 0}
        row, method, score = max(rows, key=lambda item: (priority[item[1]], item[2] or 0))
        return Match(method, "matched", perf_counter_ns() - started,
                     row.entry.answer, banks, score, entries)
