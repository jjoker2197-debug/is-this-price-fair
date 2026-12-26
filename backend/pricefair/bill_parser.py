"""Turn OCR rows of a bill into structured lines, taxes, discounts and the stated total.

The phone reads the photo (ML Kit) and groups text into rows, left to right. Each row arrives
here as one string, for example "1. Brk shoe frnt  1  650.00". This module needs no AI: rules
handle most printed bills, and rows they cannot handle are marked for review or a cloud model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from .amounts import amounts_in_text, strip_currency, to_minor
from .textnorm import contains_term, norm, to_ascii_digits, words

# Keywords in many languages. Add a language by adding its words here; matching handles any script.
# Order matters in parse_rows: subtotal, then total, then tax, then discount.
TOTAL_WORDS = (
    # English
    "grand total", "net total", "net amount", "amount payable", "total amount", "total payable",
    "balance due", "amount due", "total",
    # South Asia
    "kul", "jumla", "कुल", "कुल राशि", "कुल योग", "योग", "देय राशि", "एकूण",
    "মোট", "সর্বমোট", "মোট টাকা", "மொத்தம்", "மொத்த தொகை", "మొత్తం", "ಒಟ್ಟು", "ആകെ", "മൊത്തം",
    "કુલ", "કુલ રકમ", "ਕੁੱਲ", "ਜੋੜ", "ମୋଟ", "එකතුව", "کل", "کل رقم", "ٹوٹل", "जम्मा",
    # Middle East, Africa
    "المجموع", "الإجمالي", "الاجمالي", "المبلغ الإجمالي", "الصافي", "جمع کل", "مبلغ کل", "סה\"כ",
    "jumla kuu", "jimilla", "àpapọ̀", "apapo", "ጠቅላላ", "ድምር", "wadarta",
    # South-East and East Asia
    "jumlah", "total bayar", "jumlah total", "kabuuan", "tổng cộng", "tổng tiền", "tổng",
    "รวมทั้งสิ้น", "ยอดรวม", "รวม", "合计", "总计", "總計", "合計", "总额", "應付", "应付", "お会計",
    "합계", "총액", "총계", "សរុប", "စုစုပေါင်း",
    # Europe, Americas
    "importe total", "total a pagar", "valor total", "montant total", "net à payer", "total ttc",
    "gesamt", "summe", "gesamtbetrag", "endbetrag", "totale", "importo totale", "итого", "всего",
    "сумма к оплате", "разом", "всього", "усього", "razem", "do zapłaty", "toplam", "genel toplam",
    "σύνολο", "totaal",
)
SUBTOTAL_WORDS = (
    "subtotal", "sub total", "sub-total", "taxable value", "taxable amount",
    "उप योग", "उप-योग", "उपकुल", "उपएकूण", "উপমোট", "துணை மொத்தம்", "ఉప మొత్తం", "ಉಪ ಮೊತ್ತ",
    "المجموع الفرعي", "جمع جزء", "ذیلی کل", "base imponible", "sous-total", "sous total", "total ht",
    "zwischensumme", "subtotale", "imponibile", "подытог", "промежуточный итог", "проміжний підсумок",
    "suma częściowa", "ara toplam", "tạm tính", "小计", "小計", "소계", "ยอดก่อนภาษี",
)
TAX_WORDS = (
    "cgst", "sgst", "igst", "utgst", "gst", "vat", "tax", "sales tax", "hst", "pst", "cess",
    "iva", "igv", "itbis", "ppn", "icms", "iss", "tva", "mwst", "ust", "kdv", "ндс", "пдв",
    "कर", "टैक्स", "जीएसटी", "কর", "ভ্যাট", "জিএসটি", "வரி", "ஜிஎஸ்டி", "పన్ను", "ತೆರಿಗೆ", "നികുതി",
    "કર", "ਟੈਕਸ", "ٹیکس", "ضريبة", "الضريبة", "ضريبة القيمة المضافة", "مالیات", "מע\"מ",
    "kodi", "haraji", "ታክስ", "ቫት", "pajak", "buwis", "thuế", "ภาษี", "税", "稅", "税额", "消費税",
    "세금", "부가세", "impuesto", "imposto", "taxe", "steuer", "налог", "податок", "podatek", "vergi",
)
DISCOUNT_WORDS = (
    "discount", "disc.", "less:", "rebate", "descuento", "desconto", "diskon", "potongan", "remise",
    "rabatt", "sconto", "скидка", "знижка", "rabat", "indirim", "giảm giá", "chiết khấu", "ส่วนลด",
    "折扣", "优惠", "優惠", "割引", "할인", "छूट", "डिस्काउंट", "ছাড়", "தள்ளுபடி", "రాయితీ",
    "ರಿಯಾಯಿತಿ", "കിഴിവ്", "છૂટ", "ਛੋਟ", "رعایت", "خصم", "تخفیف", "הנחה", "punguzo", "ragi", "ቅናሽ",
    "diskwento",
)
LABOUR_WORDS = (
    "labour", "labor", "service charge", "fitting", "mazdoori", "majdoori", "workmanship",
    "installation", "repair charge", "mano de obra", "mão de obra", "main d'oeuvre", "main d’œuvre",
    "arbeitslohn", "arbeitszeit", "manodopera", "работ", "робот", "robocizna", "işçilik",
    "मजदूरी", "मज़दूरी", "लेबर", "कारीगरी", "मजुरी", "মজুরি", "கூலி", "కూలీ", "ಕೂಲಿ", "കൂലി",
    "મજૂરી", "ਮਜ਼ਦੂਰੀ", "مزدوری", "أجرة", "اجرة", "مصنعية", "دستمزد", "ufundi", "gharama ya kazi",
    "upah", "ongkos kerja", "jasa", "tiền công", "công thợ", "ค่าแรง", "工时", "工時", "人工", "工賃", "공임",
)
FEE_WORDS = (
    "visit", "inspection", "diagnos", "call out", "callout", "towing", "pick up", "pickup",
    "visita", "diagnóst", "revisión", "grúa", "guincho", "reboque", "déplacement", "remorquage",
    "anfahrt", "abschlepp", "диагност", "выезд", "эвакуатор", "keşif", "arıza tespit",
    "विजिट", "विज़िट", "जांच", "जाँच", "निरीक्षण", "পরিদর্শন", "ஆய்வு", "తనిఖీ", "ತಪಾಸಣೆ", "പരിശോധന",
    "كشف", "زيارة", "فحص", "بازدید", "ukaguzi", "kunjungan", "pengecekan", "derek", "inspeksyon",
    "kiểm tra", "ค่าตรวจ", "ค่าเดินทาง", "检测", "檢測", "上门", "上門", "拖车", "出張", "출장",
)
CONSUMABLE_WORDS = (
    "misc", "consumable", "sundries", "shop supplies", "sundry", "varios", "insumos", "consumibles",
    "diversos", "divers", "fournitures", "verbrauchsmaterial", "kleinteile", "sonstiges", "расходн",
    "прочее", "sarf", "विविध", "फुटकर", "অন্যান্য", "இதர", "ఇతర", "ಇತರ", "മറ്റുള്ളവ", "متفرقات",
    "مستهلكات", "متفرقہ", "lain-lain", "bahan habis", "vật tư", "linh tinh", "เบ็ดเตล็ด", "杂项",
    "雜項", "耗材", "雑費", "소모품", "vifaa vidogo",
)

_ROOMS = re.compile(r"(\d)\s*(bhk|rk|inch)(?:es)?\b", re.IGNORECASE)  # part of the name: "2 BHK", "55 inch"
# A model, size or class number, and a tyre size: "iPhone 15", "class 10", "100/90-17". Never a quantity.
_MODEL = re.compile(r"\b(?:iphone|(?:redmi|galaxy|infinix)\s+note|galaxy|pixel|redmi|realme|oneplus|nord|poco|moto|vivo|oppo|"
                    r"playstation|ps|xbox|windows|class|grade|standard|std|size|type)\s+\d{1,3}[a-z+]?(?=\s.*\d)"
                    r"|\b\d{2,3}/\d{2}\s*-?\s*r?\d{2}\b(?=\s.*\d)", re.IGNORECASE)
# The part of _MODEL that is a product's own name; "size 42" and "class 10" are not.
_SERIES = re.compile(r"\b(?:iphone|(?:redmi|galaxy|infinix)\s+note|galaxy|pixel|redmi|realme|oneplus|nord|poco|moto|vivo|oppo|"
                     r"playstation|ps|xbox|windows)\s+\d{1,3}[a-z+]?(?=\s.*\d)", re.IGNORECASE)
_SERIAL = re.compile(r"^\s*\d{1,3}\s*[.)\-:]\s*|^\s*\d{1,3}\s+(?=[^\d\s])")
_PERCENT = re.compile(r"\d+(?:[.,]\d+)?\s*%")
_AMOUNT_TOKEN = re.compile(r"(?<![\w.,\-/])\d[\d,.\u00a0]*(?![\w])")
_SPACES = re.compile(r"\s+")

# How much is in the pack: "Atta 5kg", "Milk 500 ml". Turned into kilograms or litres.
_SIZE = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(kgs?|kilos?|gms?|g|grams?|gr|ltrs?|lts?|l|litres?|liters?|ml|lbs?|oz|gallons?|gal)"
                   r"(?![^\W\d_])", re.IGNORECASE)
_SIZE_IN = {"g": 0.001, "ml": 0.001, "kg": 1.0, "l": 1.0, "lb": 0.4536, "oz": 0.02835, "gal": 3.785}
# How many of something is charged: "2 nights", "245 units", "15 km". The matched item decides if it counts.
_SPAN = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(kwh|units?|kms?|kilomet(?:re|er)s?|hrs?|hours?|nights?|days?|persons?|pax|"
                   r"people|guests?|months?|sq\.?\s?ft|sqft|sft|square feet|cft|cu\.?\s?ft)(?![^\W\d_])", re.IGNORECASE)
_COUNT = re.compile(r"(?<![\w.,])(\d{1,3})\s*(?:x|×|nos?\.?|pcs?\.?|pieces?|plates?|qty)(?![^\W\d_])", re.IGNORECASE)
_LEAD = re.compile(r"^\s*(\d{1,3})(\s*[.):\-]\s*|\s*[x×]\s+|\s+)(?=[^\d\s])", re.IGNORECASE)

# Rows every bill carries that are not something you pay for.
_NOT_ITEMS = re.compile(
    r"(?:^|\b)(?:invoice|receipt|bill|order|token|kot|table|room|ticket|ref(?:erence)?|txn|transaction|trans|customer|consumer|"
    r"account|a/c|policy|vehicle|reg|serial|batch|meter|job ?card|estimate|quotation|quote|po|so|pnr|awb|check|chk|store|till|pos|"
    r"terminal|auth|approval|uhid|patient)\s*(?:no|num|number|id|#|code)\b"
    r"|^\s*(?:invoice|bill|receipt|token|table|order|kot|chk|check|tbl)\s*[#:.\-]?\s*[a-z]{0,4}[\-/]?\d+\s*$"
    r"|^\s*(?:date|time|dt|dated|printed|due date|bill date|invoice date|check[ -]?in|check[ -]?out|valid (?:till|upto|until)|expiry|exp|dob|age)\b(?!\s*fee)"
    r"|\b(?:gstin?|gst no|fssai|cin|vat no|vat reg|tin|pan no|hsn|sac|abn|ein|licen[cs]e no|lic no|dl no)\s*[:#.\-]?\s*(?:no\.?)?\s*[:#]?\s*[0-9a-z]*\d[0-9a-z]{5,}"
    r"|\b(?:ph|phone|tel|telephone|mob|mobile|contact|call|whatsapp|fax|helpline|customer care|toll free)\b[^a-z]{0,12}\+?\d[\d\s\-]{6,}"
    r"|^\s*(?:cash|card|upi|gpay|phonepe|paytm|visa|mastercard|amex|debit card|credit card|tendered|cash tendered|amount tendered|"
    r"amount paid|paid|paid amount|received|change|change due|cash back|balance|refund|round(?:ed|ing)?[ -]?off|rounding|rounded|"
    r"you saved|savings?|total savings?|loyalty points?|points|total (?:qty|quantity|items?|pcs)|no\.? of items|items? count|"
    r"cashier|server|operator|counter|covers|guests?|pax|previous (?:reading|balance)|current reading|opening reading|closing reading|"
    r"km reading|odometer|sanctioned load|mrp|rate|qty|thank(?:s| you).*)\b[\s:.\-]*[^a-z]*$"
    r"|(?:www\.|https?:|@\w+\.|\.com\b)"
    r"|\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}\b\s*(?:\d{1,2}:\d{2}.*)?$"
    r"|\b\d{1,2}[ \-](?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ \-,]+\d{2,4}\b"
    r"|\b(?:pin|pincode|zip)\s*[:\-]?\s*\d{5,6}\b|^\s*\d{1,2}:\d{2}(?::\d{2})?\s*(?:am|pm)?\s*$",
    re.IGNORECASE)
_LONG_NUMBER = re.compile(r"(?<![\d.,])\d{8,}(?![\d.,])")  # phone, card, tax and order numbers, never a price


@dataclass
class ParsedLine:
    raw_text: str
    description: str
    qty: Decimal
    unit_price_minor: int
    line_total_minor: int
    line_kind: str  # part | labour | fee | consumable
    math_ok: bool = True
    size: float | None = None               # kilograms or litres in one pack, when the bill says
    span: tuple[float, str] | None = None   # ("2 nights") -> (2, "night"): used if the item is priced that way


@dataclass
class ParsedBill:
    lines: list[ParsedLine] = field(default_factory=list)
    tax_minor: int = 0
    discount_minor: int = 0
    subtotal_minor: int | None = None
    stated_total_minor: int | None = None
    skipped_rows: list[str] = field(default_factory=list)

    @property
    def lines_total_minor(self) -> int:
        return sum(line.line_total_minor for line in self.lines)

    @property
    def computed_total_minor(self) -> int:
        return self.lines_total_minor + self.tax_minor - self.discount_minor


def _has_any(text: str, words_: tuple[str, ...]) -> bool:
    """A keyword, or the start of a longer word ('misc' matches 'miscellaneous')."""
    t = norm(text)
    return contains_term(t, words(t), words_, prefix=True)


def _has_word(text: str, words_: tuple[str, ...]) -> bool:
    """Whole-word match in any script: 'tax' does not match 'taxi', 'कर' does not match 'करना'."""
    t = norm(text)
    return contains_term(t, words(t), words_)


def classify_kind(text: str) -> str:
    t = text
    if _has_any(t, CONSUMABLE_WORDS):
        return "consumable"
    if _has_any(t, LABOUR_WORDS):
        return "labour"
    if _has_any(t, FEE_WORDS):
        return "fee"
    return "part"


def _to_float(text: str) -> float:
    return float(text.replace(",", "."))


def read_size(text: str) -> float | None:
    m = _SIZE.search(text)
    if not m:
        return None
    unit = m.group(2).lower().rstrip("s")
    key = ("kg" if unit.startswith("k") else "gal" if unit.startswith("gal") else "g" if unit.startswith("g") else
           "ml" if unit == "ml" else "lb" if unit == "lb" else "oz" if unit == "oz" else "l")
    size = _to_float(m.group(1)) * _SIZE_IN[key]
    return size if 0 < size <= 2000 else None


def read_span(text: str) -> tuple[float, str] | None:
    m = _SPAN.search(text)
    if not m:
        return None
    u = m.group(2).lower()
    unit = ("kwh" if u.startswith(("kwh", "unit")) else "km" if u.startswith("k") else "hour" if u.startswith("h") else
            "night" if u.startswith("n") else "day" if u.startswith("d") else "month" if u.startswith("m") else
            "cubic_ft" if u.startswith("c") else "sq_ft" if u.startswith("s") else "person")
    n = _to_float(m.group(1))
    return (n, unit) if n > 0 else None


def is_not_item(row: str) -> bool:
    return bool(_NOT_ITEMS.search(row) or _LONG_NUMBER.search(row))


def _serial_numbers(rows: list[str]) -> bool:
    """True when the numbers that start the rows count up (1, 2, 3...), so they number the lines. On many
    restaurant and shop bills they are quantities instead ("2 Masala Dosa 180")."""
    leads = [(int(m.group(1)), m.group(2)) for r in rows if (m := _LEAD.match(r))]
    if any("x" in mark.lower() or "×" in mark for _, mark in leads):
        return False
    if any(mark.strip() for _, mark in leads):
        return True
    numbers = [n for n, _ in leads]
    if len(numbers) < 2:
        return True
    # A photo can start halfway down a numbered list, but two or three such rows are more likely quantities.
    return (numbers[0] == 1 or len(numbers) >= 4) and all(b == a + 1 for a, b in zip(numbers, numbers[1:]))


def _strip_serial(row: str) -> str:
    """Without the line number, but "2 hrs labour" and "5 kg rice" keep theirs."""
    return row if _SPAN.match(row.strip()) or _SIZE.match(row.strip()) else _SERIAL.sub("", row, count=1)


def _clean_description(row: str) -> str:
    models: list[str] = []  # "iPhone 15" keeps its number: it is another product than an iPhone 16

    def keep(m: re.Match[str]) -> str:
        models.append(m.group(0))
        return chr(0xE000 + len(models) - 1)
    text = _SERIES.sub(keep, _strip_serial(row))
    text = _COUNT.sub(" ", _SPAN.sub(" ", _SIZE.sub(" ", text)))
    text = strip_currency(text)
    text = _PERCENT.sub(" ", text)
    text = _AMOUNT_TOKEN.sub(" ", text)
    text = re.sub(r"[|:*_=]+", " ", text)
    text = re.sub("[\ue000-\ue0ff]", lambda m: models[ord(m.group(0)) - 0xE000], text)
    return _SPACES.sub(" ", text).strip(" -.,")


def _close(a: Decimal, b: Decimal, tolerance: Decimal = Decimal("0.01")) -> bool:
    """Within 1% (or 1 minor unit) of each other."""
    if a == b:
        return True
    biggest = max(abs(a), abs(b))
    return abs(a - b) <= max(Decimal("0.01"), biggest * tolerance)


def _split_quantities(amounts: list[Decimal]) -> tuple[Decimal, Decimal, Decimal, bool]:
    """Decide which amounts are quantity, unit price and line total. Returns (qty, unit, total, math_ok)."""
    total = amounts[-1]
    if len(amounts) == 1:
        return Decimal(1), total, total, True
    if len(amounts) >= 3:
        qty, unit = amounts[-3], amounts[-2]
        if _close(qty * unit, total):
            return qty, unit, total, True
        # The third-last number may be a code or serial; fall back to the last two.
    a = amounts[-2]
    # (qty, total): a small whole number in front of the total
    if a == a.to_integral_value() and 0 < a <= 100 and a != total:
        unit = (total / a).quantize(Decimal("0.01"))
        return a, unit, total, _close(a * unit, total)
    # (unit, total): total is a whole multiple of the unit price
    if a > 0:
        ratio = total / a
        if ratio == ratio.to_integral_value() and 0 < ratio <= 1000:
            return ratio, a, total, True
    return Decimal(1), total, total, False


def _last_two_are_apart(row: str) -> bool:
    """True when a word stands between the last two numbers: in "iPhone 15 Black 61000", 15 is part of the name."""
    m = re.search(r"\d([^\d]*)\d[\d.,\u00a0]*[^\d]*$", strip_currency(row))
    between = re.sub(r"\b(?:x|nos?|pcs?|rs|at|qty|each|only|per|hrs?|kg|g|ml|ltr|l)\b", " ", m.group(1), flags=re.IGNORECASE) if m else ""
    return bool(re.search(r"[^\W\d_]{2,}", between))


def parse_rows(rows: list[str], decimal_sep: str = ".") -> ParsedBill:
    bill = ParsedBill()
    numbered = _serial_numbers([to_ascii_digits(r) for r in rows if not is_not_item(r)])
    for row in rows:
        original = row.strip()
        if not original:
            continue
        raw = _ROOMS.sub(lambda m: m.group(1) + (m.group(2).upper() if len(m.group(2)) < 4 else "inch"), to_ascii_digits(original))
        if is_not_item(raw):
            bill.skipped_rows.append(original)
            continue
        lead = None if numbered or _strip_serial(raw) == raw else _LEAD.match(raw)
        body = _MODEL.sub(" ", _PERCENT.sub(" ", _strip_serial(raw)))
        size, span, count = read_size(body), read_span(body), _COUNT.search(body)
        amounts = amounts_in_text(_SPAN.sub(" ", _SIZE.sub(" ", _COUNT.sub(" ", body))), decimal_sep)
        if not amounts:  # the only number carries a unit ("Taxi 300 km"): better a doubtful price than none
            amounts, size, span, count = amounts_in_text(body, decimal_sep), None, None, None
        if not amounts:
            bill.skipped_rows.append(original)
            continue
        value = to_minor(amounts[-1])
        if _has_word(raw, SUBTOTAL_WORDS):
            bill.subtotal_minor = value
            continue
        if _has_word(raw, TOTAL_WORDS):
            # The largest total-like row wins (grand total after tax).
            if bill.stated_total_minor is None or value >= bill.stated_total_minor:
                bill.stated_total_minor = value
            continue
        if _has_word(raw, TAX_WORDS):
            bill.tax_minor += value
            continue
        if _has_any(raw, DISCOUNT_WORDS):
            bill.discount_minor += abs(value)
            continue
        description = _clean_description(raw)
        if not description:
            bill.skipped_rows.append(original)
            continue
        if len(amounts) == 2 and amounts[0] < amounts[1] and _last_two_are_apart(raw):
            amounts = amounts[-1:]  # the first number belongs to the name
        if len(amounts) > 1 and amounts[-2] > amounts[-1]:
            amounts = amounts[-1:]  # a code, a strength (650) or a list price, not a quantity
        many = Decimal(lead.group(1)) if lead else Decimal(count.group(1)) if count else None
        per = Decimal(str(size)) if size else Decimal(str(span[0])) if span else None
        if many and many > 0 and len(amounts) <= 2:
            total = amounts[-1]
            unit = (total / many).quantize(Decimal("0.01"))
            qty, math_ok = many, len(amounts) == 1 or _close(amounts[0] * many, total)
        elif per and len(amounts) == 2 and _close(amounts[0] * per, total := amounts[1]) and per != 1:
            # "Tomato 2 kg 40 80": 40 is the price of one kilogram
            qty, unit, math_ok, size, span = per, amounts[0], True, (1.0 if size else None), None
        else:
            qty, unit, total, math_ok = _split_quantities(amounts)
        bill.lines.append(
            ParsedLine(
                raw_text=original,
                description=description,
                qty=qty,
                unit_price_minor=to_minor(unit),
                line_total_minor=to_minor(total),
                line_kind=classify_kind(description),
                math_ok=math_ok,
                size=size,
                span=span,
            )
        )
    return bill
