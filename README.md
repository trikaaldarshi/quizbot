# Telegram Quiz Engine

Quizbot uses a single Telegram user session to look up answers in local question banks. It accepts messages beginning with `Q:` from configured numeric host IDs in configured groups. It previews answers in Saved Messages by default. Enable group replies only with the organizer's authorization.

## Install on Ubuntu Lightsail

Use an Ubuntu 24.04 instance and connect by SSH, including from Android using Termius. Permit SSH from your own IP in the Lightsail firewall. The service only requires outbound network access.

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

CSV columns `question` and `answer` are required. Optional columns are `category`, `aliases`, `keywords`, `exclude`, `source`, and `event_version`. Separate values in `aliases`, `keywords`, and `exclude` with a pipe. Only enter aliases you have verified. A successful import immediately becomes available to the matcher. Conflicting answers remain in the banks and block the ambiguous match until the conflict is resolved. Similarity scores are ranking signals.

## Tests and benchmarks

From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q
.venv/bin/python -m benchmarks.benchmark_matcher
```

The benchmark measures local matching on synthetic banks of 100 to 100,000 entries. Its numbered product identifiers narrow the fuzzy candidate pool. Fuzzy times vary with how many records share the same context. Use `/ping` on an authenticated session to measure Telegram RPC latency separately.

## Troubleshooting

- If authentication fails, stop the service and rerun the interactive login command. Use only one process with the session at a time.
- If previews are missing, check `/status`, `/admins`, and `/test`. The host must post as their own user ID and start the message with `Q:`. Questions older than `QUIZBOT_MAX_AGE` seconds are skipped.
- If a question is ambiguous, use `/test` to see the conflicting entry IDs and correct the bank. If nothing matches, add the verified wording as a question or alias.
- Use `journalctl -u quiz_engine` for service and Telegram errors. Activity logs may include private question and answer text.

## Prepare and import CSV banks

Prepare banks externally using the [CSV generation prompt](docs/CSV_GENERATION_PROMPT.md). Review the output against the source, then send it as a document to Saved Messages with `/addcsv` in the caption. See the [CSV specification](docs/CSV_SPECIFICATION.md), [template](examples/template.csv), and [canonical Bybit sample](examples/bybit-spot-trading-arena-quiz.csv).

Set an active event with `/context Spot Trading Arena 2026-07`. The selection survives a restart. You can override it for one question with `/test Spot Trading Arena 2026-07: Leaderboard pool?`.

## Update an existing VPS installation

After the update is merged to `main`, run:

```sh
sudo systemctl stop quiz_engine
sudo git -C /opt/quizbot switch main
sudo git -C /opt/quizbot pull --ff-only origin main
sudo systemctl start quiz_engine
sudo systemctl status quiz_engine
```

SQLite adds the context table on startup. The service reuses its existing Telegram session and banks under `/var/lib/quizbot`. Check `/status` in Saved Messages and use `/start` to resume private previews.
