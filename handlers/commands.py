# Created by @shuklaji

import asyncio
import csv
from pathlib import PurePath
from time import perf_counter_ns

from telethon import functions

from core.normalizer import normalize
from handlers.csv_import import parse_csv, parse_manual

HELP = """Saved Messages commands
/addcsv (caption on a UTF-8 CSV document)
/addans (followed by Q: and A: lines)
/listcsv
/delcsv BANK_ID
/delans ENTRY_ID (shown by /test)
/setgroup NEGATIVE_GROUP_ID
/addadmin GROUP_ID USER_ID
/deladmin GROUP_ID USER_ID
/admins
/start (private previews)
/start reply GROUP_ID (organizer authorization required)
/stop
/test QUESTION
/status
/context [CATEGORY EVENT_VERSION | clear]
/ping
/logs
/help"""


class Commands:
    def __init__(self, client, owner, listener, banks, storage, log):
        self.client, self.owner, self.listener = client, owner, listener
        self.banks, self.storage, self.log = banks, storage, log

    async def handle(self, event):
        if event.chat_id != self.owner or event.sender_id != self.owner or not event.out:
            return
        text = (event.raw_text or "").strip()
        parts = text.split(maxsplit=1)
        if not parts or not parts[0].startswith("/"):
            return
        command = parts[0].casefold()
        argument = parts[1] if len(parts) > 1 else ""
        try:
            response = await self.execute(command, argument, event)
        except (ValueError, csv.Error) as exc:
            self.log.event("command_input_error", command=command, error_type=type(exc).__name__)
            response = str(exc)
        except Exception as exc:
            self.log.event("command_error", command=command, error_type=type(exc).__name__)
            response = "Command failed. Check /logs."
        for offset in range(0, len(response), 4000):
            try:
                await self.client.send_message("me", response[offset:offset + 4000], parse_mode=None)
            except Exception as exc:
                self.log.event("command_response_error", error_type=type(exc).__name__)
                break

    async def execute(self, command, argument, event):
        if command == "/stop":
            self.listener.activate("stopped")
            return "Monitoring stopped."
        if command == "/start":
            if not argument:
                self.listener.activate("preview")
                return "Monitoring enabled. Answers go to Saved Messages."
            mode, group = argument.split()
            group = int(group)
            if mode != "reply" or not self.listener.hosts.get(group):
                raise ValueError("Usage: /start reply GROUP_ID with at least one authorized host")
            self.listener.activate("reply", group)
            return f"Group replies enabled for {group}."
        if command in {"/addcsv", "/addans"}:
            if command == "/addcsv":
                if not event.document or not event.file or event.file.ext.lower() != ".csv":
                    raise ValueError("Attach a CSV document with /addcsv in its caption")
                data = await event.download_media(bytes)
                entries = await asyncio.to_thread(parse_csv, data)
                name = PurePath(event.file.name or "questions.csv").name
            else:
                entries = parse_manual(argument)
                name = "Manual Q&A"
            bank, count, duplicates, conflicts = await asyncio.to_thread(self.banks.add, name, entries)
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
            elif argument:
                parts = argument.rsplit(maxsplit=1)
                if len(parts) != 2 or not all(map(normalize, parts)):
                    raise ValueError("Usage: /context CATEGORY EVENT_VERSION")
                self.storage.set_context(parts)
                self.listener.context = tuple(parts)
            return f"Active context: {self.context_label()}"
        if command == "/test":
            if not argument:
                raise ValueError("Usage: /test QUESTION")
            result = self.banks.matcher.match(argument, self.listener.context)
            return (f"{result.reason} · {result.method} · {result.elapsed_ns / 1000:.1f} µs\n"
                    f"Entries: {', '.join(map(str, result.entries)) or 'none'}\n{result.answer or ''}")
        if command == "/status":
            return (f"Mode: {self.listener.mode}\nReply group: {self.listener.reply_group or 'none'}"
                    f"\nActive context: {self.context_label()}"
                    f"\nConfigured groups: {len(self.listener.hosts)}\nConnected: {self.client.is_connected()}")
        if command == "/ping":
            start = perf_counter_ns()
            await self.client(functions.help.GetConfigRequest())
            return f"Telegram RPC: {(perf_counter_ns() - start) / 1_000_000:.1f} ms"
        if command == "/logs":
            return "\n".join(list(self.log.recent)[-10:])[-4000:] or "No events."
        return HELP if command == "/help" else "Unknown command. See /help."

    def context_label(self):
        if self.listener.context is None:
            return "none"
        category, version = self.listener.context
        return f"{category} ({version})"
