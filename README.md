> Created by [@shuklaji](https://t.me/shuklaji).

<p align="center">
  <img src="docs/assets/quizbot-banner.svg" alt="Quizbot Telegram Quiz Engine. CSV import, local matching, and private preview." width="100%">
</p>

# Quizbot

**A self-hosted Telegram quiz engine that answers from your own CSV banks.** It listens for quiz messages starting with `Q:` or numbered prefixes such as `Q1:` from approved hosts, resolves them against local data, and previews answers in the owner's private bot panel.

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Telegram via Telethon](https://img.shields.io/badge/Telegram-Telethon-229ED9?style=for-the-badge&logo=telegram&logoColor=white)
![SQLite WAL](https://img.shields.io/badge/SQLite-WAL-087E8B?style=for-the-badge&logo=sqlite&logoColor=white)
![Python test suite](https://img.shields.io/badge/pytest-120%20passed-21875A?style=for-the-badge&logo=pytest&logoColor=white)

[🗺️ Roadmap](#roadmap) · [🛠️ Install](#install-on-ubuntu) · [🔐 Login](#login-methods) · [🤖 Bot commands](#bot-commands) · [🎛️ Controls](#bot-controls) · [💻 SSH commands](#ssh-service-commands) · [📥 CSV](#import-csv-banks)

## Roadmap

| Step | What to do | How to verify it |
| --- | --- | --- |
| 🛠️ Deploy | Install Quizbot on Ubuntu, configure the environment, and set OWNER_ID for the first bot login. | The `quizbot` service is active. |
| 📋 Prepare | Import a reviewed CSV bank. Set an event context if you use multiple editions. | **Question Banks** lists your bank and **Test Question** returns the expected answer. |
| 👥 Configure | Add the group ID and authorize the quiz host by numeric ID. Use the Aiogram panel to resolve a host's username. | **Quiz Hosts** lists the host under the correct group. |
| 👀 Preview | Tap **Start Preview** in the panel. Have the host send a fresh question, such as `Q3: What is the prize?`. | The latest match appears on the panel home screen. |
| ✅ Operate | Enable group replies only with organizer authorization. Use **Emergency Stop** to pause monitoring. | **Status & Logs** shows the selected mode and reply group. |

## Message flow

```mermaid
flowchart LR
    CSV["Reviewed CSV"] --> Import["Owner-only Aiogram panel"]
    Import --> Data["SQLite banks and RAM index"]
    Host["Approved host sends a quiz question"] --> Listener["Telethon checks group, host, and freshness"]
    Listener --> Match["Match using the active event context"]
    Data --> Match
    Match -->|Clear answer, preview mode| Preview["Private bot panel preview"]
    Match -->|Clear answer, authorized reply mode| Reply["Reply in the configured group"]
    Match -->|Missing or ambiguous| Skip["Skip and record the reason"]
```

## What Quizbot does

| | Capability | How it works |
| --- | --- | --- |
| 📥 | **CSV import** | Upload a bank with **Upload CSV**. SQLite stores it and the in-memory index updates immediately. |
| 🎯 | **Local retrieval** | Exact and alias lookup run before contextual and fuzzy matching. Unresolved conflicts are skipped. |
| 🗂️ | **Event context** | Set a persistent category and event version. An explicit event reference overrides the active context. |
| 🔒 | **Private preview** | **Start Preview** displays matches in the private bot panel. Enable group replies only with organizer authorization. |

## Install on Ubuntu

Use an Ubuntu 24.04 VPS, such as AWS Lightsail. Connect by SSH, including from Android using Termius. Permit SSH from your own IP in the Lightsail firewall. The service requires outbound Telegram and HTTPS access. The repository is private, so configure GitHub authentication on the VPS before cloning or pulling. Avoid placing an access token in the clone URL.

```sh
sudo apt update
sudo apt install -y git python3 python3-venv
sudo useradd --system --user-group --home-dir /var/lib/quizbot --shell /usr/sbin/nologin quizbot
sudo install -d -m 0700 -o quizbot -g quizbot /var/lib/quizbot
sudo git clone https://github.com/trikaaldarshi/quizbot.git /opt/quizbot
sudo python3 -m venv /opt/quizbot/.venv
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements-panel.txt
sudo install -m 0600 /opt/quizbot/.env.example /etc/quizbot.env
sudoedit /etc/quizbot.env
```

The private environment file uses these fields:

```ini
BOT_TOKEN=
API_ID=
API_HASH=
OWNER_ID=
STRING_SESSION=
```

`OWNER_ID` is your numeric Telegram user ID. `STRING_SESSION` is optional. Keep it empty for phone login. The service stores banks, owner information, and saved sessions in `/var/lib/quizbot`.

Get your Telegram API ID and hash from [my.telegram.org](https://my.telegram.org). Set `API_ID` and `API_HASH` in `/etc/quizbot.env` and use the default service state directory. Set `BOT_TOKEN` using a token from BotFather. For the first login, also set OWNER_ID to your numeric Telegram user ID. Keep this file and the session directory private. Start the service and open Login & Session in the bot.

```sh
sudo install -m 0644 /opt/quizbot/deployment/quizbot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now quizbot
sudo systemctl status quizbot
sudo journalctl -u quizbot -f
```

Use `sudo systemctl stop quizbot`, `sudo systemctl start quizbot`, or `sudo systemctl restart quizbot` from SSH. After a restart, previously authorized group replies can resume after session and group validation. Emergency Stop stays active until cleared. Use **Start Preview** for private monitoring.

## Login methods

| Method | Where | What to enter |
| --- | --- | --- |
| 📱 Phone login | Bot → Login & Session → Login by Phone | Phone number with country code, spaced OTP, and 2FA if requested |
| 🔑 Session string | `/etc/quizbot.env` → `STRING_SESSION` | A valid existing Telethon session string |
| 💻 SSH backup | VPS terminal → `main.py --login` | Follow the interactive Telegram login prompts |

### 📱 Phone login in the bot

For a fresh installation, set `OWNER_ID` to your numeric Telegram user ID alongside `BOT_TOKEN`, `API_ID`, and `API_HASH`. This identifies the owner before a Telethon session exists. Existing installations derive the owner from their saved session.

Open the private bot chat, send `/start`, then choose **Login & Session → Login by Phone**. Send your phone number with country code, the Telegram code as `1 2 3 4 5`, and your 2FA password if prompted. The bot attempts to delete each input before processing it. The attempt expires after five minutes and can be cancelled from the panel.

Successful login saves an encrypted session on the VPS and revalidates previously enabled group replies against the new session. The encryption key is stored with restrictive permissions in `session.key`; retain it with the encrypted session across restarts. Codes and passwords are held only while processing the attempt. Bot conversations are cloud chats, so deletion and encryption on the VPS do not provide end-to-end protection for submitted messages. Only the configured owner can use phone login; sudo operators have no login access.


### 🔑 Environment session

Optionally set `STRING_SESSION` to an existing Telethon session string in the private environment file and restart the service. A nonempty value takes priority over the saved session. Quizbot verifies that the session belongs to a Telegram user account and saves it encrypted on disk. `OWNER_ID` identifies the bot controller independently of the userbot account.

Leave `STRING_SESSION` blank to use the saved session or **Login by Phone**. After switching accounts through phone login, clear the old environment string before restarting so it does not take priority again. Use a Telethon-format session string.

### 💻 SSH login backup

Stop the service before authenticating through SSH. The command updates the saved encrypted session used by the bot.

```sh
sudo systemctl stop quizbot
sudo bash -c 'set -a; source /etc/quizbot.env; set +a; exec runuser -u quizbot -- env QUIZBOT_STATE=/var/lib/quizbot /opt/quizbot/.venv/bin/python /opt/quizbot/main.py --login'
sudo systemctl start quizbot
```


## Bot commands

Send these in the bot's private chat.

| Command | Access | Result |
| --- | --- | --- |
| `/start` | Owner and sudo | Send a fresh welcome panel |
| `/help` | Owner and sudo | Open the help screen |
| `/addsudo 123456789` | Owner | Grant panel access to the numeric user ID |
| `/rmsudo 123456789` | Owner | Revoke panel access |
| `/cancel` | Owner during phone login | Cancel the current login attempt |

Monitoring starts when you tap **Start Preview** or enable **Group Replies** for approved groups. Sending `/start` opens the menu.

## Import CSV banks

Only `question` and `answer` are required. The specification defines all eight supported fields. Prepare banks externally using the [CSV generation prompt](docs/CSV_GENERATION_PROMPT.md). Review the output against the source, then tap **Upload CSV** in the bot and send it as a document. See the [CSV specification](docs/CSV_SPECIFICATION.md), [template](examples/template.csv), and [canonical Bybit sample](examples/bybit-spot-trading-arena-quiz.csv).

Set an active event in **Event Context** by entering `Spot Trading Arena 2026-07`. The selection survives a restart. You can override it for one question by entering `Spot Trading Arena 2026-07: Leaderboard pool?` in **Test Question**.

## Bot controls

Send `/start` in the private bot chat to open the control panel. Each /start sends a fresh welcome panel. Its buttons update that panel in place and shows the latest private preview on its home screen. If you're entering a setting or uploading a file, return Home to see the latest match.

| Control | Action |
| --- | --- |
| **Start Preview** / **Emergency Stop** | Start private monitoring or stop it |
| **Groups** / **Quiz Hosts** | Configure groups and authorized hosts by username or user ID |
| **Upload CSV** / **Question Banks** | Import a document, add manual Q&A, or manage banks and entries |
| **Question Format** | View, change, or reset the prefixes recognized in group messages |
| **Event Context** / **Test Question** | Configure the event and verify answers privately |
| **Login & Session** / **Health Check** | Check the Telethon session and service health |
| **Status & Logs** / **Help** | Inspect monitoring mode, recent logs, and Telegram RPC latency |

Use **Question Format → Change Format** to set a literal prefix. Enter `Ques {n}: | Question:` to accept both `Ques 12:` and `Question:`. The `{n}` placeholder matches any positive question number. Changes apply to all monitored groups immediately and survive restarts. **Reset Default** restores `Q{n}: | Q:`.

Record organizer permission with **Groups → Authorize Group Replies**, then use the home **Group Replies** toggle. Saved Messages supports `/addcsv` as the caption of a CSV upload or as a reply to an existing document. Use the userbot account’s own Saved Messages.
The owner can grant operator access with `/addsudo USER_ID` and revoke it with `/rmsudo USER_ID` in the private bot chat. Sudo users open their own control panel with `/start`. Private quiz previews go to the owner.

## Setup inputs in the bot

| Button path | Input example |
| --- | --- |
| 👥 Groups → Add Group | `-1001234567890` |
| ⭐ Quiz Hosts → Add Host | `-1001234567890 @quizhost` or `-1001234567890 123456789` |
| ⭐ Quiz Hosts → Remove Host | `-1001234567890 123456789` |
| 📥 Upload CSV | Send a UTF-8 CSV document after tapping the button |
| 🔎 Question Banks → Add Q&A | Use the two-line example below |
| 🗑️ Question Banks → Delete Bank | Bank ID shown in Question Banks |
| 🗑️ Question Banks → Delete Answer | Entry ID shown by Test Question |
| ⚙️ Question Format → Change Format | `Q{n}: | Ques {n}: | Question:` |
| 🔄 Event Context → Set Context | `Spot Trading Arena 2026-07` |
| 👀 Test Question | `What was the leaderboard prize pool?` |
| ✅ Groups → Authorize Group Replies | `-1001234567890`, then Confirm |

Manual Q&A input:

```text
Q: Your verified question?
A: Your verified answer
```

Phone input example is `+919876543210`. OTP input example is `1 2 3 4 5`. Use your actual values when prompted.

## SSH service commands

| Action | Command |
| --- | --- |
| ▶️ Start | `sudo systemctl start quizbot` |
| 🛑 Stop | `sudo systemctl stop quizbot` |
| 🔄 Restart | `sudo systemctl restart quizbot` |
| 📊 Status | `sudo systemctl status quizbot --no-pager` |
| 📋 Live logs | `sudo journalctl -u quizbot -f` |
| 🔎 Last 100 log lines | `sudo journalctl -u quizbot -n 100 --no-pager` |
| ⚙️ Edit credentials | `sudoedit /etc/quizbot.env` |
| 🚀 Enable at boot | `sudo systemctl enable quizbot` |
| ⏸️ Disable at boot | `sudo systemctl disable quizbot` |
| 🧾 Show deployed commit | `git -C /opt/quizbot log -1 --oneline` |

Restart the service after editing credentials. A restart restores an enabled group reply preference after access checks. Emergency Stop blocks automatic resumption.

## Benchmarks

Measured on Python 3.12 with 1,000 samples per operation and a synthetic bank of 100,000 entries. Figures are in microseconds.

| Local operation | Median | P95 | P99 | Max |
| --- | ---: | ---: | ---: | ---: |
| Normalize question | 2.92 | 2.98 | 3.88 | 21.35 |
| Exact dictionary lookup | 0.08 | 0.10 | 0.11 | 0.20 |
| Full exact match | 4.88 | 5.00 | 8.39 | 62.37 |
| Full alias match | 3.73 | 3.83 | 6.00 | 36.98 |
| Full fuzzy match | 7.07 | 7.21 | 13.64 | 25.12 |

The full-match rows measure local normalization and matching. Telegram delivery latency depends on the live connection. Use **Telegram Ping** to measure a Telegram RPC round trip on your VPS.

## Run the tests

See the upgrade report for the latest verified test results. Reproduce the tests and benchmark from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-panel.txt pytest
.venv/bin/python -m pytest -q
.venv/bin/python -m benchmarks.benchmark_matcher
```

The benchmark measures local matching on synthetic banks of 100 to 100,000 entries. Its numbered product identifiers narrow the fuzzy candidate pool. Fuzzy times vary with how many records share the same context.

## Update an existing VPS installation

To update from `main`, run the following on the VPS. Set `BOT_TOKEN` in the service environment if it is missing. Use a Telegram client that supports Rich Messages.

```sh
sudo systemctl stop quizbot
sudo git -C /opt/quizbot switch main
sudo git -C /opt/quizbot pull --ff-only origin main
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements-panel.txt
sudoedit /etc/quizbot.env
sudo install -m 0644 /opt/quizbot/deployment/quizbot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start quizbot
sudo systemctl status quizbot
```

On the first startup with event context support, SQLite adds the context table. The service reuses its existing Telegram session and banks under `/var/lib/quizbot`. Check **Status & Logs** and tap **Start Preview** to resume private previews.
## Troubleshooting

- If authentication fails, open Login & Session and restart Login by Phone. Use only one process with the session at a time.
- If previews are missing, check **Status & Logs**, **Quiz Hosts**, and **Test Question**. The host must post as their own user ID and start the message with a prefix shown under **Question Format**. Questions older than `QUIZBOT_MAX_AGE` seconds are skipped.
- If a question is ambiguous, use **Test Question** to see the conflicting entry IDs and correct the bank. If nothing matches, add the verified wording as a question or alias.
- Use `journalctl -u quizbot` for service and Telegram errors. Activity logs may include private question and answer text.

## Credits and responsibility

> Created by [@shuklaji](https://t.me/shuklaji).

@shuklaji is not responsible for misuse, Telegram account restrictions, quiz disqualification, or losses arising from use. Operators are responsible for following Telegram’s terms and the organizer’s rules.


## Offline engine upgrade

`OWNER_ID` is the person controlling the private bot. The phone login or `STRING_SESSION` may belong to a different Telegram user account. Only the owner can replace that account. Preview delivery continues to use OWNER_ID.

**Fixed Terms** accepts externally authored CSV banks for FUD, FOMO, DCA and other static knowledge. Use question/answer and reviewed aliases. It preserves supplied fields and keeps these banks searchable under any active campaign context. **Question Banks → Delete Bank** removes the selected bank from SQLite and the live RAM index.

Open **Settings → Groups** and enter an ID or username, or choose **Select Group** for Telegram’s native picker. Confirm once, then open **Quiz Hosts**. Host entry uses the selected group automatically. Existing `GROUP_ID USER_ID` inputs remain supported. **Select Hosts** requests up to ten users through Telegram. Numeric IDs remain stable when usernames change. Membership is checked when Telegram permits it and an unavailable check is shown explicitly. `/dialogs` provides a paginated accessible-group fallback, with `/nextgroups` for more results. Existing hosts are retained when switching groups.

Administrative output is copyable. **Status & Logs → Recent Logs** formats events for reading and **Raw JSON Logs** retains machine-readable diagnostics. Set `QUIZBOT_DIAGNOSTICS=1` in the private service environment and restart for detailed question/answer diagnostics. Detailed logs are visible to authorized sudo operators and the VPS service log. The default logs contain matching metadata without question/answer content.

Answers come exclusively from local imported banks. The matcher performs no network requests. Telegram operations still require connectivity. Supported shorthand uses deterministic English/Hinglish substitutions and indexed task/rank constraints. Unknown or ambiguous input returns NO_ANSWER. Add reviewed aliases to cover campaign-specific wording.

See [implementation and validation report](docs/OFFLINE_UPGRADE.md) and [raw benchmark measurements](docs/benchmark_results.json).

Default question detection accepts `Q1:`, `Q (2) ;`, `Q3,`, `Q4—`, `Q5'` and `Q6 question text`. Spaces and parentheses around the number are supported. Configure other words such as `Ques` or `Question` through **Question Format**.


The candidate-retrieval follow-up fixes qualification/volume paraphrases using hard constraints and weighted lexical retrieval. See [actual-bank tests and separate query-class benchmarks](docs/PARAPHRASE_MATCHING.md). The complete run with the supplied CSV passed 100 tests. Offline matching validation is complete. Live Telegram and reliability verification remain pending.

## Context Knowledge and administration

Use **Context Knowledge** to preview reviewed topic facts, or upload the [fictional sample](examples/knowledge-delisting.json) to try the format. Knowledge answers cite the stored source. Existing CSV banks remain available. Use standard panel text for standard Telegram messages when your client has difficulty forwarding Rich Messages.

- [Telegram commands and reply preferences](docs/ADMINISTRATION.md)
- [Knowledge format, import and matching](docs/KNOWLEDGE.md)
- [Existing Lightsail deployment, migration and rollback](docs/LIGHTSAIL_UPGRADE.md)
- [Offline benchmark results](docs/CONTEXT_BENCHMARKS.md)

## QuizPulse dashboard

The compact dashboard uses plain Telegram messages and inline buttons for Hosts, Groups, bulk CSV and Context uploads, deletion, Test Question, Status, monitoring, reply permission and Settings. Keep bulk import files generated externally. See the [current workflows and commands](docs/QUIZPULSE.md), [external master prompt](docs/CSV_GENERATION_PROMPT.md), and [backup and upgrade procedure](docs/LIGHTSAIL_UPGRADE.md).

The [validation report](docs/QUIZPULSE_VALIDATION.md) records automated tests, before-and-after latency, and coverage of the supplied administrator questions.
