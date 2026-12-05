# Context Knowledge benchmark results

Created by @shuklaji.

Baseline is main at `ce75129`. Both versions ran on the workspace computer with Python 3.12, using the same supplied CSV for compatibility and paraphrase tests. Knowledge benchmarks use the bundled fictional sample. Timing excludes Telegram delivery, RPC and SQLite deduplication. Peak RSS includes the entire benchmark process. No measurements were taken on Lightsail.

```sh
python -m benchmarks.benchmark_offline --size 50000
python -m benchmarks.benchmark_paraphrases --csv /path/to/compatibility.csv
python -m benchmarks.benchmark_knowledge
QUIZBOT_COMPAT_CSV=/path/to/compatibility.csv python -m pytest -q
```

## CSV matching before and after

The 50,000-row synthetic benchmark uses two aliases per row and 400 queries. All 400 queries produced the expected results in both runs, with zero false positives or unmatched positives.

| Version | p50 ms | p95 ms | p99 ms | Index build s | Import/reload s | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| before | 0.0307 | 0.0453 | 0.0655 | 5.96 | 9.56 | 531.7 |
| after | 0.0311 | 0.0464 | 0.1177 | 6.17 | 9.52 | 530.2 |

The supplied CSV benchmark includes direct, intent, paraphrased, ambiguous and unmatched lookups. Accuracy counts correct abstentions. Below are milliseconds for before and after.

| Class | Cases | Before p50/p95/p99 | After p50/p95/p99 | After accuracy | After false positive rate |
| --- | ---: | --- | --- | ---: | ---: |
| direct | 4464 | 0.0128 / 0.0183 / 0.0311 | 0.0132 / 0.0186 / 0.0364 | 100.00% | 0.00% |
| intent | 22 | 0.0498 / 0.0712 / 0.1148 | 0.0503 / 0.0634 / 0.0724 | 100.00% | 0.00% |
| paraphrased | 754 | 0.0691 / 0.1100 / 0.1461 | 0.0691 / 0.1037 / 0.1399 | 100.00% | 0.00% |
| ambiguous | 3 | 0.1529 / 0.1737 / 0.1759 | 0.1537 / 0.1755 / 0.1947 | 100.00% | 0.00% |
| unmatched | 12 | 0.0904 / 0.1361 / 0.1480 | 0.0930 / 0.1327 / 0.2294 | 100.00% | 0.00% |

The positive classes had zero unmatched queries in both runs. A separate run timed one canonical question and one alias per CSV row, ten repetitions each.

| Version | Lookup | p50 ms | p95 ms | p99 ms | Max ms |
| --- | --- | ---: | ---: | ---: | ---: |
| before | exact | 0.0100 | 0.0110 | 0.0207 | 0.1457 |
| before | alias | 0.0086 | 0.0096 | 0.0173 | 0.0302 |
| before | combined | 0.0091 | 0.0109 | 0.0200 | 0.1457 |
| after | exact | 0.0102 | 0.0112 | 0.0215 | 0.2087 |
| after | alias | 0.0086 | 0.0096 | 0.0184 | 0.0533 |
| after | combined | 0.0092 | 0.0110 | 0.0203 | 0.2087 |

## Knowledge lookup

The baseline has no knowledge lookup. The new benchmark runs eight cases 500 times, including five answered questions and three abstentions. Cold mode clears the cache before each query.

| Mode | p50 ms | p95 ms | p99 ms | Max ms | Matches/sec | Cache hits | Incorrect positives | False positives | Correct abstentions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cold | 0.0506 | 0.0630 | 0.0899 | 2.1229 | 19,241 | 0.00% | 0 | 0 | 1500/1,500 |
| warm | 0.0286 | 0.0377 | 0.0650 | 1.6805 | 31,920 | 99.80% | 0 | 0 | 1500/1,500 |

The five-fact example imported in 1.92 ms and reopened its persisted index in 0.34 ms. Empty database initialization was 6.83 ms. Peak RSS was 16.9 MiB. The corpus is small and measures the implemented rules, not general article comprehension or production traffic.
