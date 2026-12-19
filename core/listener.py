# Created by @shuklaji

import asyncio
import hashlib
import os
from collections import Counter, deque
from html import unescape
from core.match_output import diagnostic, provenance, reply_text
from core.normalizer import normalize
from core.retrieval import tokens, constraints
import re
import time
from datetime import UTC, datetime

from telethon.errors import FloodWaitError

DEFAULT_QUESTION_FORMAT = "Q{n}: | Q:"


def compile_question_format(value, max_templates=10):
    templates = [part.strip() for part in value.split("|")]
    if len(value) > 330 or not 1 <= len(templates) <= max_templates:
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
        if template.casefold() == "q{n}:":
            separator = r"[:.),;,'’\-–—−]"
            number = r"(?:[1-9][0-9]*|\(\s*[1-9][0-9]*\s*\))"
            pattern = rf"q\s*{number}(?:\s*{separator}\s*|\s+)"
        elif template.casefold() == "q:":
            pattern = r"q(?:\s*[:;,'’\-–—−]\s*|\s+(?=[^\W\d_]))"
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
        configured = storage.get_question_format() or DEFAULT_QUESTION_FORMAT
        self.question_format, _ = compile_question_format(configured)
        prefixes = tuple(dict.fromkeys(part.strip() for part in (configured + " | " + DEFAULT_QUESTION_FORMAT).split("|")))
        self.question_pattern = compile_question_format(" | ".join(prefixes), max_templates=12)[1]
        self.publish_preview = None
        self.publish_test = None
        self.target_group, self.target_title, self.saved_mode = storage.monitoring_target()
        self.skipped = self.sent = 0
        self.hosts = storage.hosts()
        self.context = storage.get_context()
        self.mode = "stopped"
        self.reply_group = None
        self.reply_enabled, self.emergency_stopped, self.authorized_groups = storage.reply_settings()
        self.validated_groups = set()
        self.generation = 0
        self.lock = asyncio.Lock()
        self.send_lock = asyncio.Lock()
        self.settings_lock = asyncio.Lock()
        self.resume_at = 0.0
        self.last_cleanup = 0.0
        self.started_at = time.monotonic()
        self.match_counts = Counter()
        self.match_latencies = deque(maxlen=100)

    async def set_monitoring(self, mode):
        self.emergency_stopped = mode == "off"
        self.reply_enabled = mode == "reply"
        self.activate("stopped" if mode == "off" else mode, self.target_group)
        self.saved_mode = mode
        async with self.settings_lock:
            await asyncio.to_thread(self.storage.save_monitoring_mode, self.target_group, self.saved_mode)

    def activate(self, mode, group=None):
        self.mode, self.reply_group = mode, group
        self.generation += 1

    def refresh_hosts(self):
        self.hosts = self.storage.hosts()
        self.generation += 1

    async def persist_reply_settings(self):
        # A concurrent import can hold SQLite's writer lock. Update runtime
        # permissions first and serialize durable snapshots off the event loop.
        async with self.settings_lock:
            await asyncio.to_thread(self.storage.save_reply_settings,
                                    self.reply_enabled, self.emergency_stopped)

    async def emergency_stop(self):
        self.activate("stopped")
        self.emergency_stopped = True
        await self.persist_reply_settings()

    async def configure_replies(self, enabled):
        self.reply_enabled = enabled
        if self.mode != "stopped" and not self.emergency_stopped:
            self.activate("multi" if enabled else "preview")
        else:
            self.generation += 1
        await self.persist_reply_settings()

    def replying_to(self, chat_id):
        return bool(self.hosts.get(chat_id)) and not self.emergency_stopped and (
            (self.mode == "reply" and self.reply_group == chat_id)
            or (self.mode == "multi" and self.reply_enabled
                and chat_id in self.broadcast_groups)
        )

    @property
    def broadcast_groups(self):
        return self.authorized_groups & self.validated_groups

    async def validate_reply_groups(self):
        client, generation = self.client, self.generation
        groups = sorted(self.authorized_groups)
        valid = set()

        async def validate(group):
            try:
                async with asyncio.timeout(5):
                    await client.get_permissions(group, "me")
                return group
            except Exception as exc:
                self.log.event("reply_group_unavailable", group_id=group, error_type=type(exc).__name__)
                return None

        for offset in range(0, len(groups), 4):
            if generation != self.generation or client is not self.client:
                return
            batch = await asyncio.gather(*(validate(group) for group in groups[offset:offset + 4]))
            valid.update(group for group in batch if group is not None)
        if client is self.client and generation == self.generation:
            self.validated_groups = valid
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
            and (self.mode not in {"reply", "test"} or self.reply_group == event.chat_id)
            and event.sender_id in self.hosts.get(event.chat_id, ())
            and -5 <= age <= self.max_age
        )

    async def handle(self, event):
        generation = self.generation
        if getattr(getattr(event, "sender", None), "bot", False):
            return
        if not self.allowed(event, generation):
            if self.mode != "stopped" and event.chat_id == self.target_group:
                self.skipped += 1
            return
        # Record non-question edits too, so they can invalidate a pending revision.
        text = event.raw_text or ""
        if "&" in text:
            text = unescape(text)
        prefix = self.question_pattern.match(text.replace("**", "").replace("__", ""))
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
                await asyncio.to_thread(self.storage.cleanup_messages, int(now) - max(86400, self.max_age + 60))
                self.last_cleanup = now
            if not await asyncio.to_thread(self.storage.record, *coordinates, int(now), fingerprint):
                self.skipped += 1
                self.log.event("duplicate", chat_id=event.chat_id, message_id=event.id)
                return
        if not prefix or not (question := prefix[1].strip()):
            self.skipped += 1
            return
        matcher = self.banks.matcher
        result = matcher.match(question, self.context)
        self.match_counts[result.method if result.answer is not None else "NO_ANSWER"] += 1
        self.match_latencies.append(result.elapsed_ns)
        bank_names, sources = provenance(matcher, result)
        self.log.event("match", chat_id=event.chat_id, message_id=event.id,
                       question=question if result.answer is None or self.mode == "test"
                       or os.environ.get("QUIZBOT_DIAGNOSTICS") == "1" else "[disabled]",
                       source_banks=", ".join(bank_names), sources=", ".join(sources),
                       method=result.method, reason=result.reason, elapsed_ms=result.elapsed_ns / 1e6,
                       score=result.score)
        if self.mode == "test":
            if self.publish_test and self.allowed(event, generation) and matcher is self.banks.matcher:
                await self.publish_test(diagnostic(
                    event.raw_text, result, bank_names, sources, normalized=normalize(question)), generation)
            return
        answer = reply_text(result.answer) if result.answer is not None else ""
        if not answer:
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
                if self.replying_to(event.chat_id):
                    destination = await event.get_input_chat()
                if matcher is not self.banks.matcher or not self.allowed(event, generation):
                    return
                async with self.lock:
                    if not await asyncio.to_thread(self.storage.reserve, *coordinates, fingerprint):
                        return
                if not self.allowed(event, generation) or matcher is not self.banks.matcher:
                    await asyncio.to_thread(self.storage.release, *coordinates, fingerprint)
                    return
                try:
                    if self.replying_to(event.chat_id):
                        await self.client.send_message(destination, answer, reply_to=event.id, parse_mode=None)
                        self.sent += 1
                    else:
                        preview = f"Group {event.chat_id} · {result.method}\n{question[:500]}\n\n{result.answer}"
                        await self.publish_preview(preview, generation)
                    return
                except FloodWaitError as exc:
                    self.resume_at = time.monotonic() + exc.seconds
                    await asyncio.to_thread(self.storage.release, *coordinates, fingerprint)
                    self.log.event("flood_wait", seconds=exc.seconds)
                except Exception as exc:
                    self.log.event("send_outcome_unknown", error_type=type(exc).__name__,
                                   chat_id=event.chat_id, message_id=event.id)
                    return
            if attempt == 0:
                await asyncio.sleep(0)
