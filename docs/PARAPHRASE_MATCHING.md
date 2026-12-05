> Created by [@shuklaji](https://t.me/shuklaji).

# Candidate retrieval and paraphrase validation

This follows up PR #5 commit `1a324b6` using the supplied external bank. It contains 372 questions, 1,860 aliases and 46 event scopes. Its bytes were unchanged throughout testing. The CSV itself is kept outside Git. Raw aggregate measurements and its SHA-256 identifier are in `paraphrase_benchmark_results.json`.

## Confirmed cause and fix

The correct Task 2 row answers `10,000 USDT`. The old candidate intersection treated every known lexical token as mandatory. `qualify` appeared in another record but was absent from this row and its aliases, so it eliminated the correct candidate. The later all-token subset check would reject the same query even if retrieval returned it. A special alias would hide both defects.

Retrieval now intersects structured campaign/scope, task, track, requested attribute, numerical and rank constraints first. Supporting words vote through a weighted union of RAM postings. Informative terms receive higher IDF weights, and precomputed BM25 weights order candidates. The top 64 candidates are reranked with precomputed token representations and RapidFuzz. Posting expansion and total candidate counts are bounded. A tied shortlist boundary fails closed. None of this performs database, network or full-record scans.

Qualification/requirement phrases become minimum-volume intent only when they request volume and do not ask who is eligible. `required trading volume`, `volume needed to qualify`, `minimum qualifying volume` and `kitna volume chahiye` can therefore retrieve a minimum-volume record. Maximum remains distinct. Swap and trading volume remain distinct, with an omitted product inferred only under sufficient event context. Outside volume requests, required and qualify retain their meaning. The original fuzzy thresholds remain unchanged.

Campaign names are separated from the requested attribute before scoring. This also prevents the BTC/ETH words in a combined campaign name from obscuring which asset's effective date was requested. Explicit campaign/category and task/track checks cannot be replaced by soft lexical similarity. Unqualified numbered-task questions require sufficient context.

Approximate intent acceptance requires 90% lexical evidence coverage after contextual supporting-phrase handling, compatible hard fields and an intent confidence of at least 88. Competing answer scores need an eight-point separation. Ties and insufficient separation return NO_ANSWER. Exact questions and aliases retain their existing direct lookup and conflict behavior.

## Tests

The complete suite passed **100 tests in 1.36 seconds** on Python 3.12.14, including the supplied external bank. This preserves all 4,464 direct question/alias checks and all 23 rank-boundary checks. All five full supplied paraphrases retrieve `10,000 USDT` with or without active South Asia context. The sixth short query retrieves it only with sufficient context.

Two unseen conversational wordings per row cover all 46 scopes. All 744 wordings pass both globally with explicit campaign wording and with selected event context, for 1,488 checks. These are controlled templates rather than a representative sample of unrestricted user language. Negative tests cover wrong tasks, tracks, campaigns and regions, minimum/maximum, swap/trading, reward/volume, unknown attributes and ambiguous questions. Required and eligible remain meaningful outside threshold requests. Other factual numbers retain their order while task position is independent.

Tests take the bank from `QUIZBOT_COMPAT_CSV`. Four external-bank tests skip when the file is unavailable. Reproduce the full run with the actual external file available.

```sh
QUIZBOT_COMPAT_CSV=/path/to/bybit_announcements_quiz_2026-12-05.csv .venv/bin/python -m pytest -q
.venv/bin/python -m benchmarks.benchmark_paraphrases --csv /path/to/bybit_announcements_quiz_2026-12-05.csv --repetitions 10
```

## Separate query-class benchmarks

The same harness ran against `1a324b6` and this implementation on the same machine, with ten repetitions per case. Time measures the complete in-memory match call in milliseconds, including abstention. Telegram and SQLite operations are excluded. Direct lookup results are reported separately from paraphrases.

| Class | Cases | Version | p50 ms | p95 ms | p99 ms | Accuracy | False positives | Unmatched positives |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| direct | 4464 | before | 0.0127 | 0.0185 | 0.0276 | 100.00% | 0.00% | 0.00% |
| intent | 22 | before | 0.0435 | 0.0568 | 0.0634 | 100.00% | 0.00% | 0.00% |
| paraphrased | 754 | before | 0.0877 | 0.1404 | 0.1897 | 49.47% | 0.00% | 50.53% |
| ambiguous | 3 | before | 0.1035 | 0.1351 | 0.1416 | 0.00% | 100.00% | N/A |
| unmatched | 12 | before | 0.0610 | 0.2780 | 0.2829 | 100.00% | 0.00% | N/A |
| direct | 4464 | after | 0.0128 | 0.0182 | 0.0296 | 100.00% | 0.00% | 0.00% |
| intent | 22 | after | 0.0496 | 0.0680 | 0.1148 | 100.00% | 0.00% | 0.00% |
| paraphrased | 754 | after | 0.0689 | 0.1147 | 0.1609 | 100.00% | 0.00% | 0.00% |
| ambiguous | 3 | after | 0.1507 | 0.1716 | 0.1881 | 100.00% | 0.00% | N/A |
| unmatched | 12 | after | 0.0896 | 0.1621 | 0.1848 | 100.00% | 0.00% | N/A |

Accuracy includes correct abstentions. False-positive rate counts any incorrect nonempty answer over all cases in that class. Unmatched-positive rate counts missing answers over supported positive queries. The ambiguous and unmatched classes have no positive queries, so that denominator is N/A. The ambiguous set contains three actual cross-event attributes, while unmatched includes twelve controlled negative cases. Its sample is small and the rate cannot be generalized to arbitrary traffic.

The paraphrased class contains 744 unseen template queries plus the five supplied full queries with and without selected context, totaling 754 cases and 7,540 timed samples. All five classes achieved 100% correctness and zero false positives on this workload after the change. The measured paraphrase p99 was below 0.5 ms on this bank. Different banks, candidate density and hardware may change these timings.

## Release status

The repository owner authorized merging the offline matching changes after validation. The UI, pickers, configuration, logging, fixed-bank handling, private preview default and organizer authorization flow are preserved. No dependency was added and the supplied CSV was not edited or published. Live Telegram verification, vault recovery, MTProto reconnect and Bot API rate-limit recovery remain outstanding production-readiness work. This matching validation does not certify those paths.
