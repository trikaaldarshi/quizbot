> Created by [@shuklaji](https://t.me/shuklaji).

<p align="center">
  <img src="docs/assets/quizbot-banner.svg" alt="Quizbot Telegram Quiz Engine. CSV import, local matching, and private preview." width="100%">
</p>

# Quizbot

**A self-hosted Telegram quiz engine for CSV and JSON knowledge banks.** QuizPulse listens for numbered or unnumbered quiz questions from configured hosts in one Telegram group. It uses offline matching to deliver private diagnostics or answer-only replies.

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Telegram via Telethon](https://img.shields.io/badge/Telegram-Telethon-229ED9?style=for-the-badge&logo=telegram&logoColor=white)
![SQLite WAL](https://img.shields.io/badge/SQLite-WAL-087E8B?style=for-the-badge&logo=sqlite&logoColor=white)

[🗺️ Setup](#setup) · [🛠️ Install](#install-on-ubuntu) · [🔐 Login](#login-methods) · [🤖 Bot commands](#bot-commands) · [🎛️ Controls](#bot-controls) · [💻 SSH commands](#ssh-service-commands) · [📥 CSV](#import-csv-banks)

## Setup

| Step | What to do | How to verify it |
| --- | --- | --- |
| 🛠️ Deploy | Configure `OWNER_ID` and start the service. | Open the private bot with `/start`. |
| 📋 Prepare | Upload reviewed banks with `/addcsv` or `/addcontext`. | Verify the inventory with `/banks`. |
| 👥 Configure | Run `/addgroup GROUP_ID` and `/addhosts USER_ID_OR_USERNAME ...`. | Check the group and hosts with `/status`. |
| 👀 Test | Run `/test on` and have a configured host send a fresh quiz question. | The owner receives a private diagnostic with answer, source and latency. |
| ✅ Operate | After organizer approval, run `/reply on`. Use `/reply off` to stop. | The active group receives answer-only replies. |

## Message flow

```mermaid
flowchart LR
    CSV["Reviewed CSV and JSON"] --> Import["Owner-only Aiogram panel"]
    Import --> Data["SQLite banks and RAM index"]
    Host["Approved host sends a quiz question"] --> Listener["Telethon checks group, host, and freshness"]
    Listener --> Match["Match using the active event context"]
    Data --> Match
    Match -->|Test mode| Preview["Private answers and diagnostics"]
    Match -->|Clear answer, authorized reply mode| Reply["Answer only in the configured group"]
    Match -->|Missing or ambiguous| Skip["Skip and record the reason"]
```

## What Quizbot does

| | Capability | How it works |
| --- | --- | --- |
| 📥 | **CSV import** | Upload a bank with **Upload CSV**. SQLite stores it and the in-memory index updates immediately. |
| 🎯 | **Local retrieval** | Exact and alias lookup run before contextual and fuzzy matching. Unresolved conflicts are skipped. |
| 🗂️ | **Event context** | Set a persistent category and event version. An explicit event reference overrides the active context. |
| 🔒 | **Private preview** | `/test on` sends private matching diagnostics. Use `/reply on` after organizer authorization. |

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

Get your Telegram API ID and hash from [my.telegram.org](https://my.telegram.org). Set `API_ID` and `API_HASH` in `/etc/quizbot.env` and use the default service state directory. Set `BOT_TOKEN` using a token from BotFather. For the first login, also set OWNER_ID to your numeric Telegram user ID. Keep this file and the session directory private. Start the service and open `/settings` → Login & Session in the bot.

```sh
sudo install -m 0644 /opt/quizbot/deployment/quizbot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now quizbot
sudo systemctl status quizbot
sudo journalctl -u quizbot -f
```

Use `sudo systemctl stop quizbot`, `sudo systemctl start quizbot`, or `sudo systemctl restart quizbot` from SSH. A saved Reply or Test mode can resume after session and group validation. OFF stays OFF.

## Login methods

| Method | Where | What to enter |
| --- | --- | --- |
| 📱 Phone login | /settings → Login & Session → Login by Phone | Phone number with country code, spaced OTP, and 2FA if requested |
| 🔑 Session string | `/etc/quizbot.env` → `STRING_SESSION` | A valid existing Telethon session string |
| 💻 SSH backup | VPS terminal → `main.py --login` | Follow the interactive Telegram login prompts |

### 📱 Phone login in the bot

For a fresh installation, set `OWNER_ID` to your numeric Telegram user ID alongside `BOT_TOKEN`, `API_ID`, and `API_HASH`. This identifies the owner before a Telethon session exists. Existing installations derive the owner from their saved session.

Open the private bot chat, send `/settings`, then choose **Login & Session → Login by Phone**. Send your phone number with country code, the Telegram code as `1 2 3 4 5`, and your 2FA password if prompted. The bot attempts to delete each input before processing it. The attempt expires after five minutes and can be cancelled from the panel.

Successful login saves an encrypted session on the VPS. Replacing a session stops monitoring. Enable the desired mode after verifying the new session. The encryption key is stored with restrictive permissions in `session.key`; retain it with the encrypted session across restarts. Codes and passwords are held only while processing the attempt. Bot conversations are cloud chats, so deletion and encryption on the VPS do not provide end-to-end protection for submitted messages. The configured owner controls phone login.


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

Send commands from the `OWNER_ID` account in the private bot chat.

| Task | Commands |
| --- | --- |
| Dashboard | `/start` |
| Monitoring | `/reply on`, `/reply off`, `/test on`, `/test off` |
| Setup | `/addgroup -1001234567890`, `/addhosts @quizhost 123456789`, `/rmhosts @quizhost`, `/listhosts` |
| Bank management | `/addcsv`, `/addcontext`, `/banks`, `/delcsv`, `/delcontext` |
| Service | `/status`, `/logs`, `/ping`, `/settings`, `/cancel` |

See the [complete command reference](docs/ADMINISTRATION.md).

## Import CSV banks

Only `question` and `answer` are required. See the [CSV specification](docs/CSV_SPECIFICATION.md), [template](examples/template.csv) and [Bybit sample](examples/bybit-spot-trading-arena-quiz.csv). Author and review CSV and JSON files externally using the [generation prompt](docs/CSV_GENERATION_PROMPT.md). Use one upload session for multiple files. Each file remains a separate bank. Fixed Terms banks use the same CSV management.

Use [Context Knowledge](docs/KNOWLEDGE.md) for structured JSON. Set the active event with `/context CATEGORY EVENT_VERSION`. An explicit event reference in a question can override the active selection.

## Bot controls

| Left | Right |
| --- | --- |
| Reply ON/OFF | Test ON/OFF |
| Upload CSV | Upload JSON |
| Manage Banks | Status & Logs |

The dashboard shows actual connection, mode, group, hosts and bank contents. Reply and Test are mutually exclusive. Switching groups stops monitoring and loads that group's own host list. Group answers contain only the requested verified facts. Source citations and match details remain available in private Test mode and logs.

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

Follow the [Lightsail upgrade and rollback runbook](docs/LIGHTSAIL_UPGRADE.md). It covers backing up SQLite and the Telegram session, upgrading the existing checkout, checking the service and rolling back.

## Troubleshooting

- Check the Telegram user session in `/settings` and confirm the target and hosts with `/status` and `/listhosts`.
- Have a configured host send a fresh question in the selected group using a prefix such as `Q1:`, `Q1.` or `Q (2) ;`. The listener skips messages older than `QUIZBOT_MAX_AGE`.
- Use `/test on` to inspect live diagnostics privately, or `/test QUESTION` to debug one query. Review the source and add an alias or verified fact when local evidence is insufficient.
- Use `/logs` for recent copyable events and `journalctl -u quizbot` for service errors.

## Credits and responsibility

> Created by [@shuklaji](https://t.me/shuklaji).

@shuklaji is not responsible for misuse, Telegram account restrictions, quiz disqualification, or losses arising from use. Operators are responsible for following Telegram’s terms and the organizer’s rules.


## Offline engine and architecture

`OWNER_ID` controls the private bot independently of the connected Telethon user account. Matching uses local indexes, structured event and rank constraints, deterministic English and Hinglish normalization, and RapidFuzz. Telegram operations still require connectivity. Unknown or ambiguous queries return `NO_ANSWER`.

- [QuizPulse state, answer rendering and bank workflows](docs/QUIZPULSE.md)
- [Context Knowledge format and retrieval](docs/KNOWLEDGE.md)
- [Candidate retrieval and paraphrase validation](docs/PARAPHRASE_MATCHING.md)
- [Offline Context benchmark methodology](docs/CONTEXT_BENCHMARKS.md)
