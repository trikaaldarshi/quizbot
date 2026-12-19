# In-place Lightsail upgrade and rollback

Created by @shuklaji.

The examples use the existing `quizbot.service` on Ubuntu 24.04. Installations using `quiz_engine.service` should substitute that service name in every systemctl and journalctl command. Run only one service against the persistent directory. Keep the existing environment file and Telegram session.

After the upgrade is merged and published to `main`, use the following commands during a maintenance window. The backup contains authentication state and belongs in a root-only directory. Stop the service before copying SQLite, its sidecars and the session files.

```sh
sudo systemctl stop quizbot
sudo sh -c 'umask 077; git -C /opt/quizbot rev-parse HEAD > /root/quizbot-pre-upgrade.commit'
sudo sh -c 'umask 077; tar -C / -czf /root/quizbot-pre-upgrade.tar.gz var/lib/quizbot etc/quizbot.env'
sudo git -C /opt/quizbot switch main
sudo git -C /opt/quizbot pull --ff-only origin main
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements-panel.txt
sudo systemctl start quizbot
sudo systemctl status quizbot --no-pager
sudo journalctl -u quizbot -n 100 --no-pager
```

The command-first release creates the additive `monitoring_mode` table. Existing CSV and JSON banks, group and host records, event context, environment and session files are reused. First startup selects the prior valid active group, or the only configured group, and starts OFF. Multiple unselected groups require `/addgroup GROUP_ID`. Legacy organizer and sudo rows are retained on disk. Only `OWNER_ID` can operate the new panel.

After restart, send `/status`, `/banks`, `/listhosts`, and `/ping` in the private chat. Use `/test on` to verify an approved host's question and check provenance. Use `/test off` after verification. Use `/reply on` in an organizer-approved group. On later restarts, a saved mode is restored only after the session, group and host configuration pass validation.

Code-only rollback retains state. The previous version ignores the new tables. Send `/reply off` before stopping the upgraded service for rollback. Verify the earlier revision’s monitoring settings before allowing quiz traffic.

```sh
sudo systemctl stop quizbot
sudo sh -c 'git -C /opt/quizbot checkout --detach "$(cat /root/quizbot-pre-upgrade.commit)"'
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements-panel.txt
sudo systemctl start quizbot
sudo systemctl status quizbot --no-pager
```

If the state itself must be restored, first stop Quizbot. Move the current state directory and environment file aside to retain post-upgrade data. Extract the root-only backup and start the earlier code.

```sh
sudo systemctl stop quizbot
sudo mv /var/lib/quizbot /var/lib/quizbot.post-upgrade
sudo mv /etc/quizbot.env /etc/quizbot.env.post-upgrade
sudo tar -C / -xzf /root/quizbot-pre-upgrade.tar.gz
sudo systemctl start quizbot
```

QuizPulse adds `csv_imports`, `knowledge_banks` and `host_names`, plus a nullable bank reference on the existing knowledge table. Older facts are assigned to a Legacy knowledge bank. The CSV and JSON upload schemas stay compatible. After merging and publishing, use the existing `quizbot.service` upgrade steps above. To roll back to a build that writes the old knowledge table layout, restore the pre-upgrade state archive as well as the old code. Keep the moved post-upgrade directory as a separate backup if newer imports need to be recovered.
