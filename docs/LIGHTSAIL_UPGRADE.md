# In-place Lightsail upgrade and rollback

Created by @shuklaji.

The examples use the existing `quizbot.service` on Ubuntu 24.04. Installations using `quiz_engine.service` should substitute that service name in every systemctl and journalctl command. Run only one service against the persistent directory. Keep the existing environment file and Telegram session.

For a published revision, use the following commands during a maintenance window. The backup contains authentication state and belongs in a root-only directory. Stop the service before copying SQLite, its sidecars and the session files.

```sh
sudo systemctl stop quizbot
sudo sh -c 'umask 077; git -C /opt/quizbot rev-parse HEAD > /root/quizbot-pre-upgrade.commit'
sudo sh -c 'umask 077; tar -C / -czf /root/quizbot-pre-upgrade.tar.gz var/lib/quizbot etc/quizbot.env'
sudo git -C /opt/quizbot pull --ff-only origin main
sudo /opt/quizbot/.venv/bin/python -m pip install -r /opt/quizbot/requirements-panel.txt
sudo systemctl start quizbot
sudo systemctl status quizbot --no-pager
sudo journalctl -u quizbot -n 100 --no-pager
```

Startup creates the `knowledge`, `reply_settings` and `reply_authorizations` tables with `CREATE TABLE IF NOT EXISTS`. Existing banks, hosts, groups, event preferences and session files stay in place. Legacy groups need explicit organizer permission before persistent reply mode includes them. Test import and forwarding in the private chat before using group replies.

Code-only rollback retains state. The previous version ignores the new tables. Start the earlier revision in maintenance mode, and verify its monitoring/reply settings separately.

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
