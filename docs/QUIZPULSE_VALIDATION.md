# QuizPulse validation

Baseline a81179a and the consolidation branch ran in the same workspace on Python 3.12. Timings are local match-call measurements in milliseconds. Telegram RPCs, delivery and SQLite deduplication are outside the timed loop.

The complete run with the supplied 372-question CSV passed **120 tests**, with zero failures and skips. The suite includes temporary SQLite integration tests and mocked Telegram events. It preserves 4,464 direct CSV and alias checks and all 23 rank boundaries. It also exercises 10-file sessions including 2,000 Context facts, migration, confirmation/cancellation, duplicate files and IDs, cross-file conflicts and independent deletion. Native Telegram albums, pickers, and rendering remain live validation items.

| Workload | Before p50 / p95 / p99 | After p50 / p95 / p99 |
| --- | --- | --- |
| 50,000-row synthetic | 0.0306 / 0.0457 / 0.0618 | 0.0314 / 0.0517 / 0.0898 |
| External CSV direct | 0.0128 / 0.0185 / 0.0273 | 0.0131 / 0.0190 / 0.0279 |
| External CSV intent | 0.0501 / 0.0654 / 0.0707 | 0.0508 / 0.0666 / 0.0735 |
| External CSV paraphrased | 0.0696 / 0.1033 / 0.1432 | 0.0701 / 0.0979 / 0.1400 |
| External CSV ambiguous | 0.1545 / 0.1995 / 0.2045 | 0.1548 / 0.1727 / 0.1738 |
| External CSV unmatched | 0.0898 / 0.1339 / 0.1445 | 0.0895 / 0.1297 / 0.1358 |
| Fictional Context cold | 0.0502 / 0.0673 / 0.1127 | 0.0542 / 0.0690 / 0.1109 |
| Fictional Context warm | 0.0284 / 0.0381 / 0.0561 | 0.0290 / 0.0349 / 0.0478 |

Both CSV benchmarks produced the expected answers and abstentions, with 100% measured accuracy and zero false positives. The synthetic 50,000-row process peaked at 531.9 MiB RAM compared with 530.3 MiB before. Build time was 6.36 s and import/reload was 9.10 s. These results describe the tested query set and hardware.

## Administrator question coverage

With the supplied CSV and the explicitly scoped two-entity Alpha test batch derived from its sourced rows, the 42 actual wordings returned two validated answers and 40 abstentions. This is coverage of the available evidence, not an accuracy estimate for unavailable source material. Number 32 returned Kor Protocol and PONS. Number 33 returned the CSV's DISUSDT tick size of 0.01. Number 42 abstained without an instrument or event. A separate scoped check returned FETUSDT's 75x from the supplied CSV. No unverified administrator answer was emitted. The remaining wordings need their authoritative banks before positive accuracy can be measured. Fictional fixtures separately verify reverse listing, competition clues, distinct deposit deadlines, version isolation and incomplete lists.

```sh
QUIZBOT_COMPAT_CSV=/path/to/compatibility.csv python -m pytest -q
python -m benchmarks.benchmark_offline --size 50000
python -m benchmarks.benchmark_paraphrases --csv /path/to/compatibility.csv
python -m benchmarks.benchmark_knowledge
```
