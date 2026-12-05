# Created by @shuklaji

import re
from html import unescape
import unicodedata
from decimal import Decimal

LETTER = r"[^\W\d_]"
MARK = r"[\u0300-\u036f\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962-\u0963]"
WORD = rf"(?:{LETTER}{MARK}*)+"
TOKEN = re.compile(rf"{WORD}(?:'{WORD})*|\d+(?:[.,:/-]\d+)*(?:st|nd|rd|th)?|[%$€£₹+−<>=-]", re.UNICODE)
DISTINCTIONS = {
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    "<", ">", "=", "hours", "days", "weeks", "months", "south", "north", "asia", "africa", "where", "when", "before", "after", "above", "below", "atleast", "atmost",
    "individual", "team", "leaderboard", "bot", "bots", "zero", "fee", "free", "each", "minimum", "maximum", "min", "max", "total",
    "swap", "lightweight", "middleweight", "heavyweight", "squad",
    "per", "spot", "futures", "maker", "taker", "usdt", "usdc", "start",
    "end", "eligible", "ineligible", "bonus", "bonuses", "cash", "trading",
    "not", "no", "never", "without", "except", "non", "nahi", "nahin",
    "नहीं", "कम", "अधिक", "%", "$", "€", "£", "₹", "+", "−", "-",
}


def expand_number(match):
    value = Decimal(match[1]) * (1000 if match[2] == "k" else 1000000)
    return format(value, "f").split(".")[0] if value == value.to_integral() else format(value, "f")


QUESTION_PREFIX = re.compile(r"^\s*q\s*(?:[1-9][0-9]*|\(\s*[1-9][0-9]*\s*\))\s*[:.),;\-–—−'’]\s*", re.I)


def clean_question(value):
    value = unescape(value) if "&" in value else value
    return QUESTION_PREFIX.sub("", value.replace("**", "").replace("__", "")).strip()


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("’", "'")
    value = re.sub(r"\bwhat['’]s\b", "what is", value)
    value = re.sub(r"\bat least\b", "minimum", value)
    value = re.sub(r"\bat most\b", "maximum", value)
    value = re.sub(r"[‐‑‒–—−]", "-", value)
    value = re.sub(r"\b(\d+(?:\.\d+)?)([km])\b", expand_number, value)
    value = re.sub(r"(?<!\d)\.(?=\d)", "0.", value)
    value = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", value)
    return " ".join(TOKEN.findall(value))


def signature(words: list[str]) -> tuple[str, ...]:
    return tuple(word for word in words
                 if word in DISTINCTIONS or word[0].isdigit() or word.endswith("n't"))
