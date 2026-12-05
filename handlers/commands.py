# Created by @shuklaji

import asyncio
import json
from time import perf_counter_ns

from telethon import functions

from core.normalizer import normalize
from core.retrieval import tokens, constraints
from handlers.csv_import import parse_manual

HELP = """Use Upload CSV to import a bank, Groups and Quiz Hosts to configure monitoring,
and Test Question to verify answers. Start Preview shows matches in this private panel.
Use Emergency Stop to pause. Group replies require organizer authorization."""


class Commands:
    def __init__(self, client, owner, listener, banks, storage, log):
        self.client, self.owner, self.listener = client, owner, listener
        self.banks, self.storage, self.log = banks, storage, log

    async def execute(self, command, argument, *, authorized=None):
        if command == "/stop":
            self.listener.activate("stopped")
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
                self.listener.activate("preview")
                return "Monitoring enabled. Matches appear in this private bot panel."
            mode, group = argument.split()
            group = int(group)
            if mode != "reply" or not self.listener.hosts.get(group):
                raise ValueError("Usage: /start reply GROUP_ID with at least one authorized host")
            self.listener.activate("reply", group)
            return f"Group replies enabled for {group}."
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
            with self.storage.connect() as db:
                db.executemany("INSERT OR IGNORE INTO hosts VALUES (?,?)", ((group, user) for user in set(users)))
            self.listener.hosts = self.storage.hosts()
            return f"Updated hosts for {group}."
        if command == "/selectgroup":
            from telethon import utils
            entity = await self.client.get_entity(int(argument))
            self.storage.select_group(utils.get_peer_id(entity), entity.title, getattr(entity, "username", ""))
            self.listener.hosts = self.storage.hosts()
            return f"Selected {entity.title} ({utils.get_peer_id(entity)}). Open Quiz Hosts to add hosts."
        if command == "/setgroup":
            group = int(argument)
            if group >= 0:
                raise ValueError("Use the negative Telegram group ID")
            with self.storage.connect() as db:
                db.execute("INSERT OR IGNORE INTO groups VALUES (?)", (group,))
            self.listener.hosts = self.storage.hosts()
            return f"Configured group {group}."
        if command in {"/addadmin", "/deladmin"}:
            group, user = map(int, argument.split())
            if group not in self.listener.hosts or user <= 0:
                raise ValueError("Use a configured group ID and a positive numeric user ID")
            sql = ("INSERT OR IGNORE INTO hosts VALUES (?,?)" if command == "/addadmin"
                   else "DELETE FROM hosts WHERE group_id=? AND user_id=?")
            with self.storage.connect() as db:
                db.execute(sql, (group, user))
            self.listener.hosts = self.storage.hosts()
            return f"Updated hosts for {group}."
        if command == "/admins":
            return "\n".join(f"{group}: {', '.join(map(str, sorted(users))) or 'no hosts'}"
                             for group, users in sorted(self.listener.hosts.items())) or "No groups configured."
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
            result = self.banks.matcher.match(argument, self.listener.context)
            return (f"Question: {argument}\nNormalized: {normalize(argument)}\n"
                    f"Terms: {' '.join(tokens(argument))}\nConstraints: {constraints(tokens(argument))}\n"
                    f"{result.reason} · {result.method} · {result.elapsed_ns / 1000000:.3f} ms\n"
                    f"Banks: {result.banks} · Score: {result.score} · Candidates: {result.candidate_count}\n"
                    f"Entries: {', '.join(map(str, result.entries)) or 'none'}\n{result.answer or 'NO_ANSWER'}")
        if command == "/status":
            return (f"Mode: {self.listener.mode}\nReply group: {self.listener.reply_group or 'none'}"
                    f"\nActive context: {self.context_label()}"
                    f"\nSelected group: {self.storage.group_label()}\nConfigured groups: {len(self.listener.hosts)}\nConnected: {self.client.is_connected()}")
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

    def context_label(self):
        if self.listener.context is None:
            return "none"
        category, version = self.listener.context
        return f"{category} ({version})"
