# Created by @shuklaji
"""Benchmark an external CSV without modifying or publishing its contents."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
from time import perf_counter_ns

from core.matcher import Matcher
from handlers.csv_import import parse_csv


def cases(rows):
    groups = {name: [] for name in ('direct', 'intent', 'paraphrased', 'ambiguous', 'unmatched')}
    for row in rows:
        scope = (row.category, row.event_version)
        for wording in (row.question, *row.aliases):
            groups['direct'].extend(((wording, None, row.answer), (wording, scope, row.answer)))
        body = row.question.removeprefix('What is the ').removeprefix('What is ')
        if body.endswith(' for ' + row.category + '?'):
            body = body[:-len(' for ' + row.category + '?')]
        body = body.rstrip('?')
        groups['paraphrased'].extend((
            (f'Could you please tell me about {body} for {row.category}?', scope, row.answer),
            (f'For {row.category}, would you tell me about {body}?', scope, row.answer)))
    scope = ('South Asia Convert Go', '2026-12')
    for rank in range(1, 21):
        answer = '50 USDT' if rank <= 3 else '25 USDT' if rank <= 10 else '10 USDT'
        groups['intent'].append((f'South Asia Convert Go task 1 rank {rank} reward?', scope, answer))
    groups['intent'].extend((('task 2 minimum volume', scope, '10,000 USDT'),
                             ('task 1 7th rank reward', scope, '25 USDT')))
    questions = (
        "What's the minimum swap volume needed to qualify for Task 2 in South Asia Convert Go?",
        'South Asia Convert Go task 2 qualifying swap volume?',
        'How much swap volume is required for Task 2 of South Asia Convert Go?',
        'Task 2 minimum swap volume requirement South Asia Convert Go?',
        'South Asia Convert Go task 2 mein qualify karne ke liye kitna swap volume chahiye?')
    for question in questions:
        groups['paraphrased'].extend(((question, None, '10,000 USDT'), (question, scope, '10,000 USDT')))
    groups['ambiguous'] = [(question, None, None) for question in ('start date', 'end date', 'maximum leverage')]
    negatives = ('South Asia Convert Go task 3 minimum swap volume?',
                 'South Africa Convert Go task 2 minimum swap volume?',
                 'Another campaign task 2 minimum swap volume?',
                 'South Asia Convert Go task 2 maximum swap volume?',
                 'South Asia Convert Go task 2 required trading volume?',
                 'South Asia Convert Go task 2 minimum swap reward?',
                 'South Asia Convert Go task 2 temperature?',
                 'Who is eligible for South Asia Convert Go task 2?',
                 'South Asia Convert Go task 1 rank 21 reward?',
                 'Unknown Campaign 2099-01: maximum leverage?',
                 'quantum banana temperature?')
    groups['unmatched'] = [(question, scope, None) for question in negatives]
    groups['unmatched'].append(('task 2 minimum volume', None, None))
    return groups


def benchmark(path, repetitions):
    data = path.read_bytes()
    rows = parse_csv(data)
    matcher = Matcher((i, 1, row) for i, row in enumerate(rows, 1))
    report = {'csv_sha256': hashlib.sha256(data).hexdigest(), 'rows': len(rows),
              'aliases': sum(len(row.aliases) for row in rows),
              'event_scopes': len({(row.category, row.event_version) for row in rows}), 'groups': {}}
    for name, queries in cases(rows).items():
        elapsed, correct, false, unmatched, positives = [], 0, 0, 0, 0
        methods = Counter()
        for _ in range(repetitions):
            for question, scope, expected in queries:
                start = perf_counter_ns()
                result = matcher.match(question, scope)
                elapsed.append((perf_counter_ns() - start) / 1000000)
                correct += result.answer == expected
                false += result.answer is not None and result.answer != expected
                unmatched += expected is not None and result.answer is None
                positives += expected is not None
                methods[result.method] += 1
        elapsed.sort()
        report['groups'][name] = dict(unique_cases=len(queries), samples=len(elapsed),
            p50_ms=statistics.median(elapsed), p95_ms=elapsed[int(.95 * len(elapsed)) - 1],
            p99_ms=elapsed[int(.99 * len(elapsed)) - 1], accuracy=correct/len(elapsed),
            false_positive_rate=false/len(elapsed), unmatched_positive_rate=unmatched/positives if positives else None,
            no_answer_rate=methods['none']/len(elapsed), methods=dict(methods))
    assert path.read_bytes() == data
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--csv', type=Path, required=True)
    parser.add_argument('--repetitions', type=int, default=10)
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error('repetitions must be positive')
    print(json.dumps(benchmark(args.csv, args.repetitions), indent=2))
