# Created by @shuklaji

import csv
import io

from core.validator import validate
from database.models import Entry

REQUIRED = {"question", "answer"}
OPTIONAL = {"category", "aliases", "keywords", "exclude", "source", "event_version"}


def parse_csv(data: bytes) -> list[Entry]:
    stream = io.StringIO(data.decode("utf-8-sig"), newline="")
    reader = csv.DictReader(stream, strict=True)
    fields = reader.fieldnames or []
    if (len(set(fields)) != len(fields) or not REQUIRED.issubset(fields)
            or set(fields) - REQUIRED - OPTIONAL):
        raise ValueError("CSV needs unique question and answer headers and supported optional headers")
    entries = []
    for row in reader:
        try:
            if None in row or None in row.values():
                raise ValueError("wrong number of columns")
            for key in row:
                if key not in REQUIRED:
                    row[key] = row[key].strip()
            for key in ("aliases", "keywords", "exclude"):
                row[key] = tuple(part.strip() for part in row.get(key, "").split("|") if part.strip())
            entries.append(validate(Entry(**row)))
        except ValueError as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    if not entries:
        raise ValueError("CSV contains no entries")
    return entries


def parse_manual(text: str) -> list[Entry]:
    entries = []
    question = answer = None
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if line[:2].casefold() == "q:" and (question is None or answer is not None):
            if question is not None:
                entries.append(validate(Entry(question, answer)))
            question, answer = line[2:].strip(), None
        elif line[:2].casefold() == "a:" and question is not None and answer is None:
            answer = line[2:].strip()
        else:
            raise ValueError(f"line {number}: expected a Q: line followed by an A: line")
    if question is None or answer is None:
        raise ValueError("expected at least one complete Q: and A: pair")
    entries.append(validate(Entry(question, answer)))
    return entries
