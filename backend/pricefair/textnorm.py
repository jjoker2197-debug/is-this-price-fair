"""Text helpers that work the same in every script: Latin, Devanagari, Bengali, Tamil, Arabic,
Thai, Chinese and the rest.

- Digits in any script (०१२, ০১২, ٠١٢, ۰۱۲, ๐๑๒, full-width ０１２...) become 0-9.
- "Words" are runs of letters, combining marks and digits, so Indic vowel signs stay inside a word.
- Scripts written without spaces (Chinese, Japanese, Thai, Lao, Khmer, Burmese) are matched by
  substring instead of by whole word.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

# Arabic decimal and thousands separators.
_ARABIC_DECIMAL = "\u066b"
_ARABIC_THOUSANDS = "\u066c"

# Unicode ranges of scripts that do not put spaces between words.
_NO_SPACE_RANGES = (
    (0x0E00, 0x0E7F),   # Thai
    (0x0E80, 0x0EFF),   # Lao
    (0x1000, 0x109F),   # Myanmar
    (0x1780, 0x17FF),   # Khmer
    (0x3040, 0x30FF),   # Hiragana, Katakana
    (0x3400, 0x4DBF),   # CJK extension A
    (0x4E00, 0x9FFF),   # CJK unified ideographs
    (0xF900, 0xFAFF),   # CJK compatibility ideographs
    (0x20000, 0x2FA1F), # CJK extensions B-F
)


def to_ascii_digits(text: str) -> str:
    out = []
    for ch in text:
        if "0" <= ch <= "9":
            out.append(ch)
        elif ch.isdigit():
            d = unicodedata.decimal(ch, None)
            out.append(str(d) if d is not None else ch)
        elif ch == _ARABIC_DECIMAL:
            out.append(".")
        elif ch == _ARABIC_THOUSANDS:
            out.append(",")
        else:
            out.append(ch)
    return "".join(out)


def is_word_char(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LMN"


def is_no_space_char(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _NO_SPACE_RANGES)


def has_no_space_script(text: str) -> bool:
    return any(is_no_space_char(ch) for ch in text)


def norm(text: str) -> str:
    """Compatibility-normalise, case-fold and convert digits. Keeps punctuation."""
    return to_ascii_digits(unicodedata.normalize("NFKC", text)).casefold()


def words(text: str) -> list[str]:
    """Runs of letters, marks and digits. Input should already be normalised."""
    out, current = [], []
    for ch in text:
        if is_word_char(ch):
            current.append(ch)
        elif current:
            out.append("".join(current))
            current = []
    if current:
        out.append("".join(current))
    return out


@lru_cache(maxsize=4096)
def _prepared(term: str) -> tuple[str, tuple[str, ...], bool]:
    t = norm(term)
    raw_mode = has_no_space_script(t) or t[-1:] in (".", ":")
    return t, tuple(words(t)), raw_mode


def contains_term(text_norm: str, text_words: list[str], terms: tuple[str, ...], prefix: bool = False) -> bool:
    """True if any term appears in the text.

    Whole words by default, so 'tax' does not match 'taxi' and Hindi 'कर' does not match 'करना'.
    With prefix=True the last word of the term may be the start of a longer word
    ('diagnos' matches 'diagnosis'). Terms in no-space scripts, or ending in '.' or ':', match as
    plain substrings.
    """
    for term in terms:
        t, twords, raw_mode = _prepared(term)
        if raw_mode or not twords:
            if t and t in text_norm:
                return True
            continue
        n = len(twords)
        for i in range(len(text_words) - n + 1):
            window = text_words[i:i + n]
            if prefix:
                if window[:-1] == list(twords[:-1]) and window[-1].startswith(twords[-1]):
                    return True
            elif tuple(window) == twords:
                return True
    return False
