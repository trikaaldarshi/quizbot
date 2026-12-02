> Created by [@shuklaji](https://t.me/shuklaji).

<p align="center">
  <img src="docs/assets/quizbot-banner.svg" alt="Quizbot Telegram Quiz Engine. CSV import, local matching, and private preview." width="100%">
</p>

# Quizbot

**A self-hosted Telegram quiz engine that answers from your own CSV banks.** It listens for `Q:` messages from approved hosts, resolves them against local data, and previews answers in Saved Messages.

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Telegram via Telethon](https://img.shields.io/badge/Telegram-Telethon-229ED9?style=for-the-badge&logo=telegram&logoColor=white)
![SQLite WAL](https://img.shields.io/badge/SQLite-WAL-087E8B?style=for-the-badge&logo=sqlite&logoColor=white)
![Python test suite](https://img.shields.io/badge/pytest-32%20passed-21875A?style=for-the-badge&logo=pytest&logoColor=white)

[Roadmap](#roadmap) · [Flow](#message-flow) · [Install on Ubuntu](#install-on-ubuntu) · [Import CSV banks](#import-csv-banks) · [Commands](#saved-messages-commands) · [Benchmarks](#benchmarks)

## Roadmap

| Step | What to do | How to verify it |
| --- | --- | --- |
| 🛠️ Deploy | Install Quizbot on Ubuntu, configure the environment, and authenticate the Telethon session. | The `quiz_engine` service is active. |
| 📋 Prepare | Import a reviewed CSV bank. Set an event context if you use multiple editions. | `/listcsv` shows your bank and `/test` returns the expected answer. |
| 👥 Configure | Add the group ID and authorize the quiz host by numeric ID. Use the optional Aiogram panel to resolve a host's username. | `/admins` lists the host under the correct group. |
| 👀 Preview | Send `/start` in Saved Messages or tap **Start Preview** in the panel. Have the host send a fresh `Q:` message. | The matched answer appears in Saved Messages. |
| ✅ Operate | Enable group replies only with organizer authorization. Use **Emergency Stop** or `/stop` to pause monitoring. | `/status` shows the selected mode and reply group. |

## Message flow

```mermaid
flowchart LR
    CSV["Reviewed CSV"] --> Import["Saved Messages or Aiogram panel"]
    Import --> Data["SQLite banks and RAM index"]
    Host["Approved host sends Q:"] --> Listener["Telethon checks group, host, and freshness"]
    Listener --> Match["Match using the active event context"]
    Data --> Match
    Match -->|Clear answer, preview mode| Preview["Private Saved Messages preview"]
    Match -->|Clear answer, authorized reply mode| Reply["Reply in the configured group"]
    Match -->|Missing or ambiguous| Skip["Skip and record the reason"]
```

## What Quizbot does

| | Capability | How it works |
| --- | --- | --- |
| 📥 | **CSV import** | Upload a bank in Saved Messages. SQLite stores it and the in-memory index updates immediately. |
| 🎯 | **Local retrieval** | Exact and alias lookup run before contextual and fuzzy matching. Unresolved conflicts are skipped. |
| 🗂️ | **Event context** | Set a persistent category and event version. An explicit event reference overrides the active context. |
| 🔒 | **Private preview** | `/start` sends matches to Saved Messages. Enable group replies only with organizer authorization. |

## Install on Ubuntu

Use an Ubuntu 24.04 VPS, such as AWS Lightsail. Connect by SSH, including from Android using Termius. Permit SSH from your own IP in the Lightsail firewall. The service only requires outbound network access.

```sh
sudo apt update
sudo apt install -y git python3 python3-venv
sudo useradd --system --user-group --home-dir /var/lib/quizbot --shell /usr/sbin/nologin quizbot
sudo install -d -m 0700 -o quizbot -g quizbot /var/lib/quizbot
sudo git clone https://github.com/trikaaldarshi/quizbot.git /opt/quizbot
sudo python3 -m venv /opt/quizbot/.venv
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements.txt
sudo install -m 0600 /opt/quizbot/.env.example /etc/quizbot.env
sudoedit /etc/quizbot.env
```

Get your Telegram API ID and hash from [my.telegram.org](https://my.telegram.org). Set both fields in `/etc/quizbot.env` and set `QUIZBOT_STATE=/var/lib/quizbot`. Keep this file and the session directory private. Authenticate interactively with the phone number, Telegram login code, and two-step password if enabled. Run login while the service is stopped.

```sh
sudo bash -c 'set -a; source /etc/quizbot.env; set +a; exec runuser -u quizbot -- /opt/quizbot/.venv/bin/python /opt/quizbot/main.py --login'
sudo install -m 0644 /opt/quizbot/deployment/quiz_engine.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now quiz_engine
sudo systemctl status quiz_engine
sudo journalctl -u quiz_engine -f
```

Use `sudo systemctl stop quiz_engine`, `sudo systemctl start quiz_engine`, or `sudo systemctl restart quiz_engine` from SSH. After a restart, send `/start` in Saved Messages to reactivate monitoring.

## Import CSV banks

Only `question` and `answer` are required. The specification defines all eight supported fields. Prepare banks externally using the [CSV generation prompt](docs/CSV_GENERATION_PROMPT.md). Review the output against the source, then send it as a document to Saved Messages with `/addcsv` in the caption. See the [CSV specification](docs/CSV_SPECIFICATION.md), [template](examples/template.csv), and [canonical Bybit sample](examples/bybit-spot-trading-arena-quiz.csv).

Set an active event with `/context Spot Trading Arena 2026-07`. The selection survives a restart. You can override it for one question with `/test Spot Trading Arena 2026-07: Leaderboard pool?`.

## Saved Messages commands

| Command | Action |
| --- | --- |
| `/setgroup GROUP_ID` | Add a numeric group ID, using Telethon's negative ID format |
| `/addadmin GROUP_ID USER_ID` | Allow a positive numeric Telegram user ID for that group |
| `/deladmin GROUP_ID USER_ID`, `/admins` | Remove or list authorized hosts |
| `/addcsv` | Import a UTF-8 CSV document by putting the command in its caption |
| `/addans` | Insert one or more pairs of `Q: question` and `A: answer` on separate lines below the command |
| `/listcsv`, `/delcsv BANK_ID` | List all banks, including manual imports, or delete one |
| `/delans ENTRY_ID` | Delete a single entry. Find IDs in `/test` output |
| `/start` | Enable private previews across configured groups |
| `/start reply GROUP_ID` | Enable group replies for one organizer-authorized group |
| `/stop` | Stop monitoring and suppress pending retries |
| `/test QUESTION` | Test the current banks without sending to a group |
| `/context CATEGORY EVENT_VERSION`, `/context`, `/context clear` | Set, view, or clear the persistent event context |
| `/status`, `/ping`, `/logs`, `/help` | Inspect mode, measure one Telegram RPC, view recent events, or see command usage |

## Benchmarks

Measured on Python 3.12 with 1,000 samples per operation and a synthetic bank of 100,000 entries. Figures are in microseconds.

| Local operation | Median | P95 | P99 | Max |
| --- | ---: | ---: | ---: | ---: |
| Normalize question | 2.92 | 2.98 | 3.88 | 21.35 |
| Exact dictionary lookup | 0.08 | 0.10 | 0.11 | 0.20 |
| Full exact match | 4.88 | 5.00 | 8.39 | 62.37 |
| Full alias match | 3.73 | 3.83 | 6.00 | 36.98 |
| Full fuzzy match | 7.07 | 7.21 | 13.64 | 25.12 |

The full-match rows measure local normalization and matching. Telegram delivery latency depends on the live connection. Use `/ping` to measure a Telegram RPC round trip on your VPS.

## Run the tests

The latest run passed all 32 tests. Reproduce the tests and benchmark from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q
.venv/bin/python -m benchmarks.benchmark_matcher
```

The benchmark measures local matching on synthetic banks of 100 to 100,000 entries. Its numbered product identifiers narrow the fuzzy candidate pool. Fuzzy times vary with how many records share the same context.

## Update an existing VPS installation

To update from `main`, run the following on the VPS.

```sh
sudo systemctl stop quiz_engine
sudo git -C /opt/quizbot switch main
sudo git -C /opt/quizbot pull --ff-only origin main
sudo systemctl start quiz_engine
sudo systemctl status quiz_engine
```

On the first startup with event context support, SQLite adds the context table. The service reuses its existing Telegram session and banks under `/var/lib/quizbot`. Check `/status` in Saved Messages and use `/start` to resume private previews.
## Troubleshooting

- If authentication fails, stop the service and rerun the interactive login command. Use only one process with the session at a time.
- If previews are missing, check `/status`, `/admins`, and `/test`. The host must post as their own user ID and start the message with `Q:`. Questions older than `QUIZBOT_MAX_AGE` seconds are skipped.
- If a question is ambiguous, use `/test` to see the conflicting entry IDs and correct the bank. If nothing matches, add the verified wording as a question or alias.
- Use `journalctl -u quiz_engine` for service and Telegram errors. Activity logs may include private question and answer text.

## Credits and responsibility

**Created by @shuklaji.** @shuklaji is not responsible for any misuse, Telegram account restrictions, disqualification from quizzes, or losses arising from the use of Quizbot. Operators are responsible for following Telegram’s terms and each quiz organizer’s rules.

## Optional Telegram control panel

To install the owner-only Aiogram panel, install its optional dependencies in the VPS virtual environment:

```sh
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements-panel.txt
```

Set `QUIZBOT_PANEL_TOKEN` in the private service environment file using a token from BotFather. Optionally set `QUIZBOT_MANAGER_URL` to your public contact link. Restart the service and send `/start` in a private chat with the bot. Access is limited to the numeric ID of the authenticated Telethon account.

The panel uses headings, tables, and colored buttons embedded in a Telegram Rich Message. Use a Telegram client that supports Rich Messages. The bot starts after the existing Telethon session is authenticated. Use **Login & Session → Health Check** to verify the session. The dashboard shares banks, event context, and monitoring controls with Saved Messages. Enable group replies only after obtaining organizer authorization.
