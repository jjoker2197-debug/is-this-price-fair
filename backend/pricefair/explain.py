"""Plain-language explanations, questions to ask and a negotiation message, in the user's language.

The zero-money MVP uses written templates (no AI cost), translated in data/i18n/<lang>.json.
Item-specific explanations are in data/explanations.csv (English) and, per language, in
data/i18n/items/<lang>.csv with the same columns. Later an AI model can fill gaps (blueprint
prompt P3), using only numbers the engine computed. The output shape stays the same.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .i18n import Translations


def format_money(minor: int | float, currency: str) -> str:
    major = round(minor) / 100
    # Whole units for amounts of 100 and more (people say "about 410", not "412.72").
    text = f"{major:,.0f}" if major >= 100 or float(major).is_integer() else f"{major:,.2f}"
    return f"{currency} {text}"


@dataclass
class Explanation:
    what_it_is: str
    why_needed: str
    optional: str  # yes | no | sometimes


def _load_item_csv(path: Path) -> dict[str, Explanation]:
    out: dict[str, Explanation] = {}
    if path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                out[row["item_code"]] = Explanation(row["what_it_is"], row["why_needed"], row.get("optional", ""))
    return out


class Explainer:
    def __init__(self, data_dir: Path, translations: Translations):
        self.tr = translations
        self.items: dict[str, dict[str, Explanation]] = {"en": _load_item_csv(data_dir / "explanations.csv")}
        items_dir = data_dir / "i18n" / "items"
        if items_dir.exists():
            for path in items_dir.glob("*.csv"):
                self.items[path.stem.lower()] = _load_item_csv(path)
        self.questions: list[tuple[str, str, str]] = []
        with open(data_dir / "questions.csv", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                self.questions.append((row["category"], row["trigger"], row["question_id"]))

    def explain_line(self, lang: str, item_code: str | None, item_name: str | None, line_kind: str) -> Explanation:
        code = self.tr.resolve(lang)
        english = self.items["en"].get(item_code or "")
        local = self.items.get(code, {}).get(item_code or "")
        if local:
            return Explanation(local.what_it_is, local.why_needed, local.optional or (english.optional if english else ""))
        if english and code == "en":
            return english
        # No item text in this language: a general explanation in the user's language beats English.
        kind = line_kind if line_kind in ("part", "labour", "fee", "consumable") else "part"
        return Explanation(
            self.tr.t(code, f"generic.{kind}.what", name=item_name or ""),
            self.tr.t(code, f"generic.{kind}.why"),
            english.optional if english else ("no" if kind == "labour" else "sometimes"),
        )

    def questions_for(self, lang: str, category: str | None, triggers: list[str], limit: int = 5) -> list[str]:
        main = (category or "any").split(".")[0]
        ids: list[str] = []
        for trigger in triggers:
            for cat, trig, qid in self.questions:
                if trig == trigger and cat in (main, "any") and qid not in ids:
                    ids.append(qid)
        return [self.tr.t(lang, f"q.{qid}") for qid in ids[:limit]]

    def summary(self, lang: str, verdict: str, overpay_minor: int, currency: str) -> str:
        key = verdict if verdict in ("fair", "slightly_high", "high", "very_high", "too_cheap") else "unknown"
        text = self.tr.t(lang, f"summary.{key}")
        if key in ("slightly_high", "high", "very_high") and overpay_minor > 0:
            text += " " + self.tr.t(lang, "summary.overpay", amount=format_money(overpay_minor, currency))
        return text

    def negotiation_message(self, lang: str, high_lines: list[dict], currency: str, parts: bool = True) -> str | None:
        """Short, polite and firm. Uses ranges only for lines with medium or high confidence."""
        usable = [ln for ln in high_lines if ln.get("confidence_label") in ("medium", "high") and ln.get("fair")]
        if not usable:
            return None
        items = [
            self.tr.t(lang, "negotiation.item", item=ln["plain_name"],
                      low=format_money(ln["fair"]["low"], currency), high=format_money(ln["fair"]["high"], currency))
            for ln in usable[:3]
        ]
        return self.tr.t(lang, "negotiation.message" if parts else "negotiation.message_plain", items=self.tr.t(lang, "negotiation.separator").join(items))
