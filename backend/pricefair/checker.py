"""Check a whole bill: parse, map each line, price it, flag problems, explain."""

from __future__ import annotations

import sqlite3
import uuid
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from . import engine, store
from .bill_parser import ParsedBill, ParsedLine, classify_kind, parse_rows
from .explain import Explainer, format_money
from .taxonomy import Catalogue, Item, Match, normalise, subcategory_hints

MAP_MIN_CONFIDENCE = 0.55      # below this, we don't trust the item match enough to price it
CONTRIBUTE_MIN_CONFIDENCE = 0.7
MISC_SHARE_LIMIT = 0.10        # consumables above 10% of the bill get a flag
TOTAL_TOLERANCE = 0.01


@dataclass
class CheckRequest:
    region_id: str
    currency: str
    rows: list[str] = field(default_factory=list)
    lines: list[dict] = field(default_factory=list)   # already-structured lines (from a cloud model or manual entry)
    category: str | None = None
    decimal_sep: str = "."
    quality_tier: str = "unknown"
    contribute: bool = False
    device_id: str | None = None
    language: str = "en"
    line_categories: dict[int, str] = field(default_factory=dict)  # answers to "which one is it?", by line number


def _structured_to_bill(lines: list[dict]) -> ParsedBill:
    bill = ParsedBill()
    for raw in lines:
        qty = Decimal(str(raw.get("qty") or 1))
        total = raw.get("line_total_minor")
        unit = raw.get("unit_price_minor")
        if total is None and unit is not None:
            total = int(round(unit * qty))
        if unit is None and total is not None:
            unit = int(round(total / qty)) if qty else total
        if total is None:
            continue
        description = str(raw.get("description", "")).strip()
        bill.lines.append(
            ParsedLine(
                raw_text=description, description=description, qty=qty, unit_price_minor=int(unit),
                line_total_minor=int(total), line_kind=raw.get("line_kind") or classify_kind(description),
                math_ok=abs(int(unit) * qty - int(total)) <= max(1, int(total) * Decimal("0.01")),
            )
        )
    return bill


def _match_lines(catalogue: Catalogue, bill: ParsedBill, category: str | None,
                 answered: dict[int, str] | None = None) -> list[Match | None]:
    """Match every line after reading the whole bill.

    A line that names its device ("tractor tyre", "laptop screen") is matched only against that
    device's items. Every other line leans toward what the rest of the bill is about, so "front brake
    pads" on a bill that also lists "wheel alignment" is read as a car part, not a bike part.
    """
    answered = answered or {}
    # A line the person already explained is matched as their answer says. It does not vote on what the
    # rest of the bill is about: saying "the screen is a phone" must not change how the car lines are read.
    hints = [([answered[i + 1]], []) if (i + 1) in answered else subcategory_hints(line.description)
             for i, line in enumerate(bill.lines)]
    voters = [(i, line, hint) for i, (line, hint) in enumerate(zip(bill.lines, hints)) if (i + 1) not in answered]
    votes: Counter[str] = Counter()
    if category and "." in category:
        votes[category] += 3
    for _, _, (device, leaning) in voters:
        for key in device:
            votes[key] += 2
        for key in ([] if device else leaning):
            votes[key] += 1
    for _, line, (device, _) in voters:
        first = catalogue.match(line.description, category, restrict=device or None)
        if first and first.confidence >= 0.8:
            # Each line shares one vote among the kinds of thing it could be: "engine oil" (bike, car or
            # tractor) and "brake shoe" (bike) together make a bike bill even though no line says "bike".
            kinds = {first.item.key, *(alt.key for alt in first.alternatives)}
            for key in kinds:
                votes[key] += 1 / len(kinds)
    ranked = votes.most_common(2)
    context = ranked[0][0] if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]) else None

    matches: list[Match | None] = []
    for line, (device, leaning) in zip(bill.lines, hints):
        if device:
            matches.append(catalogue.match(line.description, category, restrict=device))
        else:
            matches.append(catalogue.match(line.description, category, prefer=[context] if context else (leaning or None)))
    return matches


def _price(conn: sqlite3.Connection, req: CheckRequest, item: Item, map_confidence: float, unit_price_minor: int):
    """(item, estimate, confidence score, verdict or None) for one candidate item; None without any data."""
    est = store.estimate(conn, item.code, req.region_id, req.currency, quality_tier=req.quality_tier)
    if est is None:
        return None
    score = engine.confidence(est.range, map_confidence, est.borrowed_n_eff)
    verdict = engine.line_verdict(unit_price_minor, est.range) if score >= engine.NO_VERDICT_BELOW else None
    return item, est, score, (None if verdict == "unknown" else verdict)


