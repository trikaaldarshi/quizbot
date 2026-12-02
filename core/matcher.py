# Created by @shuklaji

import re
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
    category: str
    version: str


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
        scopes = set()
        for entry_id, bank_id, entry in entries:
            key = normalize(entry.question)
            words = frozenset(key.split())
            keywords = tuple(map(normalize, entry.keywords))
            category, version = normalize(entry.category), normalize(entry.event_version)
            if category and version:
                scopes.add((category, version))
            record = Record(bank_id, entry_id, entry, key, words - STOP_WORDS,
                            signature(key.split()), keywords, tuple(map(normalize, entry.exclude)),
                            category, version)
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

        self.scopes = tuple(sorted(
            ((f"{category} {version} ", category, version) for category, version in scopes),
            key=lambda scope: (-len(scope[0]), scope[0]),
        ))

    def match(self, question: str, active_context: tuple[str, str] | None = None) -> Match:
        started = perf_counter_ns()
        key = normalize(question)
        for prefix, category, version in self.scopes:
            if key.startswith(prefix):
                return self._match(key[len(prefix):], started, (category, version), full_key=key)

        active = tuple(map(normalize, active_context)) if active_context else None
        label, separator, _ = question.partition(":")
        if separator:
            label = normalize(label)
            categories = {category for _, category, _ in self.scopes}
            if active:
                categories.add(active[0])
            if (any(label.startswith(f"{category} ") for category in categories)
                    or re.search(r" \d{4}(?:-\d{2}){1,2}$", label)):
                return Match("none", "unknown_event", perf_counter_ns() - started)

        if active:
            result = self._match(key, started, active)
            if result.reason != "unmatched":
                return result
            return self._match(key, started, active, legacy=True)
        return self._match(key, started)

    def _match(self, key, started, scope=None, *, full_key=None, legacy=False):
        def in_scope(row):
            if legacy:
                return ((not row.category or row.category == scope[0])
                        and (not row.version or row.version == scope[1]))
            return scope is None or (row.category, row.version) == scope

        exact = self.exact.get(key, ())
        aliases = self.aliases.get(key, ())
        if full_key is not None:
            exact = (*exact, *self.exact.get(full_key, ()))
            aliases = (*aliases, *self.aliases.get(full_key, ()))
        if scope is not None:
            exact = tuple(row for row in exact if in_scope(row))
            aliases = tuple(row for row in aliases if in_scope(row))
        if exact or aliases:
            rows = [(row, "exact", None, True) for row in exact]
            rows.extend((row, "alias", None, True) for row in aliases)
            return self._resolve(rows, started)

        words = frozenset(key.split())
        protected = signature(key.split())
        context = words - STOP_WORDS
        candidates = {}
        for word in context:
            for record in self.terms.get((protected, word), ()):
                candidates[record.entry_id] = record
        plausible = []
        for record in candidates.values():
            if not in_scope(record):
                continue
            keyword_hits = sum(contains(key, phrase) for phrase in record.keywords)
            exclusion_hits = sum(contains(key, phrase) for phrase in record.exclusions)
            overlap = len(record.terms & context)
            score = ratio(key, record.key)
            if keyword_hits >= 2 and overlap >= 2 and score >= 65:
                method = "keyword"
            elif overlap >= 2 and score >= 88:
                method = "fuzzy"
            else:
                continue
            # Exclusions indicate competing intent. Require stronger evidence
            # before answering while keeping the candidate for ambiguity checks.
            plausible.append((record, method, score, not exclusion_hits or score >= 97))
        return self._resolve(plausible, started)

    @staticmethod
    def _resolve(rows, started):
        if not rows:
            return Match("none", "unmatched", perf_counter_ns() - started)
        banks = tuple(sorted({row.bank_id for row, _, _, _ in rows}))
        entries = tuple(sorted({row.entry_id for row, _, _, _ in rows}))
        if len({row.entry.answer for row, _, _, _ in rows}) > 1:
            return Match("none", "ambiguous", perf_counter_ns() - started,
                         banks=banks, entries=entries)
        rows = [row for row in rows if row[3]]
        if not rows:
            return Match("none", "competing_context", perf_counter_ns() - started)
        priority = {"exact": 3, "alias": 2, "keyword": 1, "fuzzy": 0}
        row, method, score, _ = max(rows, key=lambda item: (priority[item[1]], item[2] or 0))
        return Match(method, "matched", perf_counter_ns() - started,
                     row.entry.answer, banks, score, entries)
