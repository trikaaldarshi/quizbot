# Created by @shuklaji

import asyncio
from collections import deque
import json
from time import monotonic, perf_counter_ns

from telethon import functions

from core.match_output import diagnostic, provenance
from core.normalizer import normalize
from handlers.csv_import import parse_manual
from handlers.groups import resolve_group, resolve_user

HELP = """Configure a group with /addgroup GROUP_ID and hosts with /addhosts USER.
Use /reply on for group answers after obtaining organizer permission, or /test on for private diagnostics.
Use /reply off to stop monitoring. /test off stops test mode.
Use /addcsv or /addcontext to upload banks. /banks lists banks. /status and /logs show activity."""


class Commands:
    def __init__(self, client, owner, listener, banks, storage, log):
        self.client, self.owner, self.listener = client, owner, listener
        self.banks, self.storage, self.log = banks, storage, log
        self._dashboard_cache = None
        self.session_ready = True

    async def execute(self, command, argument, *, authorized=None):
        if command in {"/reply", "/test", "/stop"}:
            if command == "/stop":
                if argument:
                    raise ValueError("Usage: /stop")
                await self.listener.set_monitoring("off")
                return "Monitoring stopped."
            if argument in {"on", "off"} or command == "/reply":
                return await self.monitor(command[1:], argument, authorized)
        if command == "/start":
            return await self.dashboard()
        if command == "/addgroup":
            if not argument.startswith("-") or not argument[1:].isdigit() or int(argument) >= 0:
                raise ValueError("Usage: /addgroup NEGATIVE_GROUP_ID")
            group, title, username = await resolve_group(self.client, argument)
            if authorized is not None and not authorized():
                return "Operator access was revoked."
            listener = self.listener
            if group == listener.target_group:
                async with listener.settings_lock:
                    await asyncio.to_thread(self.storage.select_group, group, title, username)
                    listener.target_title = title
                return f"Group already configured: {title} ({group})."
            # Pause before publishing the replacement. A failed validation above leaves the old target alone.
            listener.activate("stopped")
            listener.reply_enabled = False
            listener.emergency_stopped = True
            listener.saved_mode = "off"
            async with listener.settings_lock:
                await asyncio.to_thread(self.storage.select_group, group, title, username, reset_monitoring=True)
                listener.target_group, listener.target_title = group, title
                listener.refresh_hosts()
            return f"Group configured: {title} ({group}). Monitoring is OFF."
        if command in {"/addhosts", "/rmhosts", "/listhosts"}:
            return await self.manage_hosts(command, argument, authorized)
        if command == "/banks":
            from handlers.bulk_banks import list_banks
            csv_banks, context_banks = await asyncio.gather(
                asyncio.to_thread(list_banks, self.banks, "csv"),
                asyncio.to_thread(list_banks, self.banks, "context"))
            return "\n".join((
                "CSV banks", *(f"#{row[0]} {row[1]} · {row[2]} questions" for row in csv_banks),
                *(["No CSV banks."] if not csv_banks else []),
                "JSON banks", *(f"#{row[0]} {row[1]} · {row[2]} facts" for row in context_banks),
                *(["No JSON banks."] if not context_banks else []),
            ))
        if command == "/authorizegroup":
            group_text, setting = argument.split()
            group = int(group_text)
            if group not in self.listener.hosts or setting not in {"on", "off"}:
                raise ValueError("Choose a configured group and on or off.")
            self.storage.authorize_group(group, setting == "on")
            _, _, self.listener.authorized_groups = self.storage.reply_settings()
            self.listener.generation += 1
            if setting == "on":
                await self.listener.validate_reply_groups()
            return f"Organizer authorization {setting} for {group}."
        if command == "/listgroups":
            selected = self.storage.selected_group()
            return "\n".join(
                f"{title or 'Group'} ({group}) {('@' + username) if username else ''}"
                f"{' · selected' if group == selected else ''} · {count} host(s)"
                f" · replies {'on' if count and self.listener.replying_to(group) else 'off'}"
                f" · monitoring {'on' if count and self.listener.mode != 'stopped' else 'off'}"
                for group, title, username, count in self.storage.groups()
            ) or "No groups configured."
        if command in {"/selectgroup", "/rmgroup"}:
            if command == "/rmgroup" and argument.lstrip("-").isdigit():
                group = int(argument)
            else:
                group, title, username = await resolve_group(self.client, argument)
            if authorized is not None and not authorized():
                return "Operator access was revoked."
            if command == "/rmgroup":
                if not self.storage.remove_group(group):
                    return "Group not configured."
                self.listener.validated_groups.discard(group)
                self.listener.authorized_groups.discard(group)
                result = f"Removed group {group}."
            else:
                self.storage.select_group(group, title, username)
                self.listener.validated_groups.add(group)
                result = f"Selected {title} ({group})."
            self.listener.refresh_hosts()
            return result
        if command in {"/addhost", "/rmhost"}:
            parts = argument.split()
            group = int(parts.pop(0)) if len(parts) > 1 else self.storage.selected_group()
            if group not in self.listener.hosts or not parts:
                raise ValueError("Select a configured group first.")
            ids = []
            for part in parts:
                if command != "/addhost" and part.isdigit():
                    ids.append(int(part))
                else:
                    user, _ = await resolve_user(self.client, part, group if command == "/addhost" else None)
                    ids.append(user)
            if authorized is not None and not authorized():
                return "Operator access was revoked."
            with self.storage.connect() as db:
                sql = ("INSERT OR IGNORE INTO hosts VALUES (?,?)" if command == "/addhost"
                       else "DELETE FROM hosts WHERE group_id=? AND user_id=?")
                db.executemany(sql, ((group, user) for user in ids))
            self.listener.refresh_hosts()
            return f"Updated hosts for {group}."
        if command == "/addans":
            entries = parse_manual(argument)
            bank, count, duplicates, conflicts = await asyncio.to_thread(self.banks.add, "Manual Q&A", entries)
            rows = ", ".join(map(str, conflicts)) or "none"
            return f"Bank {bank}: {count} saved, {duplicates} duplicates. Conflicting entry numbers: {rows}."
        if command == "/listcsv":
            banks = await asyncio.to_thread(self.banks.list_banks)
            return "\n".join(f"{bank}  {name}  ({count})" for bank, name, count in banks) or "No banks."
        if command in {"/delcsv", "/delans"}:
            table = "banks" if command == "/delcsv" else "entries"
            removed = await asyncio.to_thread(self.banks.delete, table, int(argument))
            return "Deleted." if removed else "ID not found."
        if command == "/setgroup":
            group = int(argument)
            if group >= 0:
                raise ValueError("Use the negative Telegram group ID")
            with self.storage.connect() as db:
                db.execute("INSERT OR IGNORE INTO groups VALUES (?)", (group,))
            self.listener.refresh_hosts()
            return f"Configured group {group}."
        if command in {"/addadmin", "/deladmin"}:
            group, user = map(int, argument.split())
            if group not in self.listener.hosts or user <= 0:
                raise ValueError("Use a configured group ID and a positive numeric user ID")
            sql = ("INSERT OR IGNORE INTO hosts VALUES (?,?)" if command == "/addadmin"
                   else "DELETE FROM hosts WHERE group_id=? AND user_id=?")
            with self.storage.connect() as db:
                db.execute(sql, (group, user))
            self.listener.refresh_hosts()
            return f"Updated hosts for {group}."
        if command == "/admins":
            return "\n".join(f"{group}: {', '.join(map(str, sorted(users))) or 'no hosts'}"
                             for group, users in sorted(self.listener.hosts.items())) or "No groups configured."
        if command in {"/listcontext", "/viewcontext", "/addcontext", "/editcontext", "/rmcontext", "/clearcontext"}:
            from handlers.knowledge import manage
            return await asyncio.to_thread(manage, self.banks, command, argument)
        if command == "/testcontext":
            index = self.banks.matcher.knowledge
            answer, reason = index.match(normalize(argument), self.listener.context)
            return answer or f"NO_ANSWER · {reason}"
        if command == "/context":
            if argument.casefold() == "clear":
                self.storage.set_context(None)
                self.listener.context = None
                self.listener.generation += 1
            elif argument:
                parts = argument.rsplit(maxsplit=1)
                if len(parts) != 2 or not all(map(normalize, parts)):
                    raise ValueError("Usage: /context CATEGORY EVENT_VERSION")
                self.storage.set_context(parts)
                self.listener.context = tuple(parts)
                self.listener.generation += 1
            return f"Active context: {self.context_label()}"
        if command == "/test":
            if not argument:
                raise ValueError("Usage: /test QUESTION")
            matcher = self.banks.matcher
            result = matcher.match(argument, self.listener.context)
            return diagnostic(argument, result, *provenance(matcher, result))
        if command == "/statistics":
            matcher = self.banks.matcher
            knowledge = matcher.knowledge
            cache = knowledge.match.cache_info()
            return (f"Groups: {len(self.listener.hosts)}\n"
                    f"Configured hosts: {sum(map(len, self.listener.hosts.values()))}\n"
                    f"CSV exact keys: {len(matcher.exact)} · aliases: {len(matcher.aliases)}\n"
                    f"Knowledge scopes: {len(knowledge.scopes)}\n"
                    f"Knowledge cache hits: {cache.hits} · misses: {cache.misses}")
        if command == "/status":
            summary = await self.dashboard()
            listener = self.listener
            counts = listener.match_counts
            total = sum(counts.values())
            samples = sorted(listener.match_latencies)
            p95 = samples[max(0, (95*len(samples)+99)//100-1)] / 1e6 if samples else None
            recent = []
            events = getattr(self.log, "recent", ())
            for line in events if isinstance(events, (list, tuple, deque)) else ():
                event = json.loads(line)
                if event.get("error_type"):
                    recent.append(f"{event.get('event')} · {event['error_type']}")
            return (summary + f"\nRAM index loaded · uptime {monotonic()-listener.started_at:.0f} s"
                    + f"\nProcessed {total} · answered {total-counts['NO_ANSWER']} · NO_ANSWER {counts['NO_ANSWER']}"
                    + f"\nSkipped {listener.skipped} · sent replies {listener.sent}"
                    + "\nConfigured hosts: " + await self.manage_hosts("/listhosts", "", authorized)
                    + "\nStages: " + (", ".join(f"{name} {count}" for name, count in counts.items()) or "none")
                    + "\nRecent local p95: " + (f"{p95:.3f} ms" if p95 is not None else "no matches yet")
                    + "\nRecent errors: " + ("; ".join(recent[-5:]) or "none"))
        if command == "/ping":
            start = perf_counter_ns()
            async with asyncio.timeout(5):
                await self.client(functions.help.GetConfigRequest())
            return f"Telegram RPC: {(perf_counter_ns() - start) / 1_000_000:.1f} ms"
        if command == "/logs":
            events = list(reversed(self.log.recent))[:10]
            if argument == "raw":
                return "\n".join(events) or "No events."
            lines = []
            for event in events:
                data = json.loads(event)
                lines.append("\n".join(f"{key}: {value}" for key, value in data.items()))
            return "\n\n".join(lines) or "No events."
        return HELP if command == "/help" else "Unknown command. See /help."

    async def dashboard(self):
        def summary():
            with self.storage.connect() as db:
                return tuple(db.execute(sql).fetchone()[0] for sql in (
                    "SELECT count(*) FROM banks", "SELECT count(*) FROM entries",
                    "SELECT count(*) FROM knowledge_banks", "SELECT count(*) FROM knowledge"))
        snapshot = self.banks.matcher
        cache = self._dashboard_cache
        if cache is None or cache[0] is not snapshot:
            cache = (snapshot, await asyncio.to_thread(summary))
            self._dashboard_cache = cache
        csv, questions, context, facts = cache[1]
        listener = self.listener
        connection = "disconnected"
        if self.client.is_connected():
            connection = "connected" if self.session_ready else "session required"
        group = listener.target_group
        title = f"{listener.target_title or 'Group'} ({group})" if group is not None else "Not configured"
        mode = {"reply": "REPLY", "test": "TEST"}.get(listener.mode, "OFF")
        return (f"Connection: {connection.capitalize()}"
                f"\nMode: {mode}\nGroup: {title}\nHosts: {len(listener.hosts.get(group, ()))}"
                f"\nCSV: {questions} questions · {csv} banks"
                f"\nContext: {facts} facts · {context} banks"
                f"\nActive event: {self.context_label()}")

    async def monitor(self, mode, setting, authorized=None):
        listener = self.listener
        if setting == "off":
            if mode == "reply" or listener.mode == "test":
                await listener.set_monitoring("off")
            else:
                # Stop a TEST enable still waiting for Telegram validation.
                listener.generation += 1
            return f"Mode: {listener.mode.upper() if listener.mode in {'reply', 'test'} else 'OFF'}"
        if setting == "status":
            return await self.dashboard()
        if setting != "on":
            raise ValueError(f"Usage: /{mode} on or /{mode} off")
        group, generation = listener.target_group, listener.generation
        if group is None or not listener.hosts.get(group):
            raise ValueError("Configure one group with /addgroup and add hosts with /addhosts first.")
        async with asyncio.timeout(8):
            account = await self.client.get_me()
            if account is None or getattr(account, "bot", False):
                raise ValueError("Connect an authorized user session in /settings first.")
            if generation != listener.generation:
                return "Monitoring changed during validation. Retry if needed."
            await self.client.get_permissions(group, "me")
        if generation != listener.generation or (authorized is not None and not authorized()):
            return "Monitoring changed during validation. Retry if needed."
        await listener.set_monitoring(mode)
        return f"Mode: {mode.upper()}"

    async def manage_hosts(self, command, argument, authorized=None):
        group = self.listener.target_group
        if group is None:
            return "Configure a group with /addgroup GROUP_ID first."
        if command == "/listhosts":
            def labels():
                with self.storage.connect() as db:
                    return dict(db.execute("SELECT user_id,label FROM host_names"))
            names = await asyncio.to_thread(labels)
            return "\n".join(names.get(user, str(user)) for user in sorted(self.listener.hosts.get(group, ()))) or "No hosts."
        items = tuple(dict.fromkeys(argument.split()))
        if not items:
            raise ValueError(f"Usage: {command} USER_ID_OR_USERNAME [MORE_USERS]")
        adding = command == "/addhosts"
        resolved, failed = {}, []
        for item in items:
            if item.startswith("-") or (item.isdecimal() and int(item) == 0):
                failed.append(f"{item}: expected a positive user ID or username")
                continue
            try:
                if not adding and item.isdecimal():
                    identifier, label = int(item), item
                else:
                    identifier, label = await resolve_user(self.client, item, group if adding else None)
                resolved[identifier] = label
            except Exception as exc:
                description = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("The user is not") else "could not validate this user"
                failed.append(f"{item}: {description}")
        if group != self.listener.target_group or (authorized is not None and not authorized()):
            return "The active group or authorization changed. Retry the host command."
        existing = self.listener.hosts.get(group, set())
        results = []
        with self.storage.connect() as db:
            for identifier, label in resolved.items():
                if adding:
                    db.execute("INSERT OR IGNORE INTO hosts VALUES (?,?)", (group, identifier))
                    db.execute("INSERT OR REPLACE INTO host_names VALUES (?,?)", (identifier, label))
                    results.append(f"{label}: {'already configured' if identifier in existing else 'added'}")
                else:
                    changed = db.execute("DELETE FROM hosts WHERE group_id=? AND user_id=?", (group, identifier)).rowcount
                    results.append(f"{label}: {'removed' if changed else 'not configured'}")
        self.listener.refresh_hosts()
        return "\n".join([*results, *failed])

    def context_label(self):
        if self.listener.context is None:
            return "none"
        category, version = self.listener.context
        return f"{category} ({version})"
