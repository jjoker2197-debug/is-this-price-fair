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

_SERIAL = re.compile(r"^\s*\d{1,3}\s*[.)\-:]\s*|^\s*\d{1,3}\s+(?=[^\d\s])")
_PERCENT = re.compile(r"\d+(?:[.,]\d+)?\s*%")
_AMOUNT_TOKEN = re.compile(r"(?<![\w.,\-/])\d[\d,.\u00a0]*(?![\w])")
_SPACES = re.compile(r"\s+")


@dataclass
class ParsedLine:
    raw_text: str
    description: str
    qty: Decimal
    unit_price_minor: int
    line_total_minor: int
    line_kind: str  # part | labour | fee | consumable
    math_ok: bool = True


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


def _clean_description(row: str) -> str:
    text = _SERIAL.sub("", row, count=1)
    text = strip_currency(text)
    text = _PERCENT.sub(" ", text)
    text = _AMOUNT_TOKEN.sub(" ", text)
    text = re.sub(r"[|:*_=]+", " ", text)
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


def parse_rows(rows: list[str], decimal_sep: str = ".") -> ParsedBill:
    bill = ParsedBill()
    for row in rows:
        original = row.strip()
        if not original:
            continue
        raw = to_ascii_digits(original)
        amounts = amounts_in_text(_PERCENT.sub(" ", _SERIAL.sub("", raw, count=1)), decimal_sep)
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
            )
        )
    return bill
