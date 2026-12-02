# Created by @shuklaji

import argparse
import math
from statistics import median
from time import perf_counter_ns

from core.matcher import Matcher
from core.normalizer import normalize
from database.models import Entry


def measure(operation, repetitions):
    samples = []
    for _ in range(repetitions):
        started = perf_counter_ns()
        operation()
        samples.append(perf_counter_ns() - started)
    samples.sort()

    def percentile(value):
        return samples[math.ceil(value * len(samples)) - 1]

    return tuple(value / 1000 for value in (
        median(samples), percentile(.95), percentile(.99), samples[-1]
    ))


def run(size, repetitions):
    index = Matcher((i + 1, 1, Entry(f"What is the rebate amount for product {i}?", str(i),
                                    aliases=(f"Product {i} rebate?",))) for i in range(size))
    target = size // 2
    exact = f"What is the rebate amount for product {target}?"
    alias = f"Product {target} rebate?"
    fuzzy = f"What is the rebatee amount for product {target}?"
    assert [index.match(query).method for query in (exact, alias, fuzzy)] == ["exact", "alias", "fuzzy"]
    key = normalize(exact)
    tasks = {
        "normalization": lambda: normalize(exact),
        "exact lookup": lambda: index.exact.get(key),
        "exact total": lambda: index.match(exact),
        "alias total": lambda: index.match(alias),
        "fuzzy total": lambda: index.match(fuzzy),
    }
    for label, task in tasks.items():
        task()
        values = measure(task, repetitions)
        print(f"{size:>7}  {label:<15}", "  ".join(f"{value:>9.2f}" for value in values))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=1000)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    print("   rows  operation         median µs     p95 µs     p99 µs     max µs")
    for bank_size in (100, 1000, 10000, 100000):
        run(bank_size, args.samples)
