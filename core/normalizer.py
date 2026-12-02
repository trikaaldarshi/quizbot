# Created by @shuklaji

import re
import unicodedata

LETTER = r"[^\W\d_]"
MARK = r"[\u0300-\u036f\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962-\u0963]"
WORD = rf"(?:{LETTER}{MARK}*)+"
TOKEN = re.compile(rf"{WORD}(?:'{WORD})*|\d+(?:[.,:/-]\d+)*|[%$€£₹+−-]", re.UNICODE)
DISTINCTIONS = {
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    "before", "after", "above", "below", "atleast", "atmost",
    "individual", "team", "leaderboard", "bot", "bots", "zero", "fee", "free", "each", "minimum", "maximum", "min", "max", "total",
    "per", "spot", "futures", "maker", "taker", "usdt", "usdc", "start",
    "end", "eligible", "ineligible", "bonus", "bonuses", "cash", "trading",
    "not", "no", "never", "without", "except", "non", "nahi", "nahin",
    "नहीं", "कम", "अधिक", "%", "$", "€", "£", "₹", "+", "−", "-",
}


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("’", "'")
    value = re.sub(r"(?<!\d)\.(?=\d)", "0.", value)
    value = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", value)
    return " ".join(TOKEN.findall(value))


def signature(words: list[str]) -> tuple[str, ...]:
    return tuple(word for word in words
                 if word in DISTINCTIONS or word[0].isdigit() or word.endswith("n't"))
