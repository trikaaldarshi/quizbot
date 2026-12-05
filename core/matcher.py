# Created by @shuklaji

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from time import perf_counter_ns
from types import MappingProxyType

from rapidfuzz.fuzz import ratio

from core.normalizer import clean_question, normalize, signature
from core.retrieval import Retrieval, tokens, constraints, requested_attributes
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
    candidate_count: int = 0


def contains(text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {text} "


class Matcher:
    def __init__(self, entries=()):
        exact, aliases, terms = defaultdict(list), defaultdict(list), defaultdict(list)
        scopes = set()
        records = []
        self.abbreviations = defaultdict(list)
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
            if re.search(r"\b(mean|meaning|stand|full form|abbreviation)\b", key):
                for acronym in re.findall(r"\b[A-Z][A-Z0-9]{1,7}\b", entry.question):
                    self.abbreviations[normalize(acronym)].append(record)
            records.append(record)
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

        self.retrieval = Retrieval(records)
        self.scope_labels = {f"{category} {version}": (category, version) for category, version in scopes}
        self.scopes = tuple(sorted(
            ((f"{category} {version} ", category, version) for category, version in scopes),
            key=lambda scope: (-len(scope[0]), scope[0]),
        ))

    def match(self, question: str, active_context: tuple[str, str] | None = None) -> Match:
        started = perf_counter_ns()
        if question.lstrip()[:1].lower() == "q" or any(mark in question for mark in ("&", "**", "__")):
            question = clean_question(question)
        if getattr(self, "fixed", None) is not None:
            fixed = self.fixed.match(question)
            if fixed.answer is not None or fixed.reason == "ambiguous":
                return fixed
        key = normalize(question)
        if re.search(r"\b(current|live|today|now)\b", key) and re.search(r"\b(price|funding rate|market cap)\b", key):
            return Match("none", "dynamic_data", perf_counter_ns() - started)
        label, separator, body = question.partition(":")
        if separator and normalize(label) in self.scope_labels:
            category, version = self.scope_labels[normalize(label)]
            return self._match(normalize(body), started, (category, version), full_key=key)

        active = tuple(map(normalize, active_context)) if active_context else None
        label, separator, _ = question.partition(":")
        if separator:
            label = normalize(label)
            categories = {category for _, category, _ in self.scopes}
            if active:
                categories.add(active[0])
            if (len(label.split()) >= 2 or any(label.startswith(f"{category} ") for category in categories)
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
                return (row.category in {"fixed terms", "general knowledge"} or ((not row.category or row.category == scope[0])
                        and (not row.version or row.version == scope[1])))
            return scope is None or (row.category, row.version) == scope

        exact = self.exact.get(key, ())
        aliases = self.aliases.get(key, ())
        if full_key is not None:
            exact = (*exact, *self.exact.get(full_key, ()))
            aliases = (*aliases, *self.aliases.get(full_key, ()))
        if scope is not None:
            exact = tuple(row for row in exact if in_scope(row))
            aliases = tuple(row for row in aliases if in_scope(row))
        if not exact and not aliases:
            abbreviations = tuple(row for row in self.abbreviations.get(key, ()) if in_scope(row))
            if abbreviations:
                return self._resolve([(row, "abbreviation", 100.0, True) for row in abbreviations], started)
        if exact or aliases:
            rows = [(row, "exact", None, True) for row in exact]
            rows.extend((row, "alias", None, True) for row in aliases)
            return self._resolve(rows, started)

        query, semantic_rows, count = self.retrieval.candidates(key, scope, legacy)
        semantic = []
        query_text = " ".join(sorted(set(query)))
        task = constraints(query)[0]
        contextual = scope is not None or self.retrieval.explicit_category(key) is not None
        for row, variants in semantic_rows:
            if not in_scope(row) or not query:
                continue
            literal_score = ratio(key, row.key)
            use_intent = (len(key.split()) < len(row.key.split()) - 1
                          or task is not None or literal_score < 88)
            if not use_intent or any(contains(key, phrase) for phrase in row.exclusions):
                continue
            keyword_hits = sum(contains(key, phrase) for phrase in row.keywords)
            method = "keyword" if keyword_hits >= 2 and literal_score >= 65 else "intent"
            for variant_number, variant in enumerate(variants):
                compatible = self.retrieval.compatible(query, variant, scoped=contextual)
                supported = self._lexical_support(query, variant, scoped=contextual)
                if compatible and supported:
                    representation = self.retrieval.variant_texts[row.entry_id][variant_number]
                    score = 80 + 20 * ratio(query_text, representation) / 100
                    semantic.append((row, method, score, True))
        if semantic:
            return replace(self._resolve_semantic(semantic, started), candidate_count=count)

        knowledge = getattr(self, "knowledge", None)
        if knowledge and knowledge.scopes and not legacy:
            answer, reason = knowledge.match(key, scope)
            if reason != "unmatched":
                if answer is not None:
                    return Match("knowledge", "matched", perf_counter_ns() - started, answer)
                return Match("none", reason, perf_counter_ns() - started)

        if task is not None:
            return Match("none", "unmatched", perf_counter_ns() - started, candidate_count=count)

        words = frozenset(key.split())
        protected = signature(key.split())
        context = words - STOP_WORDS
        candidates = {}
        for word in context:
            posting = self.terms.get((protected, word), ())
            if len(posting) > 256:
                return Match("none", "candidate_limit", perf_counter_ns() - started,
                             candidate_count=len(posting))
            for record in posting:
                candidates[record.entry_id] = record
            if len(candidates) > 256:
                return Match("none", "candidate_limit", perf_counter_ns() - started,
                             candidate_count=len(candidates))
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
        return replace(self._resolve(plausible, started), candidate_count=len(candidates))

    @classmethod
    def _resolve_semantic(cls, rows, started):
        best = {}
        for row in rows:
            answer = row[0].entry.answer
            if answer not in best or row[2] > best[answer][2]:
                best[answer] = row
        ranked = sorted(best.values(), key=lambda row: -row[2])
        if ranked[0][2] < 88:
            return Match("none", "low_confidence", perf_counter_ns() - started)
        if len(ranked) > 1:
            if ranked[0][2] - ranked[1][2] < 8:
                return cls._resolve(rows, started)
            return cls._resolve([ranked[0]], started)
        return cls._resolve(rows, started)

    @staticmethod
    def _lexical_support(query, variant, scoped=False):
        content = {term for term in query if not term[0].isdigit()}
        if len(content) < 2:
            return scoped and (content == set(variant) or bool(requested_attributes(query)) and content <= set(variant))
        supporting = {"necessary", "requirement", "required", "qualify", "qualifying"} if "volume" in content else set()
        evidence = content - supporting
        overlap = evidence & set(variant)
        # Unknown lexical evidence still reduces confidence. A small amount of
        # conversational variation is allowed after mandatory fields agree.
        return len(overlap) >= 2 and len(overlap) / max(len(evidence), 1) >= .90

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
        priority = {"exact": 3, "alias": 2, "keyword": 1, "fuzzy": 0, "intent": 1, "abbreviation": 2}
        row, method, score, _ = max(rows, key=lambda item: (priority[item[1]], item[2] or 0))
        return Match(method, "matched", perf_counter_ns() - started,
                     row.entry.answer, banks, score, entries, len(rows))
