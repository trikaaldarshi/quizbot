# Created by @shuklaji
"""Delivery and owner diagnostics from a completed offline match."""
import re

from core.knowledge import KnowledgeAnswer
from core.normalizer import clean_question, normalize

# Explicit trailing annotations from older imported CSV banks. Keep prose,
# dates and conditions within the answer, including standalone reference URLs.
CSV_METADATA = re.compile(
    r"^(?:source(?: bank| url| reference)?|citation|matching (?:score|latency)|"
    r"event (?:edition|version)|edition|debug)\s*:\s*\S", re.I
)


def reply_text(answer):
    if isinstance(answer, KnowledgeAnswer):
        return answer.reply
    lines = answer.strip().splitlines()
    while len(lines) > 1 and (not lines[-1].strip() or CSV_METADATA.match(lines[-1].strip())):
        lines.pop()
    return re.sub(r"^answer\s*:\s*", "", "\n".join(lines), count=1, flags=re.I).strip()


def provenance(matcher, result):
    if isinstance(result.answer, KnowledgeAnswer):
        facts = result.answer.facts
        names = matcher.knowledge.bank_names
        return (tuple(sorted({names[fact.id] for fact in facts if fact.id in names})),
                tuple(sorted({fact.source for fact in facts if fact.source})))
    names = getattr(matcher, "bank_names", {})
    sources = set()
    for identifier in result.entries:
        match = matcher.retrieval.rows.get(identifier)
        if match and match[0].entry.source:
            sources.add(match[0].entry.source)
    return (tuple(names.get(bank, str(bank)) for bank in result.banks), tuple(sorted(sources)))


def diagnostic(question, result, banks, sources, *, normalized=None):
    lines = [
        f"Question: {question}", f"Normalized: {normalized if normalized is not None else normalize(clean_question(question))}",
        f"Answer: {result.answer or 'NO_ANSWER'}",
        f"Method: {result.method} · {result.elapsed_ns / 1e6:.3f} ms",
        f"Bank: {', '.join(banks) or '—'}", f"Source: {', '.join(sources) or '—'}",
    ]
    if result.score is not None:
        lines.append(f"Similarity: {result.score:.2f}")
    if result.answer is None:
        lines.append(f"Reason: {result.reason}")
    return "\n".join(lines)
