# Created by @shuklaji
"""Synthetic offline benchmark. Run each size in a fresh process for RSS."""
import argparse
import json
import resource
import statistics
import tempfile
from pathlib import Path
from time import perf_counter, perf_counter_ns
from core.matcher import Matcher
from database.models import Entry
from database.storage import Storage
from handlers.bank_manager import BankManager


def run(size):
    rows = [Entry(f'What is the reward for product {i}?', f'{i} USDT',
                  aliases=(f'Product {i} reward?', f'Reward for product {i}?')) for i in range(size)]
    started = perf_counter()
    index = Matcher((i, 1, row) for i, row in enumerate(rows))
    build = perf_counter() - started
    queries = []
    for i in range(100):
        n = i * (size // 100)
        queries.extend([(rows[n].question, rows[n].answer), (rows[n].aliases[0], rows[n].answer),
                        (f'What is the rewaard for product {n}?', rows[n].answer),
                        (f'What is the reward for product {size+n}?', None)])
    elapsed, correct, false, unmatched = [], 0, 0, 0
    for question, expected in queries:
        start = perf_counter_ns()
        result = index.match(question)
        elapsed.append((perf_counter_ns() - start) / 1000000)
        correct += result.answer == expected
        false += result.answer is not None and result.answer != expected
        unmatched += expected is not None and result.answer is None
    elapsed.sort()
    with tempfile.TemporaryDirectory() as directory:
        storage = Storage(Path(directory) / 'benchmark.db')
        manager = BankManager(storage)
        start = perf_counter()
        manager.add('synthetic benchmark', rows)
        reload_time = perf_counter() - start
    return dict(rows=size, aliases_per_row=2, queries=len(queries), accuracy=correct/len(queries),
                false_positive_rate=false/len(queries), unmatched_positive_rate=unmatched/300,
                p50_ms=statistics.median(elapsed), p95_ms=elapsed[int(len(elapsed)*.95)-1],
                p99_ms=elapsed[int(len(elapsed)*.99)-1], build_seconds=build,
                import_reload_seconds=reload_time, peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--size', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.size)))
