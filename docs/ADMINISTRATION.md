# Telegram command reference

Created by @shuklaji.

Use commands in the private bot chat as owner or authorized operator. The panel offers confirmation before committing selected users, removals and knowledge changes.

| Command | Purpose |
| --- | --- |
| `/addgroup -1001234567890`, `/addgroup @groupusername` | Validate and configure a group. |
| `/selectgroup GROUP` | Set the group used by host actions. |
| `/rmgroup GROUP` | Remove the group, hosts and reply authorization after confirmation. |
| `/listgroups` | Inspect configured groups, selected group, host counts and status. |
| `/addhost @username`, `/addhost 123456789` | Resolve, validate and preview a host for the selected group. |
| `/rmhost USER` | Preview host removal. The Remove Host screen supports multi-select. |
| `/listhosts [GROUP_ID]` | List host IDs. |
| `/addhost GROUP_ID USER`, `/rmhost GROUP_ID USER` | Target a group explicitly. |
| `/addhosts GROUP_ID USER [USER ...]`, `/addadmin GROUP_ID USER`, `/deladmin GROUP_ID USER` | Compatibility commands. |
| `/authorizegroup GROUP_ID on/off` | Record or revoke explicit organizer permission after confirmation. |
| `/reply on/off/status` | Set or inspect the persistent multi-group reply preference. |
| `/context CATEGORY EVENT_VERSION`, `/context clear` | Set or clear the active event. |
| `/addcontext [FACTS]` | Preview a knowledge import. |
| `/listcontext [OFFSET]` | List up to 30 facts. |
| `/viewcontext ID` | Read one fact. |
| `/editcontext JSON` | Preview replacement of facts with existing IDs. |
| `/rmcontext ID`, `/clearcontext CLEAR` | Confirm fact deletion. |
| `/testcontext QUESTION` | Test only the knowledge index. |
| `/test QUESTION` | Test the combined answer engine. |
| `/cancel`, `/start` | Cancel current input or reopen the panel. |
| `/addcsv` in Saved Messages | Import a CSV using its caption or a reply. |

Start Preview clears Emergency Stop and starts private preview. Use **Group Replies** or `/reply on` to switch to automatically replying across validated, authorized groups with hosts. The stored preference can restore replies on restart after session and group access checks. Emergency Stop persists independently and blocks restores until cleared. Stop or disable invalidates pending answers that have yet to reach the Telegram send call. Telegram may already have accepted an in-flight send.

Native pickers use an expiring unique request ID. Normalize group access through the connected user session. Cancel closes the keyboard and discards pending selection. The panel sends standard Telegram text with content protection disabled. Telegram controls layout and forwarding restrictions at the chat and client levels.

The panel can report unknown host membership when the connected session lacks permission to check it. A confirmed nonmember is rejected. Numeric host removal works after a user leaves or changes username. Picker identities, access checks, forwarding and client rendering still need a live Telegram smoke test on the deployment account.

See the [current QuizPulse menu and command reference](QUIZPULSE.md) for bulk imports and bank deletion.
