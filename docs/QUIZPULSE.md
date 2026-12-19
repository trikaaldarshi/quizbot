# QuizPulse command-first operation

Created by @shuklaji.

The owner opens the dashboard with `/start`. It shows the live connection, mode, group, host count, CSV questions and JSON facts. The six primary buttons are:

| Left | Right |
| --- | --- |
| Reply ON/OFF | Test ON/OFF |
| Upload CSV | Upload JSON |
| Manage Banks | Status & Logs |

Use `/addgroup GROUP_ID` and `/addhosts USERNAME_OR_ID ...` once per group. Reply mode starts with `/reply on` after organizer approval. Test mode uses the same matcher and sends both answers and unresolved questions to the owner with provenance and latency. Switch between the modes directly. `/reply off` stops all monitoring. Settings are available through `/settings`.

## State and migration

The persisted mode is bound to the active group. Upgrading starts in OFF and uses the saved legacy selection, or the only configured group when there was no selection. When multiple groups exist without a valid selection, set one with `/addgroup`. Earlier groups and their host mappings remain in SQLite. Activating a different group loads its own hosts. Only the owner controls the panel, including when legacy sudo records exist.

Slash commands route ahead of login, upload and selection input. Turning Reply off invalidates queued sends before waiting for persistence or panel rendering. Scheduled Telegram sends recheck the mode, host, generation and bank index immediately before sending.

## Bank management and matching

CSV and Context upload sessions retain their separate validation, review and deletion workflows. Imported files keep stable bank IDs. Both schemas are unchanged. The matcher continues to use offline indexes and abstains when evidence is insufficient or conflicting. See the [CSV format](CSV_SPECIFICATION.md) and [Context Knowledge format](KNOWLEDGE.md).

The group reply renderer uses stored values, units and necessary conditions. Structured JSON provenance is stored separately from the delivered text. CSV uses the stored answer and removes explicit trailing diagnostic lines, such as a separately labelled `Source:` line. Keep provenance in the CSV `source` field when authoring new banks. Free-form prose in an answer remains part of the answer. Source references, bank names and latency are available in private diagnostics.

[Command reference](ADMINISTRATION.md) · [Lightsail migration and rollback](LIGHTSAIL_UPGRADE.md)

## Command-first benchmark

Baseline `00223ed` and the command-first branch ran on Python 3.12 in the same workspace. Matching latency excludes Telegram RPCs, rendering, delivery and SQLite deduplication.

| Workload | Before p50 / p95 / p99 (ms) | After p50 / p95 / p99 (ms) |
| --- | --- | --- |
| Synthetic CSV, 50,000 rows and 400 queries | 0.0416 / 0.0615 / 0.0918 | 0.0418 / 0.0628 / 0.1231 |
| Fictional Context, cold cache | 0.0744 / 0.1427 / 0.3206 | 0.0734 / 0.1083 / 0.1932 |
| Fictional Context, warm cache | 0.0393 / 0.0582 / 0.1093 | 0.0391 / 0.0520 / 0.0711 |

Both CSV runs achieved 100% fixture accuracy with zero false positives and zero missed positives. Peak process RSS was 530.9 → 531.1 MiB. Both Context runs reported zero incorrect results. The external compatibility and paraphrase suite requires the private CSV and was unavailable in this checkout.
