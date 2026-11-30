from __future__ import annotations

import re
from difflib import SequenceMatcher

from .model import Row

PARENS = re.compile(r"\([^)]*\)")
ONES = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
]
TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
SHORT_CHARS = 20
SHORT_FACTOR = 0.85


def speech(text: str) -> str:
    return PARENS.sub(" ", text)


def number_words(n: int) -> list[str]:
    if n < 20:
        return [ONES[n]]
    if n < 100:
        return [TENS[n // 10]] + ([ONES[n % 10]] if n % 10 else [])
    return [ONES[n // 100], "hundred"] + (number_words(n % 100) if n % 100 else [])


def norm(text: str) -> str:
    out: list[str] = []
    for tok in re.sub(r"[\W_]+", " ", text.lower()).split():
        out.extend(number_words(int(tok)) if tok.isdigit() and int(tok) < 1000 else [tok])
    return " ".join(out)


def row_pattern(row: Row, n: int = 10) -> str:
    return " ".join(norm(speech(row.text)).split()[-n:])


def similarity(pattern: str, stream: str) -> float:
    if not pattern or not stream:
        return 0.0
    tail = stream[-3 * len(pattern):]
    words = set(pattern.split())
    if len(words & set(tail.split())) / len(words) < 0.3:
        return 0.0
    best = 0.0
    for scale in (0.9, 1.0, 1.15):
        seg = stream[-max(1, int(len(pattern) * scale)):]
        best = max(best, SequenceMatcher(None, pattern, seg, autojunk=False).ratio())
    return best * (SHORT_FACTOR if len(pattern) < SHORT_CHARS else 1.0)
