# Created by @shuklaji

import asyncio
import hashlib
import re
import time
from datetime import UTC, datetime

from telethon.errors import FloodWaitError

DEFAULT_QUESTION_FORMAT = "Q{n}: | Q:"


def compile_question_format(value):
    templates = [part.strip() for part in value.split("|")]
    if len(value) > 300 or not 1 <= len(templates) <= 10:
        raise ValueError("Enter up to 10 short question prefixes.")
    patterns = []
    for template in sorted(templates, key=len, reverse=True):
        literal = template.replace("{n}", "")
        if (template.count("{n}") > 1 or any(char in literal for char in "{}\r\n")
                or not any(char.isalpha() for char in literal)):
            raise ValueError("Use literal text and at most one {n} per prefix.")
        before, marker, after = template.partition("{n}")
        pattern = re.escape(before)
        if marker:
            pattern += "[1-9][0-9]*" + re.escape(after)
        if template[-1].isalnum() or template.endswith("{n}"):
            pattern += r"(?=\s)"
        patterns.append(pattern)
    return " | ".join(templates), re.compile(
        r"^\s*(?:" + "|".join(patterns) + r")\s*(.+)$", re.IGNORECASE | re.DOTALL
    )



class Listener:
    def __init__(self, client, storage, banks, log, max_age):
        self.client = client
        self.storage = storage
        self.banks = banks
        self.log = log
        self.max_age = max_age
        self.question_format, self.question_pattern = compile_question_format(
            storage.get_question_format() or DEFAULT_QUESTION_FORMAT
        )
        self.publish_preview = None
        self.hosts = storage.hosts()
        self.context = storage.get_context()
        self.mode = "stopped"
        self.reply_group = None
        self.generation = 0
        self.lock = asyncio.Lock()
        self.send_lock = asyncio.Lock()
        self.resume_at = 0.0
        self.last_cleanup = 0.0

    def activate(self, mode, group=None):
        self.mode, self.reply_group = mode, group
        self.generation += 1

    def set_question_format(self, value):
        templates, pattern = compile_question_format(value)
        self.storage.save_question_format(templates)
        self.question_format, self.question_pattern = templates, pattern
        self.generation += 1

    def allowed(self, event, generation):
        age = (datetime.now(UTC) - event.date).total_seconds()
        return (
            self.generation == generation
            and self.mode != "stopped"
            and (self.mode != "reply" or self.reply_group == event.chat_id)
            and event.sender_id in self.hosts.get(event.chat_id, ())
            and -5 <= age <= self.max_age
        )

    async def handle(self, event):
        generation = self.generation
        if not self.allowed(event, generation):
            return
        # Record non-question edits too, so they can invalidate a pending revision.
        prefix = self.question_pattern.match(event.raw_text or "")
        revision = int((event.edit_date or event.date).timestamp())
        if event.edit_date:
            revision = max(revision, int(event.date.timestamp())) + 1
        fingerprint = hashlib.sha256((event.raw_text or "").encode()).hexdigest()
        coordinates = (event.chat_id, event.id, revision)
        async with self.lock:
            if not self.allowed(event, generation):
                return
            now = time.time()
            if now - self.last_cleanup >= 3600:
                with self.storage.connect() as db:
                    db.execute("DELETE FROM messages WHERE observed_at < ?",
                               (int(now) - max(86400, self.max_age + 60),))
                self.last_cleanup = now
            if not self.storage.record(*coordinates, int(now), fingerprint):
                self.log.event("duplicate", chat_id=event.chat_id, message_id=event.id)
                return
        if not prefix or not (question := prefix[1].strip()):
            return
        matcher = self.banks.matcher
        result = matcher.match(question, self.context)
        self.log.event("match", chat_id=event.chat_id, message_id=event.id, question=question,
                       answer=result.answer, method=result.method, reason=result.reason,
                       banks=result.banks, score=result.score, elapsed_ns=result.elapsed_ns)
        if result.answer is None:
            return
        for attempt in range(2):
            async with self.send_lock:
                delay = self.resume_at - time.monotonic()
                if delay > 0:
                    remaining = self.max_age - (datetime.now(UTC) - event.date).total_seconds()
                    if not self.allowed(event, generation) or delay >= remaining:
                        return
                    await asyncio.sleep(delay)
                destination = None
                if self.mode == "reply":
                    destination = await event.get_input_chat()
                if matcher is not self.banks.matcher or not self.allowed(event, generation):
                    return
                if not self.storage.reserve(*coordinates, fingerprint):
                    return
                try:
                    if self.mode == "reply":
                        await self.client.send_message(destination, result.answer, reply_to=event.id, parse_mode=None)
                    else:
                        preview = f"Group {event.chat_id} · {result.method}\n{question[:500]}\n\n{result.answer}"
                        await self.publish_preview(preview, generation)
                    return
                except FloodWaitError as exc:
                    self.resume_at = time.monotonic() + exc.seconds
                    self.storage.release(*coordinates, fingerprint)
                    self.log.event("flood_wait", seconds=exc.seconds)
                except Exception as exc:
                    self.log.event("send_outcome_unknown", error_type=type(exc).__name__,
                                   chat_id=event.chat_id, message_id=event.id)
                    return
            if attempt == 0:
                await asyncio.sleep(0)
