# Telegram command reference

Created by @shuklaji.

Use the private bot chat from the account configured as `OWNER_ID`. The owner can use a different Telegram account for the connected Telethon session.

| Command | Result |
| --- | --- |
| `/start` | Open the QuizPulse dashboard. |
| `/reply on` | Validate the active group and hosts, then start automatic answer-only replies. Issue this command only after obtaining organizer permission. |
| `/reply off` | Stop monitoring and group replies. Persist OFF and invalidate pending sends. |
| `/test on` | Start monitoring and send diagnostics to the owner's private bot chat. Switches out of Reply mode. |
| `/test off` | Stop Test mode. |
| `/addgroup -1001234567890` | Validate and select a group by numeric ID. A different group starts in OFF. |
| `/addhosts @host1 123456789` | Resolve and add one or more hosts to the active group. |
| `/rmhosts @host1 123456789` | Remove one or more hosts from the active group. |
| `/listhosts` | Show the active group's hosts. |
| `/addcsv`, `/addcontext` | Start CSV or JSON upload. Attach files, use a command caption, or reply to an existing document. Review and confirm the batch. |
| `/delcsv`, `/delcontext` | Select one or more banks for deletion. Confirm the selection. |
| `/banks` | List CSV and JSON banks, IDs and record counts. |
| `/status` | Show connection, active target, mode, inventories, counters and matching latency. |
| `/logs` | Show recent copyable diagnostics. Use `/logs raw` for JSON. |
| `/settings` | Manage the Telegram user session and active event context. |
| `/ping` | Measure a Telegram RPC round trip independently of matching. |
| `/cancel` | Cancel the active input or pending confirmation. |

`/menu`, `/stop`, `/reply status`, `/help`, and `/context [CATEGORY EVENT_VERSION|clear]` remain available. For a one-off debugging query use `/test QUESTION`. It only renders private diagnostics.

Button toggles and mode commands share the same transitions. Both Reply and Test require a validated user session and configured hosts. OFF survives restarts. Saved Reply and Test modes are restored only after validation. A mode change invalidates work before it reaches the Telegram send call. Telegram can complete a send it already accepted.

For bulk imports, send the files in one session, review the per-file validation and then import the valid files. Each file stays independently deletable. See [QuizPulse workflows](QUIZPULSE.md) and [Lightsail upgrade and rollback](LIGHTSAIL_UPGRADE.md).
