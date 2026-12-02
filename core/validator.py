# Created by @shuklaji

from database.models import Entry
from core.normalizer import normalize


def validate(entry: Entry) -> Entry:
    if not normalize(entry.question) or not entry.answer.strip():
        raise ValueError("question and answer are required")
    if len(entry.answer) > 4096:
        raise ValueError("answer exceeds Telegram's text limit")
    for value in (*entry.aliases, *entry.keywords, *entry.exclude):
        if not normalize(value):
            raise ValueError("alias, keyword, or exclusion has no searchable text")
    return entry
