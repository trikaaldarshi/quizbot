# Created by @shuklaji

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Entry:
    question: str
    answer: str
    category: str = ""
    aliases: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    source: str = ""
    event_version: str = ""
