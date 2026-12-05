# Created by @shuklaji

import asyncio
from collections import deque
import json
from time import monotonic, perf_counter_ns

from telethon import functions

from core.normalizer import clean_question, normalize
from core.retrieval import tokens, constraints
from handlers.csv_import import parse_manual
from handlers.groups import resolve_group, resolve_user

HELP = """Use Upload CSV to import a bank, Groups and Quiz Hosts to configure monitoring,
and Test Question to verify answers. Start Preview shows matches in this private panel.
Use Emergency Stop to pause. Group replies require organizer authorization."""


class Commands:
    def __init__(self, client, owner, listener, banks, storage, log):
        self.client, self.owner, self.listener = client, owner, listener
        self.banks, self.storage, self.log = banks, storage, log
        self._dashboard_cache = None

    async def execute(self, command, argument, *, authorized=None):
        if command == "/stop":
            if argument:
                raise ValueError("Usage: /stop")
            await self.listener.emergency_stop()
            return "Monitoring stopped."
        if command == "/start":
            generation = self.listener.generation
            try:
                async with asyncio.timeout(5):
                    account = await self.client.get_me()
                if account is None or getattr(account, "bot", False):
                    raise ValueError("Unauthorized session")
            except Exception:
                return "Telegram session unavailable. Open Login & Session."
            if authorized is not None and not authorized():
                return "Operator access was revoked."
            if generation != self.listener.generation:
                return "Start cancelled because monitoring settings changed."
            if not argument:
                self.listener.emergency_stopped = False
                self.listener.activate("preview")
                await self.listener.persist_reply_settings()
                return "Monitoring enabled. Matches appear in this private bot panel."
            mode, group = argument.split()
            group = int(group)
            if mode != "reply" or not self.listener.hosts.get(group):
                raise ValueError("Usage: /start reply GROUP_ID with at least one authorized host")
            if group not in self.listener.authorized_groups or group not in self.listener.validated_groups:
                raise ValueError("Organizer authorization and group access must be verified.")
            await self.listener.configure_replies(True)
            return f"Group replies enabled for authorized groups, including {group}."
        if command == "/reply":
            if argument not in {"on", "off", "status"}:
                raise ValueError("Use /reply on, off or status.")
            listener = self.listener
            if argument == "off":
                await listener.configure_replies(False)
            if argument == "on":
                generation = listener.generation
                async with asyncio.timeout(5):
                    account = await self.client.get_me()
                if account is None or getattr(account, "bot", False):
                    raise ValueError("Connect an authorized user session first.")
                if authorized is not None and not authorized():
                    return "Operator access was revoked."
                if generation != listener.generation:
                    return "Reply settings changed while validating the session."
                await listener.configure_replies(True)
                await listener.validate_reply_groups()
            lines = [f"Group Replies: {'ON' if listener.reply_enabled else 'OFF'}"]
            if listener.emergency_stopped:
                lines.append("Emergency Stop is active. Start Preview clears it.")
            for group, hosts in listener.hosts.items():
                if not hosts:
                    reason = "no hosts"
                elif group not in listener.authorized_groups:
                    reason = "organizer authorization required"
                elif group not in listener.validated_groups:
                    reason = "group access not verified"
                else:
                    reason = "enabled" if listener.replying_to(group) else "paused"
                lines.append(f"{group}: {reason}")
            return "\n".join(lines)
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
        if command == "/listhosts":
            groups = {int(argument): self.listener.hosts.get(int(argument), ())} if argument else self.listener.hosts
            def labels():
                with self.storage.connect() as db:
                    return dict(db.execute("SELECT user_id,label FROM host_names"))
            names = await asyncio.to_thread(labels)
            return "\n".join(
                f"Group {group}\n" + ("\n".join(f"{user} · {names[user]}" if user in names else str(user)
                                                for user in sorted(users)) or "No hosts.")
                for group, users in groups.items()) or "Select a group in Groups first."
        if command in {"/addgroup", "/selectgroup", "/rmgroup"}:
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
        if command in {"/addhost", "/rmhost", "/rmhosts"}:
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
        if command == "/addhosts":
            group, *users = map(int, argument.split())
            if group not in self.listener.hosts or not users or any(user <= 0 for user in users):
                raise ValueError("Select a configured group and valid hosts")
            labels = await asyncio.gather(*(resolve_user(self.client, str(user), group) for user in set(users)))
            if authorized is not None and not authorized():
                return "Operator access was revoked."
            if group not in self.listener.hosts:
                raise ValueError("The selected group was removed.")
            with self.storage.connect() as db:
                db.executemany("INSERT OR REPLACE INTO host_names VALUES (?,?)", labels)
                db.executemany("INSERT OR IGNORE INTO hosts VALUES (?,?)", ((group, user) for user in set(users)))
            self.listener.refresh_hosts()
            return f"Updated hosts for {group}."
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
            provenance = []
            for identifier in result.entries:
                record = matcher.retrieval.rows.get(identifier)
                if record:
                    entry = record[0].entry
                    provenance.append(f"{entry.category} · {entry.event_version} · {entry.source or 'source unavailable'}")
            return (f"Question: {argument}\nNormalized: {normalize(clean_question(argument))}\n"
                    f"Terms: {' '.join(tokens(argument))}\nConstraints: {constraints(tokens(argument))}\n"
                    f"{result.reason} · {result.method} · {result.elapsed_ns / 1000000:.3f} ms\n"
                    f"Banks: {result.banks} · Score: {result.score} · Candidates: {result.candidate_count}\n"
                    f"Entries: {', '.join(map(str, result.entries)) or 'none'}\n{result.answer or 'NO_ANSWER'}\n" + "\n".join(dict.fromkeys(provenance)))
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
                    + "\nStages: " + (", ".join(f"{name} {count}" for name, count in counts.items()) or "none")
                    + "\nRecent local p95: " + (f"{p95:.3f} ms" if p95 is not None else "no matches yet")
                    + "\nRecent errors: " + ("; ".join(recent[-5:]) or "none"))
        if command == "/ping":
            start = perf_counter_ns()
            async with asyncio.timeout(5):
                await self.client(functions.help.GetConfigRequest())
            return f"Telegram RPC: {(perf_counter_ns() - start) / 1_000_000:.1f} ms"
        if command == "/logs":
            events = list(self.log.recent)[-10:]
            if argument == "raw":
                return "\n".join(events)[-12000:] or "No events."
            lines = []
            for event in events:
                data = json.loads(event)
                lines.append("\n".join(f"{key}: {value}" for key, value in data.items()))
            return "\n\n".join(lines)[-12000:] or "No events."
        return HELP if command == "/help" else "Unknown command. See /help."

    async def dashboard(self):
        def summary():
            with self.storage.connect() as db:
                return tuple(db.execute(sql).fetchone()[0] for sql in (
                    "SELECT count(*) FROM banks", "SELECT count(*) FROM entries",
                    "SELECT coalesce(sum(json_array_length(json_extract(payload,'$.aliases'))),0) FROM entries",
                    "SELECT count(*) FROM knowledge_banks", "SELECT count(*) FROM knowledge",
                    "SELECT count(*) FROM knowledge WHERE json_extract(payload,'$.verified')=1"))
        snapshot = self.banks.matcher
        cache = self._dashboard_cache
        if cache is None or cache[0] is not snapshot:
            cache = (snapshot, await asyncio.to_thread(summary))
            self._dashboard_cache = cache
        csv, questions, aliases, context, facts, verified = cache[1]
        listener = self.listener
        connection = "connected" if self.client.is_connected() else "disconnected"
        active = sum(listener.replying_to(group) for group in listener.hosts)
        return (f"Monitoring {listener.mode} · session {connection}"
                f"\nReplies {'ON' if listener.reply_enabled else 'OFF'} · active in {active} group(s)"
                f"\n{len(listener.hosts)} groups · {sum(map(len, listener.hosts.values()))} host assignments"
                f"\nCSV {csv} banks · {questions} questions · {aliases} aliases"
                f"\nContext {context} banks · {facts} facts ({verified} verified, {facts-verified} unverified)"
                f"\nActive event {self.context_label()}")

    def context_label(self):
        if self.listener.context is None:
            return "none"
        category, version = self.listener.context
        return f"{category} ({version})"
