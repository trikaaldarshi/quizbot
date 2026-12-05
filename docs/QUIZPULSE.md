# QuizPulse consolidation

Created by @shuklaji.

The private control panel uses standard Telegram text and inline buttons. The dashboard shows actual connection, monitoring and reply state, counts for CSV and Context, and the selected event.

| Left | Right |
| --- | --- |
| Hosts | Groups |
| Upload CSV | Upload Context |
| Delete CSV | Delete Context |
| Test Question | Status |
| Start Preview / Stop | Replies ON / OFF |
| Settings | |

Settings contains session and event controls. Status contains counters, recent errors, and detailed logs. Existing Fixed Terms CSV banks continue to participate in matching. Upload a normal CSV for new static Q&A. Use the documented category and edition fields when a bank should be scoped.

## Upload and deletion

Open Upload CSV or Upload Context, then send up to ten files. Telegram albums deliver individual document updates, which enter the same queue as individually sent files. **Done / Review** validates the pending set. Remove unwanted files and confirm **Import All Valid**. An upload uses one SQLite transaction and publishes one fresh matching snapshot. Uploads are independent per operator and format. Queues are session data in memory. Context limits remain 512,000 bytes and 200 facts **per file**. A bulk session can import 2,000 valid facts. CSV files are capped at 20 MiB each.

CSV review identifies duplicate normalized questions and competing answers on questions or aliases. Conflicting CSV records are retained so the existing resolver can abstain on unresolved collisions. Identical file contents and duplicate Context fact IDs are rejected for the corresponding file. A final transaction rechecks files and IDs. Context documents keep their individual original filenames and stable bank IDs.

Delete CSV and Delete Context show numbered selections and separate confirmation for specific banks or all listed banks. The confirmation binds stable IDs from that review. Banks added by another operator after confirmation was displayed are outside its selection. Old CSV entries show an unavailable import date. Existing unbanked Context facts move into a single **Legacy knowledge** bank.

## Controls and commands

The private Telegram message handler classifies slash commands before phone, OTP, password, picker and upload input. Unknown commands and invalid arguments return usage feedback. Owner-only sudo commands are routed even during a login attempt. A recognized command that opens another screen may cancel the active login.

Stop and Replies Off update runtime state and invalidate pending sends before waiting on the panel lock or a SQLite write. The matching inline buttons use the same command transitions. SQLite saves the new preferences in a worker thread. A queued Replies On request processed after a newer monitoring change is rejected. An answer already accepted by Telegram may still be delivered.

The registered-handler regression suite feeds Telegram message and callback updates through the same aiogram dispatcher as polling. Telegram network responses are mocked. Live Telegram rendering and VPS restore behavior still require a deployment smoke test.

Use `/start` or `/menu` for the dashboard. `/reply on` enables the reply preference, `/reply off` disables group answers, and `/reply status` shows eligibility. Start Preview starts private monitoring. To send group answers, start monitoring, establish organizer authorization for each group, then enable replies. Reply toggles leave a stopped monitor stopped. Emergency Stop persists independently. On restart the prior explicitly authorized reply preference can restore after session and group validation, subject to Emergency Stop.

| Command | Action |
| --- | --- |
| `/start`, `/menu` | Open or refresh the dashboard. |
| `/settings`, `/status`, `/help` | Open the corresponding page. |
| `/stop`, `/reply on`, `/reply off`, `/reply status` | Control and inspect monitoring or replies. |
| `/addcsv`, `/addcontext` | Open bulk upload in the private bot chat. |
| `/delcsv [BANK_ID...]`, `/delcontext [BANK_ID...]` | Open the bank list or preview specific deletions. |
| `/test QUESTION` | Diagnose locally without sending a quiz answer. |
| `/context`, `/context clear`, `/context TOPIC EDITION` | Inspect, clear or set current event selection. |
| `/context batch EDITION` | Select a reviewed, complete announcement set for plural lookup. |
| `/cancel` | Cancel the active operation and discard related unconfirmed actions. |

Host/group setup, explicit group authorization, Saved Messages CSV importing and existing fact management still have their established commands. Telegram user pickers prefer resolved IDs. When a picker user ID is missing from the connected account's entity cache, the resolver can use the shared username after checking its ID or search the first 200 group participants. Manual username and group dialog selection remain available. Telegram membership or rendering restrictions still depend on the connected account and client.

## Knowledge relationships

The JSON schema remains unchanged. Reverse lookup connects verified facts that share topic, entity, event type and edition. It uses indexed dates, numeric values with units and event type, followed by compatibility checks. Within a record, distinct event roles such as trading end or deposit deadline need matching fact attributes. Supply a reviewed, bounded batch with one event version across topics to enable plural lookups. A known unverified entity can make a list incomplete. Relative expressions without sufficient scope or explicit dates can abstain. Updated campaign versions must be separate, and the appropriate edition should be selected. The engine neither assumes the newest uploaded fact is currently effective nor infers effective dates from upload time.

Test Question shows the input, normalization, answer or abstention reason, matching stage, latency, and provenance when present. Knowledge answers include their attribute and edition or matched entities, conditions when applicable, and source citations. Exact and alias CSV answers retain precedence.

See [Lightsail upgrade, backup and rollback](LIGHTSAIL_UPGRADE.md) and the [combined external generation prompt](CSV_GENERATION_PROMPT.md).
