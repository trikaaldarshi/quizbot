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

In Saved Messages, send `/context Spot Trading Arena 2026-07` to set an active context. The command treats the last token as the version and the preceding text as the category. Send `/context` to view it or `/context clear` to remove it. The selection persists across restarts and appears in `/status`.

Unqualified questions try the active event first, then records lacking one or both event fields. A conflict within the active event remains ambiguous. Without an active context, all banks participate. For an explicit event, prefix the question with `CATEGORY EVENT_VERSION:`, for example `Spot Trading Arena 2026-07: Leaderboard pool?`. This overrides the active context and restricts retrieval to the referenced event. Use the CSV category and version names in explicit references.

[Import template](../examples/template.csv) · [Canonical 14-question compatibility bank from PR #1](../examples/bybit-spot-trading-arena-quiz.csv)
