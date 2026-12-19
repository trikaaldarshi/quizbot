# Offline Context Knowledge

Created by @shuklaji.

Context Knowledge stores reviewed facts alongside the existing CSV question banks. Matching uses the same active event selection through `/context CATEGORY EVENT_VERSION`. An event version is a single token such as `2030-04`. The topic label serves as the category when selecting knowledge.

Send `/addcontext` or tap **Upload JSON**. Send one or more UTF-8 JSON documents, review the files and confirm the import. Each file can contain up to 200 facts from multiple topics. Imports, edits and removals publish a fresh RAM index and cache after the SQLite transaction commits.

| Field | Meaning |
| --- | --- |
| `id` | Required unique identifier. Letters, numbers, underscores, periods and hyphens. |
| `topic` | Required event label such as `DEMOUSDT Delisting`. |
| `entity` | Required instrument or subject such as `DEMOUSDT`. |
| `event_type` | Required type or product such as `derivatives delisting`. |
| `attribute` | Required fact name such as `delisting date` or `settlement rules`. |
| `value` | Required exact answer text. |
| `units` | Optional units such as `UTC` or `USDT`. |
| `conditions` | Optional qualification or exception. Included in the answer when present. |
| `source` | Required publisher URL or verifiable reference. |
| `event_version` | Required edition identifier. |
| `synonyms` | Optional array of attribute phrases such as `["last trading day"]`. |
| `verified` | Boolean reviewed status. Defaults to false. Only verified facts can answer. |

JSON accepts a fact object, an array, or an object with a `facts` array. Text uses one `field: value` per line, a blank line between facts and `|` between synonyms. Raw article prose requires the operator to identify, label and verify facts. Quizbot prompts for structured review when the parser cannot identify fields. See the [fictional sample](../examples/knowledge-delisting.json).

The engine keeps existing CSV exact and alias lookups first. It attempts existing structured CSV retrieval, then uses indexed topic/entity and attribute phrases before the legacy fuzzy path. Private diagnostics retain stored citations. Group replies render only verified values, units and relevant conditions. Reverse lookups render the requested entities. Multiple recognized attributes require a verified, consistent value for each. Unknown values, conflicting sources, differing editions or unclear requests can yield `NO_ANSWER`. Typo correction is limited to a unique one-edit same-length symbol within the active event. The selected event also resolves short questions such as “What happens to pending orders?” Candidate facts are looked up in RAM. Changes in active context use a different cache key. Bank and knowledge updates publish new snapshots.

The supported phrase rules cover common delisting, settlement, order, registration and reward questions. Add synonyms with reviewed facts for additional attributes. Verification records the operator's review. Telegram and source publishers are never queried to validate an answer during matching.

QuizPulse groups uploaded JSON facts by file in SQLite. The 200-fact limit applies per file. Related facts use the existing topic, entity, event type and version fields. Use explicit attributes and ISO dates for reverse and multiple-clue lookups. Select a defined, complete announcement edition with `/context batch EDITION` for broad plural requests. See [QuizPulse workflows](QUIZPULSE.md) and the [external generation prompt](CSV_GENERATION_PROMPT.md).
