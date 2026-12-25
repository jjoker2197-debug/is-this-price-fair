"""Find money amounts in OCR text: Indian, US/UK and European number formats, digits in any script."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from .textnorm import to_ascii_digits

# A number token: digit groups separated by comma, dot or no-break space, with an optional
# 1-2 digit decimal part. Examples:
#   1,25,000.50 (India)  125,000.50 (US/UK)  125.000,50 (much of Europe)  650  650.00
# A plain space is NOT a group separator: on bills "1 650.00" is usually quantity 1, price 650.
_AMOUNT = re.compile(
    r"(?<![\w.,\-/])"
    r"(\d{1,3}(?:[,.\u00a0]\d{2,3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    r"(?![\w])"
)

# Currency symbols are stripped anywhere. Currency words and codes are stripped only when they are
# not part of a longer word ("Rs650" and "650 Rs" yes, "hrs" no).
_CURRENCY_SYMBOLS = re.compile(
    r"(R\$|US\$|S/\.?|[₹$€£₦₱¥₩₫฿₺₽₴₸₲₵₡₭₮₪৳₨﷼元円圆圓块원])"
)
_CURRENCY_WORDS = (
    "rs", "inr", "usd", "eur", "gbp", "ngn", "kes", "ugx", "tzs", "rwf", "etb", "ghs", "zar", "egp",
    "xof", "xaf", "idr", "php", "myr", "thb", "vnd", "pkr", "bdt", "npr", "lkr", "mmk", "khr",
    "cny", "rmb", "jpy", "krw", "brl", "mxn", "clp", "ars", "uah", "kzt",
    "sar", "aed", "qar", "kwd", "omr", "bhd", "jod", "iqd", "irr", "afn", "ils",
    "rs.", "inr.", "ksh", "ksh.", "tsh", "ush", "rp", "rp.", "rm", "tk", "tk.", "kr", "zł", "lei", "đ", "dh", "dhs",
    "रु", "रू", "रुपये", "रुपए", "रुपया", "টাকা", "টা", "ரூ", "ரூபாய்", "రూ", "ರೂ", "രൂ", "રૂ", "ਰੁ",
    "روپے", "روپیہ", "ریال", "ريال", "درهم", "دينار", "جنيه", "ج.م", "د.إ", "ر.س", "تومان", "افغانی",
    "บาท", "руб", "руб.", "грн", "тг", "сум", "ብር", "shilingi", "naira", "cedi", "peso", "pesos", "reais",
)
_LETTER = r"[^\W\d_]"
_CURRENCY_WORD_RE = re.compile(
    rf"(?<!{_LETTER})(?:" + "|".join(re.escape(w) for w in sorted(_CURRENCY_WORDS, key=len, reverse=True))
    + rf")(?!{_LETTER})",
    re.IGNORECASE,
)


# Codes that are also words on bills ("Pen 10", "Balm rub 90"): money only when they touch the number ("PEN25").
_CODE_OR_WORD_RE = re.compile(rf"(?<!{_LETTER})(?:pen|try|rub|mad|cop)(?=\d)|(?<=\d)(?:pen|try|rub|mad|cop)(?!{_LETTER})", re.IGNORECASE)


def strip_currency(text: str) -> str:
    return _CODE_OR_WORD_RE.sub(" ", _CURRENCY_WORD_RE.sub(" ", _CURRENCY_SYMBOLS.sub(" ", text)))


def parse_amount(token: str, decimal_sep: str = ".") -> Decimal | None:
    """Turn one matched token into a Decimal, given the region's decimal separator ('.' or ',')."""
    if decimal_sep not in (".", ","):
        raise ValueError("decimal_sep must be '.' or ','")
    t = token.replace("\u00a0", " ").replace(" ", "")
    group_sep = "," if decimal_sep == "." else "."
    # A single separator followed by exactly 3 digits is a thousands group ("1.250" in Europe = 1250),
    # but followed by 1-2 digits it is a decimal mark even if it is the "wrong" one for the region.
    if t.count(group_sep) == 1 and t.count(decimal_sep) == 0:
        tail = t.split(group_sep)[1]
        if len(tail) in (1, 2):
            t = t.replace(group_sep, decimal_sep)
    t = t.replace(group_sep, "")
    if decimal_sep == ",":
        t = t.replace(",", ".")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def amounts_in_text(text: str, decimal_sep: str = ".") -> list[Decimal]:
    """All amounts in a line of text, left to right."""
    cleaned = strip_currency(to_ascii_digits(text))
    out: list[Decimal] = []
    for token in _AMOUNT.findall(cleaned):
        value = parse_amount(token, decimal_sep)
        if value is not None:
            out.append(value)
    return out


def to_minor(value: Decimal) -> int:
    """Money is stored as integer minor units (paise, cents). 650.00 -> 65000."""
    return int((value * 100).quantize(Decimal("1")))
