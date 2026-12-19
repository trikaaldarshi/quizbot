> Created by [@shuklaji](https://t.me/shuklaji).

# Changelog

## QuizPulse command-first controls

- Reduced the dashboard to six actions and moved active-group and host setup to owner-only commands.
- Added persisted OFF, Reply and Test modes bound to the selected group. Legacy setups start OFF.
- Sent answer-only group messages for CSV and Context Knowledge. Kept sources, bank names and matching latency in private diagnostics.
- Reused bulk import, stable bank IDs and reviewed deletion for both formats.

## Offline engine upgrade — 2026-12-05

- Added deterministic token, task, rank interval and BM25 candidate indexes in RAM.
- Preserved comparison signs and normalized Unicode dashes, ordinals and k/m numeric shorthand.
- Added externally uploaded Fixed Terms banks, with existing bank deletion and hot reload.
- Added native Telegram group/user pickers, selected-group persistence, username resolution and accessible-dialog fallback.
- Made administrative output copyable, with optional detailed and raw JSON diagnostics.
- Separated bot OWNER_ID from the connected Telethon user account.
- Restored Saved Messages `/addcsv` using the existing CSV importer.
- Prevented delayed older Start callbacks from overriding a newer Emergency Stop.
- Added regression tests and reproducible synthetic benchmarks.

Production campaign regression answers remain pending the authoritative South Asia Convert Go CSV. See docs/OFFLINE_UPGRADE.md for limits and measurements.


## Candidate retrieval follow-up — 2026-12-05

- Replaced mandatory lexical-token intersections with constrained weighted candidate retrieval and precomputed BM25 weights.
- Added context-sensitive volume requirement phrases, independent task/track roles, bounded RapidFuzz reranking and answer-score separation.
- Separated campaign wording from requested attributes and deduplicated equivalent token representations.
- Validated the unchanged external 372-question bank, all aliases/rank boundaries and unseen paraphrases across 46 scopes.
- Complete external-bank run passed 100 tests. Added separate query-class benchmarks. PR #5 remains draft for live verification.

## Context Knowledge and administration

- Added reviewed JSON and labelled-text knowledge imports, confirmation, source-cited answers and validated RAM lookup.
- Repaired panel picker request tracking, stale confirmations, cancelled selection cleanup and host management.
- Added persistent multi-group replies, explicit organizer authorization and persistent Emergency Stop.
- Added copyable text output, standard inline fallback, and group and host command aliases.

## QuizPulse consolidation

- Added a compact plain-text dashboard with independent monitoring and reply controls.
- Added file queues, per-file validation, atomic bulk import, and bank-level CSV and Context deletion.
- Added bank ownership and import timestamp metadata with migration of older Context facts.
- Added automatic English question prefix handling and verified relationship-based lookup.
