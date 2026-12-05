> Created by [@shuklaji](https://t.me/shuklaji).

# Quizbot CSV specification

```csv
question,answer,category,aliases,keywords,exclude,source,event_version
```

Use UTF-8 with an optional BOM, commas between fields, and standard CSV quoting. Quote fields containing commas, double quotes, or newlines. Within a quoted field, escape a literal double quote as two double quotes. Column order may vary. Header names must be exact, unique, and supported. Only `question` and `answer` are required. Include all eight headers for new banks and leave unused optional fields blank. All data rows must have the same number of fields as the header. Use `|` between items inside list fields.

| Field | Meaning and matching behavior |
| --- | --- |
| `question` | Required canonical wording. Quizbot stores it intact and normalizes a separate lookup key. |
| `answer` | Required response text. Quizbot stores it intact, checks that it is nonblank, and limits it to Telegram's 4,096-character text limit. It compares stored answer strings when detecting conflicts. |
| `category` | Event or campaign name. Pairs with `event_version` to identify a scope. |
| `aliases` | Reviewed equivalent questions. Pipe-separated aliases have the same direct lookup behavior as canonical wording and participate in collision detection. |
| `keywords` | Pipe-separated contextual phrases. Multiple matching phrases can support an approximate match when the query also has sufficient vocabulary overlap and similarity. |
| `exclude` | Pipe-separated indicators of competing intent. A hit raises the similarity required for approximate matching without hiding a conflicting candidate. Exact questions and aliases still work. |
| `source` | Source reference, preferably an official URL. Stored for provenance. Quizbot does not fetch it or use it for ranking. |
| `event_version` | Event edition identifier, such as `2026-07`. Use a stable single token for the context command. Pairs with `category`. |

Optional scalar values and list items are trimmed. Normalization for lookup retains distinguishing terms, including numbers and currencies. Exact and alias lookups run before approximate matching. Ambiguous matches receive no answer. Equivalent duplicate rows within an upload are coalesced. Conflicting question or alias text is reported on import and retained for resolution. Valid banks persist in SQLite and update the RAM index without restart.

## Event context

In the bot, open **Event Context → Set Context** and send `Spot Trading Arena 2026-07`. The last token is the version and the preceding text is the category. Use **Event Context** to view it or **Clear Context** to remove it. The selection persists across restarts and appears in **Status & Logs**.

Unqualified questions try the active event first, then records lacking one or both event fields. A conflict within the active event remains ambiguous. Without an active context, all banks participate. For an explicit event, prefix the question with `CATEGORY EVENT_VERSION:`, for example `Spot Trading Arena 2026-07: Leaderboard pool?`. This overrides the active context and restricts retrieval to the referenced event. Use the CSV category and version names in explicit references.

[Import template](../examples/template.csv) · [Canonical 14-question compatibility bank from PR #1](../examples/bybit-spot-trading-arena-quiz.csv)


## Permanent banks and offline retrieval

The headers and stored question/answer text remain unchanged. Upload through the bot or use `/addcsv` in the connected userbot account’s Saved Messages, as a document caption or reply to a document. Both paths use the same parser and atomic bank manager.

Use **Fixed Terms** to upload general knowledge that should remain searchable during campaign context selection. This records bank-level metadata using the `[Fixed Terms] ` name prefix. No category, answer or source field is rewritten. Such banks are searched independently of the active campaign. Use **Question Banks → Delete Bank** to remove them. General banks uploaded normally may also use `category=General Knowledge` with an empty event_version for context fallback.

Use reviewed aliases for abbreviations and short questions. The abbreviation index derives keys only from externally supplied definition questions with uppercase acronyms. It never generates expansions. The semantic candidate index precomputes synonym tokens, task IDs, rank intervals, numerical constraints, scope membership and BM25 statistics. Multiple candidate answers remain ambiguous. Exclusion indicators constrain approximate matching while exact and alias lookup preserve their documented behavior.

Known dynamic-price queries containing current/live/today/now are rejected. CSV authors must omit undated dynamic market facts. This finite wording guard cannot detect every stale fact. Historical dated information should identify its date and source.


## Paraphrase retrieval

Questions and aliases retain direct lookup precedence. Approximate retrieval separates campaign/scope, task/track, ranks, requested attributes and other factual constraints from supporting wording. Volume qualification phrases can express a minimum-volume requirement. Eligibility questions retain their separate meaning. Additional conversational terms vote for candidates through weighted postings instead of imposing an all-token intersection. Unknown or conflicting hard fields still abstain. See [matching validation](PARAPHRASE_MATCHING.md) for scoring and limits. The CSV contract and supplied entry text remain unchanged.

QuizPulse accepts up to ten documents per CSV upload session. Each valid file remains a separate bank after confirmation. Duplicate bytes, duplicate questions and unresolved answer clashes are reported during review. Deleting CSV banks does not affect Context JSON knowledge. Automatic question-prefix detection accepts `Q1:`, `Q1.`, `Q1)`, lowercase and bold formatting without changing the CSV fields.
