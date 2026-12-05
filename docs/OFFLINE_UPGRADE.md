> Created by [@shuklaji](https://t.me/shuklaji).

# Offline engine upgrade validation

The authoritative CSV has now been supplied and tested. See [the current paraphrase follow-up](PARAPHRASE_MATCHING.md) for the fixed Task 2 failure, 100-test run and separate query-class benchmarks. The initial report below records the earlier 1a324b6 validation stage.

This upgrade builds on main commit `528c8a5`. PRs 1–4 were reviewed as merged history. The change preserves the external CSV importer and eight headers, SQLite persistence, atomic RAM replacement, existing menu colors/custom emoji and organizer-authorized group replies. OWNER_ID controls the bot independently of the Telethon account identity.

## Production failures and evidence

The South Asia Convert Go CSV was absent from the checkout and attachments. Its answers, aliases, exclusions and event metadata cannot be reconstructed from the logs. The reported four successes and six failures include repeated questions and are insufficient to measure unique-question accuracy. The exact root cause of the Task 2 production failure remains unverified until that bank is supplied.

The previous engine did have concrete limitations relevant to these questions. It indexed fuzzy candidates by an ordered signature containing every number and selected protected terms. A question asking about rank 7 therefore could not retrieve a row indexed under ranks 4–10. The old tokenizer also treated Unicode dashes differently from ASCII numerical ranges. It did not implement interval containment, ordinal-role extraction or Hinglish substitutions. Task 2 wording could also fail the strict canonical-question RapidFuzz threshold even if a semantically equivalent alias existed, since fuzzy representations used canonical questions. Category/version selection, exclusions, actual bank contents and alias coverage must also be checked in the imported production bank.

Regression tests use explicitly synthetic answers for the three supplied failed question wordings. No real campaign reward was inferred. The canonical PR #1 Bybit compatibility bank remains covered by the existing tests. The actual imported South Asia bank still needs authoritative regression assertions for rank 1–3, rank 7, Task 2 volume, the successful rank 11–20 wording and successful date/slot/first-swap questions.

## Retrieval behavior

Matching is local Python/RapidFuzz over RAM indexes. No AI, embeddings, web fetches or LLM inference are present. Imports and management may use Telegram; retrieval does not. SQLite deduplication, reservation and cleanup run in worker threads outside the matching call.

The engine retains exact and alias maps and adds external-definition acronym keys, English/Hinglish token substitutions, BM25 statistics, candidate postings, scope maps, task maps, numeric indexes and rank intervals. Task numbers, rank membership and remaining numerical constraints must agree. Comparison operators survive normalization. Known live-price wording is rejected. Every result is an existing stored answer.

Approximate retrieval remains conservative. Candidate pools exceeding 256 fail closed. Conflicting plausible answers remain ambiguous regardless of score. This version uses BM25 to order deterministic token candidates and RapidFuzz for the existing fuzzy path. It does not implement a learned semantic model, universal language understanding or a generic entity taxonomy. Detailed `/test` output reports extracted tokens and numerical roles rather than claiming semantic understanding.

Fixed Terms bank metadata is persisted in its `[Fixed Terms] ` bank name. Such banks are searched independently before campaign context, so use them for static definitions rather than campaign rewards. Externally supplied entry fields remain intact. Normally uploaded General Knowledge category banks also participate in legacy context fallback.

## Configuration and UI

The rich menu retains custom emojis, existing styles, Back/Cancel and confirmation. Added Settings, Fixed Terms, native group/user selection and raw logs follow the same style. Telegram native selection uses a temporary reply keyboard, removed after selection or cancellation. Group choices are resolved through the userbot, with membership/access validation. `/dialogs` and `/nextgroups` offer an accessible-dialog list with selection buttons. This fallback enumerates dialogs at management time, outside retrieval.

The selected group, its title/username/access-at-selection and host mappings persist in SQLite. Username or ID host entry automatically uses that group. Native host selection supports up to ten users. Membership failures distinguish known nonmembers from unavailable checks. Basic legacy group/host commands and bank deletion are preserved. Bot-side `/start` still sends a fresh detailed control message.

Administrative output is copyable. Detailed logs require `QUIZBOT_DIAGNOSTICS=1`. They are visible to authorized sudo users as well as VPS logs. Default logging avoids question/answer text. `/test` is always diagnostic and returns stored answers or NO_ANSWER.

## Benchmark interpretation

`benchmarks/benchmark_offline.py` runs 400 synthetic queries per size with two aliases per row. Exact, alias, typo and unknown-number cases each contribute 100 queries. Run each size in a fresh process. Compare baseline `528c8a5` and this implementation using the same harness. Raw results are in `benchmark_results.json`.

Accuracy is correct answers plus correct abstentions divided by all queries. False-positive rate is incorrect nonempty answers divided by all queries. Unmatched-positive rate is unanswered supported queries divided by 300 positive queries. RSS is peak process memory, including fixture rows, a directly built index, a bank manager and reload allocations. It is not isolated steady-state index memory. Import/reload time includes SQLite insertion and complete index rebuild. Baseline timings use the new harness copied into the baseline checkout.

Synthetic IDs narrow the candidate pool. These numbers cannot establish production campaign recall, broad natural-language accuracy, Telegram latency or a universal 0.1–0.5 ms guarantee. The larger indexes trade memory and build time for additional retrieval behavior. Results for both versions appear below.

## Remaining validation

- Import the actual South Asia CSV and verify all observed question/answer pairs, aliases, exclusions and event selection.
- Exercise native selection, group membership checks, Saved Messages imports and different-account session login against Telegram. Current tests mock Telegram operations.
- Previously identified vault corruption/startup recovery, interrupted initial Telethon connection and Bot API preview rate-limit recovery still require dedicated fixes.
- Dynamic-data detection is a finite wording guard. Curate fixed banks to exclude undated market data.
- Full entity/attribute inference, arbitrary Hinglish and declarative-statement detection remain limited. Use reviewed external aliases and Test Question.

## VPS update after review and merge

Use the existing authenticated private-repo deployment identity. Back up `/var/lib/quizbot` securely with its existing permissions, including SQLite and the session encryption key. Keep the backup private.

```sh
sudo systemctl stop quiz_engine
sudo git -C /opt/quizbot switch main
sudo git -C /opt/quizbot pull --ff-only origin main
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements-panel.txt
sudo systemctl start quiz_engine
sudo systemctl status quiz_engine --no-pager
sudo journalctl -u quiz_engine -n 100 --no-pager
```

This PR changes no service-unit configuration and adds no dependencies. Restart leaves monitoring stopped. Open `/start`, inspect Health Check, select the group/hosts, import the authoritative bank and test privately before organizer-authorized group replies. These commands apply after the pull request is merged into main.

The default Q-prefix detector accepts optional spaces and parentheses around positive numbers, followed by colon, semicolon, comma, apostrophe, hyphen, en dash, em dash or whitespace. Examples include `Q1:`, `Q (2) ;`, `Q3,`, `Q4—` and `Q5 reward?`. It also accepts `Q:`, `Q,` and `Q question text`. Custom literal templates continue to control other prefix names. Zero and leading-zero numbering are rejected.


## Measured results

Complete suite on Python 3.12.14 passed 78 tests in 0.94 seconds. Telegram calls were mocked. A matching test prohibits SQLite connections and socket connection helpers after index construction.

| Rows | Version | p50 ms | p95 ms | p99 ms | Peak RSS MiB | Build s | Import/reload s |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1000 | before | 0.0051 | 0.0070 | 0.0171 | 22.0 | 0.012 | 0.051 |
| 5000 | before | 0.0052 | 0.0077 | 0.0403 | 42.8 | 0.092 | 0.254 |
| 10000 | before | 0.0053 | 0.0078 | 0.0199 | 69.2 | 0.168 | 0.526 |
| 50000 | before | 0.0061 | 0.0097 | 0.0242 | 279.3 | 1.308 | 3.172 |
| 1000 | after | 0.0225 | 0.0350 | 0.0785 | 26.0 | 0.085 | 0.137 |
| 5000 | after | 0.0226 | 0.0396 | 0.0662 | 65.0 | 0.382 | 0.686 |
| 10000 | after | 0.0234 | 0.0385 | 0.0527 | 108.2 | 0.885 | 1.487 |
| 50000 | after | 0.0241 | 0.0485 | 0.0831 | 481.7 | 4.802 | 7.572 |

Both versions achieved 100% accuracy, 0% false positives and 0% unmatched positives on this synthetic workload. The new version is slower and uses more RAM on these existing easy cases. Its new rank/Hinglish behavior is exercised in separate regression tests. The measured synthetic p99 is below 0.5 ms at all requested sizes. Production target validation remains pending the real campaign bank and a representative query corpus.