def check_bill(conn: sqlite3.Connection, catalogue: Catalogue, explainer: Explainer, req: CheckRequest) -> dict:
    bill = _structured_to_bill(req.lines) if req.lines else parse_rows(req.rows, req.decimal_sep)
    lang = explainer.tr.resolve(req.language)
    tr = explainer.tr
    check_id = uuid.uuid4().hex
    bill_total = bill.stated_total_minor or bill.computed_total_minor
    contributor = store.hash_contributor(req.device_id) if req.device_id else None

    out_lines: list[dict] = []
    triggers: list[str] = []
    excess_total = 0
    priced_any = False
    matched_any = had_prices = False  # did this place have any prices in this currency?
    seen: dict[tuple, int] = {}
    flags: list[dict] = []
    basis_kinds: set[str] = set()
    shareable = 0  # lines clear enough to add to the prices of this place

    matches = _match_lines(catalogue, bill, req.category, req.line_categories)
    for idx, line in enumerate(bill.lines):
        match = matches[idx]
        mapped = match is not None and match.confidence >= MAP_MIN_CONFIDENCE
        item = match.item if mapped else None
        kind = line.line_kind if line.line_kind == "consumable" else (item.line_kind if item else line.line_kind)
        entry: dict = {
            "line_no": idx + 1,
            "raw_text": line.raw_text,
            "description": line.description,
            "plain_name": item.display_name(lang) if item else line.description,
            "item_code": item.code if item else None,
            "map_confidence": match.confidence if match else 0.0,
            "line_kind": kind,
            "qty": float(line.qty),
            "unit": item.unit if item else None,
            "unit_price_minor": line.unit_price_minor,
            "line_total_minor": line.line_total_minor,
            "fair": None,
            "confidence": 0,
            "confidence_label": "low",
            "verdict": "unknown",
            "basis": None,
            "reason": None if mapped else "no_match",  # why there is no verdict: no_match | no_data | ambiguous
        }

        ambiguous = False
        if item:
            # Price the line against the matched item and any equally likely alternative (bike or car?
            # phone or laptop?). Only answer when they agree; when they don't, ask instead of guessing.
            priced = [p for cand in [item, *match.alternatives]
                      if (p := _price(conn, req, cand, match.confidence, line.unit_price_minor)) is not None]
            answered = [p for p in priced if p[3] is not None]
            matched_any = True
            had_prices = had_prices or bool(priced)
            if priced:
                entry["confidence"] = priced[0][2]
                entry["confidence_label"] = engine.confidence_label(priced[0][2])
            if len({p[3] for p in answered}) > 1 and match.confidence >= 0.8:
                # The price can settle it, but only in the safe direction: a price far too low for the
                # dearer kind (bike oil at 420 can't be car oil at 2,800) means the cheaper kind. A price that
                # fits only the dearer kind stays a question: it may be an overcharged bike service.
                cheapest = min(answered, key=lambda p: p[1].range.typical)
                if all(line.unit_price_minor < 0.6 * p[1].range.low for p in answered if p is not cheapest):
                    answered = [cheapest]
            if len({p[3] for p in answered}) > 1:
                ambiguous = True
                other = next(p for p in answered if p[3] != answered[0][3])
                entry["clarify"] = tr.t(lang, "clarify", a=answered[0][0].display_name(lang), b=other[0].display_name(lang))
                # One tap answers it: the app re-checks the whole bill with the chosen kind of item.
                entry["clarify_options"] = [{"label": p[0].display_name(lang), "category": p[0].key}
                                            for p in (answered[0], other)]
                entry["reason"] = "ambiguous"
            elif answered:
                chosen, est, score, verdict = answered[0]
                if chosen is not item:  # the matched item had no data but an equal alternative does
                    item = chosen
                    entry.update(item_code=item.code, plain_name=item.display_name(lang), unit=item.unit)
                priced_any = True
                entry["confidence"] = score
                entry["confidence_label"] = engine.confidence_label(score)
                entry["fair"] = est.range.as_minor()
                entry["verdict"] = verdict
                entry["basis"] = {"local_points": est.local_n, "window_days": 180, "region_id": req.region_id,
                                  # demo | real | estimate | local: what the range rests on, shown as a label
                                  "kind": est.kind,
                                  "sources": store.refs(conn, item.code, est.country) if est.kind in ("real", "estimate") else []}
                basis_kinds.add(est.kind)
                if verdict in ("slightly_high", "high", "very_high"):
                    # Measure overpayment against the most generous candidate, so it is never overstated.
                    generous_high = max(p[1].range.high for p in answered)
                    excess = int(round((line.unit_price_minor - generous_high) * float(line.qty)))
                    entry["overpay_minor"] = max(0, excess)
                    excess_total += max(0, excess)
                    triggers.append("labour_high" if kind == "labour" else "part_high")
                    triggers.append("any_high")
                elif verdict == "too_cheap":
                    triggers.append("too_cheap")
            else:
                entry["reason"] = "no_data"
            if not ambiguous and match.confidence >= CONTRIBUTE_MIN_CONFIDENCE and line.unit_price_minor > 0:
                shareable += 1
                if req.contribute and contributor:
                    store.add_point(
                        conn, item_code=item.code, region_id=req.region_id, price_minor=line.unit_price_minor,
                        currency=req.currency, source_type="user_quote", quality_tier=req.quality_tier,
                        contributor=contributor, check_id=check_id,
                    )
                else:  # kept two days, used only if the person taps "I paid this" and agrees to share
                    store.add_pending(conn, check_id, item.code, req.quality_tier, req.region_id,
                                      line.unit_price_minor, req.currency)
        if kind == "fee":
            triggers.append("fee")
        if entry["verdict"] == "unknown":
            triggers.append("unknown")

        exp = explainer.explain_line(lang, entry["item_code"], entry["plain_name"], kind)
        entry["explanation"] = {"what_it_is": exp.what_it_is, "why_needed": exp.why_needed, "optional": exp.optional}

        # Flags on single lines
        if not line.math_ok:
            flags.append({"type": "math_error", "line_no": idx + 1, "amount_minor": None,
                          "message": tr.t(lang, "flag.math_error")})
            triggers.append("math_error")
        key = (entry["item_code"] or normalise(line.description), line.line_total_minor)
        if key in seen:
            flags.append({"type": "duplicate_line", "line_no": idx + 1, "duplicate_of": seen[key],
                          "amount_minor": line.line_total_minor,
                          "message": tr.t(lang, "flag.duplicate_line", line=seen[key])})
            triggers.append("duplicate_line")
        else:
            seen[key] = idx + 1
        out_lines.append(entry)

    # Flags on the whole bill
    if bill.stated_total_minor is not None and bill.lines:
        diff = bill.stated_total_minor - bill.computed_total_minor
        if abs(diff) > max(100, TOTAL_TOLERANCE * bill.stated_total_minor):
            flags.append({"type": "total_mismatch", "amount_minor": diff,
                          "message": tr.t(lang, "flag.total_mismatch",
                                          lines_total=format_money(bill.computed_total_minor, req.currency),
                                          stated_total=format_money(bill.stated_total_minor, req.currency))})
            triggers.append("total_mismatch")
    consumables = sum(e["line_total_minor"] for e in out_lines if e["line_kind"] == "consumable")
    if bill.lines_total_minor > 0 and consumables > MISC_SHARE_LIMIT * bill.lines_total_minor:
        flags.append({"type": "misc_share", "amount_minor": int(consumables - MISC_SHARE_LIMIT * bill.lines_total_minor),
                      "message": tr.t(lang, "flag.misc_share")})
        triggers.append("misc_share")

    verdict = engine.bill_verdict(excess_total, bill_total) if priced_any else "unknown"
    flag_money = sum(f["amount_minor"] for f in flags if f["type"] == "duplicate_line")
    flag_money += max(0, next((f["amount_minor"] for f in flags if f["type"] == "total_mismatch"), 0))
    overpay = excess_total + flag_money
    high_lines = [e for e in out_lines if e["verdict"] in ("slightly_high", "high", "very_high")]

    store.save_check(conn, check_id, req.region_id, req.currency, bill_total, verdict)
    conn.commit()

    return {
        "check_id": check_id,
        "currency": req.currency,
        "verdict": verdict,
        "language": lang,
        "summary": explainer.summary(lang, verdict, overpay, req.currency),
        "total_minor": bill_total,
        "lines_total_minor": bill.lines_total_minor,
        "tax_minor": bill.tax_minor,
        "discount_minor": bill.discount_minor,
        "overpay_estimate_minor": overpay,
        "lines": out_lines,
        "flags": flags,
        "questions": explainer.questions_for(lang, req.category or _main_category(catalogue, out_lines), triggers),
        "negotiation_message": explainer.negotiation_message(lang, high_lines, req.currency),
        "skipped_rows": bill.skipped_rows,
        "disclaimer": tr.t(lang, "disclaimer"),
        # False when the bill's items were recognised but this place has no prices yet in this currency.
        "prices_here": had_prices or not matched_any,
        # What the bill's fair ranges rest on, for one label on the result: demo | real | estimate | local.
        "basis_kinds": sorted(basis_kinds),
        "shareable_lines": shareable,
    }


def _main_category(catalogue: Catalogue, lines: list[dict]) -> str | None:
    counts: dict[str, int] = {}
    for e in lines:
        if e["item_code"]:
            cat = catalogue.by_code[e["item_code"]].category
            counts[cat] = counts.get(cat, 0) + 1
    return max(counts, key=counts.get) if counts else None
