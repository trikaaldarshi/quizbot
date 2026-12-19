# Created by @shuklaji
"""Upload and deletion screens shared by the CSV and context banks."""
import asyncio
from pathlib import PurePath

from handlers.bulk_banks import (
    MAX_CONTEXT_BYTES, MAX_CSV_BYTES, MAX_FILES, Upload, delete_banks,
    import_files, list_banks, parse_upload, review_files,
)


class BankPanel:
    async def open_upload(self, kind):
        self.bank_kind = kind
        self.input_mode = f"upload_{kind}"
        self.back = "home"
        await self.upload_screen()

    async def upload_screen(self):
        files = self.upload_queues[self.bank_kind]
        body = f"Send up to {MAX_FILES} documents together or one at a time.\n"
        body += "\n".join(f"{i}. {file.name[:80]}{(' · ' + file.error) if file.error else ''}"
                          for i, file in enumerate(files, 1))
        actions = [f"unqueue:{i}" for i in range(len(files))]
        if files:
            actions.append("review_upload")
        await self.render("Upload CSV" if self.bank_kind == "csv" else "Upload Context",
                          body, (*actions, "cancel", "home"))

    async def receive_upload(self, message, document=None):
        kind = self.input_mode.removeprefix("upload_")
        queue = self.upload_queues[kind]
        document = document or message.document
        name = PurePath(document.file_name or "Unnamed file").name[:150]
        limit = MAX_CSV_BYTES if kind == "csv" else MAX_CONTEXT_BYTES
        suffix = ".csv" if kind == "csv" else ".json"
        if len(queue) >= MAX_FILES:
            await self.render("Upload queue full", "Review or remove a file before adding more.",
                              ("review_upload", "cancel"))
            return
        if not name.lower().endswith(suffix) or not 0 < (document.file_size or 0) <= limit:
            upload = Upload(name, "", (), f"Expected a nonempty {suffix} file within the size limit.")
        else:
            try:
                stream = await self.bot.download(document)
                upload = await asyncio.to_thread(parse_upload, kind, name, stream.getvalue())
            except Exception as exc:
                self.commands.log.event("upload_download_error", error_type=type(exc).__name__)
                upload = Upload(name, "", (), "Download failed. Remove and resend this file.")
        if self.authorized(message.chat, message.from_user):
            queue.append(upload)
            self.upload_review = None
            await self.upload_screen()

    async def bank_action(self, key):
        if key in {"csv", "upload_context"}:
            await self.open_upload("csv" if key == "csv" else "context")
        elif key.startswith("unqueue:"):
            del self.upload_queues[self.bank_kind][int(key.partition(":")[2])]
            self.upload_review = None
            await self.open_upload(self.bank_kind)
        elif key == "review_upload":
            kind = self.bank_kind
            reviews = await asyncio.to_thread(review_files, self.commands.banks, kind,
                                              tuple(self.upload_queues[kind]))
            self.upload_review = (kind, reviews)
            self.input_mode = None
            lines = []
            for i, item in enumerate(reviews, 1):
                detail = item.error or (
                    f"{item.questions} questions, {item.aliases} aliases, {item.duplicates} duplicate questions, "
                    f"{item.conflicts} answer conflicts" if kind == "csv" else
                    f"{item.questions} facts, {item.verified} verified, {item.questions-item.verified} unverified")
                lines.append(f"{i}. {item.file.name[:80]} · {detail}")
            actions = [f"unqueue:{i}" for i in range(len(reviews))]
            if any(not item.error for item in reviews):
                actions.append("import_upload")
            actions.extend(["csv" if kind == "csv" else "upload_context", "cancel"])
            await self.render("Review Files", "\n".join(lines), tuple(actions))
        elif key == "import_upload":
            if self.upload_review is None:
                raise ValueError("Review the files first.")
            kind, reviews = self.upload_review
            self.upload_review = None
            results = await asyncio.to_thread(import_files, self.commands.banks, kind, reviews, self.operator_allowed)
            self.upload_queues[kind].clear()
            skipped = [f"{item.file.name}: skipped · {item.error}" for item in reviews if item.error]
            await self.render("Import Results", "\n".join([*results, *skipped]) or "No files imported.", ("home",))
        elif key in {"delete_csv", "delete_context"}:
            self.bank_kind = key.removeprefix("delete_")
            self.bank_page = 0
            self.bank_selection.clear()
            await self.deletion_screen()
        elif key.startswith("mark_bank:"):
            self.bank_selection ^= {int(key.split(":")[1])}
            await self.deletion_screen()
        elif key in {"bank_prev", "bank_next"}:
            self.bank_page += -1 if key == "bank_prev" else 1
            await self.deletion_screen()
        elif key in {"delete_selected", "delete_all"}:
            await self.confirm_deletion(all_banks=key == "delete_all")
        elif key == "commit_delete":
            if self.bank_deletion is None:
                raise ValueError("Select banks first.")
            kind, identifiers = self.bank_deletion
            self.bank_deletion = None
            count = await asyncio.to_thread(delete_banks, self.commands.banks, kind,
                                            identifiers, self.operator_allowed)
            self.bank_selection.clear()
            await self.deletion_screen(f"Deleted {count} bank(s).\n\n")
        else:
            return False
        return True

    def operator_allowed(self):
        return self.has_access is None or self.has_access(self.owner)

    async def deletion_screen(self, notice=""):
        kind = self.bank_kind
        self.input_mode = None
        rows = await asyncio.to_thread(list_banks, self.commands.banks, kind)
        self.bank_selection.intersection_update(row[0] for row in rows)
        self.bank_page = min(max(0, self.bank_page), max(0, (len(rows)-1)//8))
        start = self.bank_page * 8
        lines, actions = [], []
        for number, (identifier, name, count, verified, date) in enumerate(rows[start:start+8], start+1):
            selected = identifier in self.bank_selection
            detail = f"{count} questions" if kind == "csv" else f"ID {identifier} · {count} facts · {verified} verified"
            lines.append(f"{number}. {name[:100]} · {detail} · {date}")
            actions.append(f"mark_bank:{identifier}:{'✓ ' if selected else ''}{number}")
        if start:
            actions.append("bank_prev")
        if start+8 < len(rows):
            actions.append("bank_next")
        if self.bank_selection:
            actions.append("delete_selected")
        if rows:
            actions.append("delete_all")
        await self.render(f"{kind.upper() if kind == 'csv' else 'Context'} Banks",
                          notice + ("\n".join(lines) or "No imported banks."),
                          (*actions, "home"))

    async def confirm_deletion(self, all_banks=False):
        rows = await asyncio.to_thread(list_banks, self.commands.banks, self.bank_kind)
        selected = [(identifier, name) for identifier, name, *_ in rows
                    if all_banks or identifier in self.bank_selection]
        if not selected:
            raise ValueError("No banks selected.")
        self.bank_deletion = (self.bank_kind, tuple(identifier for identifier, _ in selected))
        names = "\n".join(name[:90] for _, name in selected[:30])
        if len(selected) > 30:
            names += f"\n… and {len(selected)-30} more"
        self.back = f"delete_{self.bank_kind}"
        await self.render("Confirm Delete All" if all_banks else "Confirm Deletion",
                          f"Delete {len(selected)} bank(s)?\n{names}",
                          ("commit_delete", "cancel", "home"))
