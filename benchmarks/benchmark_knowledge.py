# Created by @shuklaji
"""Measure cold and cached lookup without Telegram or SQLite in the timed loop."""
import json
import resource
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from database.storage import Storage
from handlers.bank_manager import BankManager
from handlers.knowledge import manage


def main():
    sample = Path("examples/knowledge-delisting.json").read_text()
    scope = ("DEMOUSDT Delisting", "2030-04")
    with TemporaryDirectory() as directory:
        start = perf_counter_ns()
        banks = BankManager(Storage(Path(directory) / "benchmark.db"))
        empty_startup_ms = (perf_counter_ns() - start) / 1_000_000
        start = perf_counter_ns()
        manage(banks, "/addcontext", sample)
        import_ms = (perf_counter_ns() - start) / 1_000_000
        start = perf_counter_ns()
        banks = BankManager(banks.storage)
        startup_ms = (perf_counter_ns() - start) / 1_000_000
        queries = [
            ("When will DEMOUSDT be removed?", "2030-04-15"),
            ("At what time will trading cease?", "08:00"),
            ("What happens to pending orders?", "Cancelled"),
            ("What is the active and conditional order treatment?", "Conditional orders"),
            ("How will open positions be settled?", "settled automatically"),
            ("What is the settlement price?", None),
            ("When will DEMOUSDT and OTHERUSDT be removed?", None),
            ("When will spot DEMOUSDT be removed?", None),
        ]
        result = {"empty_startup_ms": empty_startup_ms, "startup_ms": startup_ms,
                  "import_ms": import_ms, "cases": len(queries)}
        for cold in (True, False):
            elapsed = []
            wrong = false = rejected = 0
            cache = banks.matcher.knowledge.match
            cache.cache_clear()
            hits = 0
            for _ in range(500):
                for question, expected in queries:
                    if cold:
                        hits += cache.cache_info().hits
                        cache.cache_clear()
                    start = perf_counter_ns()
                    answer = banks.matcher.match(question, scope).answer
                    elapsed.append((perf_counter_ns() - start) / 1_000_000)
                    if expected is None:
                        false += answer is not None
                        rejected += answer is None
                    elif answer is None or expected not in answer:
                        wrong += 1
            hits += cache.cache_info().hits
            elapsed.sort()
            size = len(elapsed)
            result["cold" if cold else "warm"] = {
                "p50_ms": statistics.median(elapsed),
                "p95_ms": elapsed[int(size * .95) - 1],
                "p99_ms": elapsed[int(size * .99) - 1],
                "max_ms": elapsed[-1],
                "matches_per_second": size / (sum(elapsed) / 1000),
                "cache_hit_rate": hits / size,
                "incorrect": wrong,
                "false_positives": false,
                "negative_rejections": rejected,
            }
        result["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
