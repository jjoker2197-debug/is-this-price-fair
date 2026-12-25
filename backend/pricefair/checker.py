"""Check a whole bill: parse, map each line, price it, flag problems, explain."""

from __future__ import annotations

import math
import sqlite3
import uuid
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from . import engine, store
from .bill_parser import ParsedBill, ParsedLine, classify_kind, parse_rows
from .explain import Explainer, Explanation, format_money
from .taxonomy import Catalogue, Item, Match, normalise, subcategory_hints
from .themes import header_votes, theme_of

MAP_MIN_CONFIDENCE = 0.55      # below this, we don't trust the item match enough to price it
REPAIR_THEMES = {"bike", "car", "electronics", "appliance", "home", "farm"}  # bills where "which brand of part?" makes sense
WORLD_MIN_CONFIDENCE = 0.68    # the world guide has many look-alikes ("garlic naan", "garlic prawns"), so it asks for more
CONTRIBUTE_MIN_CONFIDENCE = 0.7
THEME_VOTE = 3.0               # what the person said the bill is about, against one vote per recognised line
ROUGH_MIN_CONFIDENCE = 0.38    # how close an item must be to serve as the 'closest match'
MISC_SHARE_LIMIT = 0.10        # consumables above 10% of the bill get a flag
TOTAL_TOLERANCE = 0.01


HIGH = ("slightly_high", "high", "very_high")


def _search_text(line: ParsedLine, item: Item | None) -> str:
    """What to type into a web search for this line."""
    unit = item.unit if item and item.unit in ("night", "day", "month", "hour", "km", "sq_ft", "kwh", "person") else None
    per = f" per {unit.replace('_', ' ')}" if unit and f"per {unit}" not in line.description.lower() else ""
    pack = f" {_pack_name(line.size, item.unit if item else 'kg')}" if line.size else ""
    return f"{line.description}{pack}{per}"[:120]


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


def _match_one(catalogue: Catalogue, text: str, category: str | None, **how) -> Match | None:
    """The chosen kind of bill first; the whole catalogue when a line clearly belongs elsewhere."""
    match = catalogue.match(text, category, **how)
    if category and (match is None or match.confidence < 0.7):
        anywhere = catalogue.match(text, None, **how)
        if anywhere and anywhere.confidence >= max(0.8, (match.confidence if match else 0) + 0.1):
            return anywhere
    return match


def _match_lines(catalogue: Catalogue, bill: ParsedBill, category: str | None,
                 answered: dict[int, str] | None = None) -> tuple[list[Match | None], str | None]:
    """Match every line after reading the whole bill. Returns the matches and the bill's theme.

    A line that names its device ("tractor tyre", "laptop screen") is matched only against that
    device's items. Every other line leans toward what the rest of the bill is about, so "front brake
    pads" on a bill that also lists "wheel alignment" is read as a car part, not a bike part, and
    "rice" is a plate on a restaurant bill but a kilogram on a grocery bill.
    """
    answered = answered or {}
    # A line the person already explained is matched as their answer says. It does not vote on what the
    # rest of the bill is about: saying "the screen is a phone" must not change how the car lines are read.
    hints = [([answered[i + 1]], []) if (i + 1) in answered else subcategory_hints(line.description)
             for i, line in enumerate(bill.lines)]
    voters = [(i, line, hint) for i, (line, hint) in enumerate(zip(bill.lines, hints)) if (i + 1) not in answered]
    votes: Counter[str] = Counter()
    themes = header_votes(bill.skipped_rows)
    if category:
        themes[theme_of(*category.split(".")) if "." in category else category] += THEME_VOTE
        if "." in category:
            votes[category] += 3
    for _, _, (device, leaning) in voters:
        for key in device:
            votes[key] += 2
        for key in ([] if device else leaning):
            votes[key] += 1
    for _, line, (device, _) in voters:
        first = _match_one(catalogue, line.description, category, restrict=device or None)
        if first and first.confidence >= 0.8:
            # Each line shares one vote among the kinds of thing it could be: "engine oil" (bike, car or
            # tractor) and "brake shoe" (bike) together make a bike bill even though no line says "bike".
            kinds = {first.item.key, *(alt.key for alt in first.alternatives)}
            for key in kinds:
                votes[key] += 1 / len(kinds)
            looks = {first.item.theme, *(alt.theme for alt in first.alternatives)}
            for look in looks:
                themes[look] += 1 / len(looks)
    theme = _leader(themes)
    # A bill's kind ("vehicle.car") when one leads, otherwise its theme ("food").
    context = [c for c in (_leader(votes), theme) if c]

    matches: list[Match | None] = []
    for line, (device, leaning) in zip(bill.lines, hints):
        if device:
            matches.append(_match_one(catalogue, line.description, category, restrict=device))
        else:
            matches.append(_match_one(catalogue, line.description, category, prefer=context or leaning or None))
    if theme is None and answered:  # "car or tractor?" was answered: that says what kind of bill it is
        theme = _leader(Counter(m.item.theme for i, m in enumerate(matches) if m and (i + 1) in answered))
    return matches, theme


def guess_theme(catalogue: Catalogue, rows: list[str]) -> str | None:
    """The bill's theme from its rows, with or without prices on them."""
    bill = parse_rows(rows)
    if not bill.lines:  # names without prices yet: give each a price so it is read as a line
        bill = parse_rows([f"{r} 100" for r in rows])
    return _match_lines(catalogue, bill, None)[1]


def _leader(votes: Counter[str]) -> str | None:
    ranked = votes.most_common(2)
    return ranked[0][0] if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1] + 1e-9) else None


@dataclass
class AsSold:
    """One bill line in the unit its item is priced in: 5 kg of flour at 285 is 57 a kilogram."""
    qty: Decimal
    unit_price_minor: int   # for one pack, night, plate...
    size: float = 1.0       # catalogue units in one of those (5 for a 5 kg bag)
    assumed: bool = False   # the bill did not give the weight, so the likeliest pack was taken


WEIGHED = {"kg": 1.0, "litre": 1.0, "gram": 1000.0}
PACKS = (0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 25.0)


def _as_sold(line: ParsedLine, item: Item, typical_minor: float | None = None) -> AsSold:
    if line.span:
        n, unit = line.span
        if unit == item.unit or {unit, item.unit} == {"day", "night"}:
            return AsSold(Decimal(str(n)), int(round(line.line_total_minor / n)))
    if item.unit in WEIGHED:
        if line.size:
            return AsSold(line.qty, line.unit_price_minor, line.size * WEIGHED[item.unit])
        if item.category == "grocery" and typical_minor and line.qty == int(line.qty) and line.unit_price_minor > 0:
            ratio = line.unit_price_minor / typical_minor
            if not 0.6 <= ratio <= 1.7:
                pack = min(PACKS, key=lambda p: abs(math.log(ratio / p)))
                return AsSold(line.qty, line.unit_price_minor, pack, assumed=True)
    return AsSold(line.qty, line.unit_price_minor)


def _pack_name(size: float, unit: str) -> str:
    small, big = ("g", "kg") if unit != "litre" else ("ml", "l")
    return f"{size * 1000:g} {small}" if size < 1 else f"{size:g} {big}"


@dataclass
class Priced:
    item: Item
    sold: AsSold
    est: store.CellEstimate
    score: int
    verdict: str | None

    @property
    def fair(self) -> engine.FairRange:
        return _times(self.est.range, self.sold.size)


def _times(r: engine.FairRange, f: float) -> engine.FairRange:
    return engine.FairRange(r.low * f, r.typical * f, r.high * f, r.n, r.n_eff, r.spread)


def _score(est: store.CellEstimate, map_confidence: float, home: bool) -> int:
    """Collected prices earn confidence by their number. Written estimates get a fixed, modest score."""
    if est.kind != "estimate" or "guide" not in est.sources and "estimate" not in est.sources:
        return engine.confidence(est.range, map_confidence, est.borrowed_n_eff)
    return max(engine.NO_VERDICT_BELOW, round((48 if home else 36) * (0.4 + 0.6 * map_confidence)))


def _price(conn: sqlite3.Connection, req: CheckRequest, item: Item, map_confidence: float, line: ParsedLine) -> Priced | None:
    """One candidate item's range and verdict for a line; None without any data."""
    est = store.estimate(conn, item.code, req.region_id, req.currency, quality_tier=req.quality_tier)
    if est is None:
        return None
    sold = _as_sold(line, item, est.range.typical)
    score = _score(est, map_confidence, req.region_id.startswith("geo:in"))
    if sold.assumed:
        score = min(score, 39)
    verdict = None
    if score >= engine.NO_VERDICT_BELOW:
        verdict = engine.line_verdict(sold.unit_price_minor, _times(est.range, sold.size))
    return Priced(item, sold, est, score, None if verdict == "unknown" else verdict)


def _percent_range(catalogue: Catalogue, item: Item, base_minor: int) -> engine.FairRange | None:
    """Service charge, tip, making charge: fair as a share of the rest of the bill."""
    share = catalogue.percent.get(item.code)
    if share is None or base_minor <= 0:
        return None
    low, high = (base_minor * s / 100 for s in share)
    return engine.FairRange(low, (low + high) / 2, high, 0, 0.0)


def _rough(conn, catalogue: Catalogue, req: CheckRequest, match: Match | None, theme: str | None,
           line: ParsedLine) -> tuple[engine.FairRange, str | None] | None:
    """The best guide for a line no item fits: (range, name of the closest item, or None for the whole kind of bill)."""
    ranges = []
    for item in catalogue.rough_items(theme):
        est = store.estimate(conn, item.code, req.region_id, req.currency)
        if est:
            ranges.append((est.range.low, est.range.high))
    if len(ranges) >= 8:
        lows, highs = sorted(r[0] for r in ranges), sorted(r[1] for r in ranges)
        low, high = lows[len(lows) // 5], highs[len(highs) * 9 // 10]
        return engine.FairRange(low, (low * high) ** 0.5, high, 0, 0.0), None
    if match and match.confidence >= (ROUGH_MIN_CONFIDENCE if match.item.theme == theme else 0.55):
        priced = _price(conn, req, match.item, match.confidence, line)
        if priced:
            r = priced.fair
            return engine.FairRange(r.low * 0.6, r.typical, r.high * 1.5, 0, 0.0), match.item.code
    return None


def _rough_verdict(paid_minor: int, near: engine.FairRange) -> str:
    """A rough guide never accuses: far outside it, the line is probably something else, so it says 'compare'."""
    if not 0.4 * near.low <= paid_minor <= 2 * near.high:
        return "unknown"
    verdict = engine.line_verdict(paid_minor, near)
    return "high" if verdict == "very_high" else verdict


def live_key(line: ParsedLine) -> str:
    """Names a line for the online price search: its words and its pack size."""
    size = f" {round(line.size, 3):g}" if line.size else ""
    return (normalise(line.description) + size)[:120]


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

    matches, theme = _match_lines(catalogue, bill, req.category, req.line_categories)
    country = req.region_id[4:].split("/")[0].upper() if req.region_id.startswith("geo:") else None
    rough_excess = 0
    firm = False  # did any line get a verdict from a real range, not only from a rough guide?
    for idx, line in enumerate(bill.lines):
        match = matches[idx]
        mapped = match is not None and match.confidence >= (
            WORLD_MIN_CONFIDENCE if match.item.code.startswith("W-") else MAP_MIN_CONFIDENCE)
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
        world = item is not None and item.code.startswith("W-")
        others = bill.lines_total_minor - line.line_total_minor
        share = _percent_range(catalogue, item, others) if item else None
        if share:
            matched_any = had_prices = priced_any = firm = True
            verdict = "fair" if line.line_total_minor <= share.high * 1.02 else engine.line_verdict(line.line_total_minor, share)
            entry.update(fair=share.as_minor(), verdict=verdict, confidence=45, confidence_label="medium",
                         basis={"kind": "estimate", "local_points": 0, "window_days": 180, "region_id": req.region_id, "sources": []})
            basis_kinds.add("estimate")
            if verdict in HIGH:
                entry["overpay_minor"] = max(0, round(line.line_total_minor - share.high))
                excess_total += entry["overpay_minor"]
                triggers.append("any_high")
        elif item:
            # Price the line against the matched item and any equally likely alternative (bike or car?
            # phone or laptop?). Only answer when they agree; when they don't, ask instead of guessing.
            priced = [p for cand in [item, *match.alternatives]
                      if (p := _price(conn, req, cand, match.confidence, line)) is not None]
            answered = [p for p in priced if p.verdict is not None]
            matched_any = True
            had_prices = had_prices or bool(priced)
            if priced:
                entry["confidence"] = priced[0].score
                entry["confidence_label"] = engine.confidence_label(priced[0].score)
            if len({p.verdict for p in answered}) > 1 and match.confidence >= 0.8:
                # The price can settle it, but only in the safe direction: a price far too low for the
                # dearer kind (bike oil at 420 can't be car oil at 2,800) means the cheaper kind. A price that
                # fits only the dearer kind stays a question: it may be an overcharged bike service.
                cheapest = min(answered, key=lambda p: p.fair.typical)
                if all(p.sold.unit_price_minor < 0.6 * p.fair.low for p in answered if p is not cheapest):
                    answered = [cheapest]
            if len({p.verdict for p in answered}) > 1:
                ambiguous = True
                options: dict[str, Priced] = {}
                for p in answered:
                    options.setdefault(p.item.key, p)
                if len(options) < 2:  # two items of one kind: the first is the better match
                    answered, ambiguous = answered[:1], False
            if ambiguous:
                shown = list(options.values())[:4]
                other = next((p for p in shown if p.verdict != shown[0].verdict), shown[1])
                entry["clarify"] = tr.t(lang, "clarify", a=shown[0].item.display_name(lang), b=other.item.display_name(lang))
                # One tap answers it: the app re-checks the whole bill with the chosen kind of item.
                entry["clarify_options"] = [{"label": p.item.display_name(lang), "category": p.item.key} for p in shown]
                entry["reason"] = "ambiguous"
            elif answered:
                best = answered[0]
                if best.item is not item:  # the matched item had no data but an equal alternative does
                    item = best.item
                    entry.update(item_code=item.code, plain_name=item.display_name(lang), unit=item.unit)
                est, sold, verdict, fair = best.est, best.sold, best.verdict, best.fair
                priced_any = firm = True
                entry.update(confidence=best.score, confidence_label=engine.confidence_label(best.score),
                             fair=fair.as_minor(), verdict=verdict, qty=float(sold.qty), unit_price_minor=sold.unit_price_minor)
                if sold.size != 1 or line.size:
                    entry["pack"] = _pack_name(line.size or sold.size / WEIGHED.get(item.unit, 1.0), item.unit)
                    entry["pack_assumed"] = sold.assumed
                entry["basis"] = {"local_points": est.local_n, "window_days": 180, "region_id": req.region_id,
                                  # demo | real | estimate | local: what the range rests on, shown as a label
                                  "kind": est.kind,
                                  "sources": store.refs(conn, item.code, est.country) if est.kind in ("real", "estimate") else []}
                if verdict in HIGH:
                    # Measure overpayment against the most generous candidate, so it is never overstated.
                    generous_high = max(p.fair.high for p in answered)
                    entry["overpay_minor"] = max(0, int(round((sold.unit_price_minor - generous_high) * float(sold.qty))))
                    triggers.append("labour_high" if kind == "labour" else "part_high")
                    triggers.append("any_high")
                elif verdict == "too_cheap":
                    triggers.append("too_cheap")
            else:
                entry["reason"] = "no_data"
            if not ambiguous and match.confidence >= CONTRIBUTE_MIN_CONFIDENCE and line.unit_price_minor > 0 and not entry.get("pack_assumed"):
                shareable += 1
                sold = _as_sold(line, item)
                each = max(1, int(round(sold.unit_price_minor / sold.size)))  # stored per kilogram, night, plate...
                if req.contribute and contributor:
                    store.add_point(
                        conn, item_code=item.code, region_id=req.region_id, price_minor=each,
                        currency=req.currency, source_type="user_quote", quality_tier=req.quality_tier,
                        contributor=contributor, check_id=check_id,
                    )
                else:  # kept two days, used only if the person taps "I paid this" and agrees to share
                    store.add_pending(conn, check_id, item.code, req.quality_tier, req.region_id, each, req.currency)

        # No item fits: the closest one, or the usual range for this kind of bill, gives a rough answer.
        if item is None and line.unit_price_minor > 0:
            # A mixed bill (a sofa, a shirt, something unknown) has no theme: its other, well known lines say what it is
            # about. The line's own weak guess does not count.
            others = Counter(m.item.theme for k, m in enumerate(matches) if m and k != idx and m.confidence >= 0.55)
            kind_of_bill = theme or (others.most_common(1)[0][0] if others else None)
            rough = _rough(conn, catalogue, req, match, kind_of_bill, line)
            if rough:
                near, code = rough
                verdict = _rough_verdict(line.unit_price_minor, near)
                priced_any = priced_any or verdict != "unknown"
                entry.update(fair=near.as_minor(), verdict=verdict, confidence=20, confidence_label="low",
                             basis={"kind": "rough", "local_points": 0, "window_days": 180, "region_id": req.region_id,
                                    "sources": [], "closest": catalogue.by_code[code].display_name(lang) if code else None})
                if verdict in HIGH:
                    entry["overpay_minor"] = max(0, int(round((line.unit_price_minor - near.high) * float(line.qty))))
                    triggers.append("any_high")

        # Prices found online for this very line beat every estimate, but not collected or shared prices.
        weak = entry["basis"] is None or entry["basis"]["kind"] in ("estimate", "rough", "demo")
        if weak and country and not share and line.unit_price_minor > 0:
            key = live_key(line)
            typical = entry["fair"]["typical"] if entry["fair"] else None
            entry["search"] = {"key": key, "text": _search_text(line, item), "near_minor": typical,
                               "paid_minor": entry["unit_price_minor"], "item": item.name_en if item else None,
                               "per_kg": bool(item and item.unit == "kg" and line.size in (None, 1.0))}
            live = store.get_live(conn, key, country, req.currency)
            if live:
                entry["searched"] = True
            if live and live["typical"]:
                found = engine.FairRange(live["low"] * 100, live["typical"] * 100, live["high"] * 100, len(live["sources"]), 0.0)
                verdict = engine.line_verdict(entry["unit_price_minor"], found)
                ambiguous, priced_any, firm = False, True, True
                for old in ("clarify", "clarify_options", "overpay_minor", "pack_assumed"):
                    entry.pop(old, None)
                score = 60 if len(live["sources"]) >= 3 else 42
                entry.update(fair=found.as_minor(), verdict=verdict, reason=None, confidence=score,
                             confidence_label=engine.confidence_label(score),
                             basis={"kind": "live", "local_points": 0, "window_days": 14, "region_id": req.region_id,
                                    "sources": live["sources"][:4], "checked_at": live["checked_at"]})
                if verdict in HIGH:
                    entry["overpay_minor"] = max(0, int(round((entry["unit_price_minor"] - found.high) * entry["qty"])))
                    triggers.append("any_high")
        if entry["basis"]:
            basis_kinds.add(entry["basis"]["kind"])
        if not share and entry.get("overpay_minor"):
            if entry["basis"]["kind"] == "rough":
                rough_excess += entry["overpay_minor"]
            else:
                excess_total += entry["overpay_minor"]
        if kind == "fee":
            triggers.append("fee")
        if entry["verdict"] == "unknown":
            triggers.append("unknown")

        # The general sentences speak of parts and repairs, so everyday goods (a meal, a ticket) get none.
        repair = item is not None and not world
        exp = explainer.explain_line(lang, entry["item_code"], entry["plain_name"], kind) if repair else Explanation("", "", "")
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

    if not firm:  # only rough guides: they decide the bill's verdict because nothing better is known
        excess_total = rough_excess
    verdict = engine.bill_verdict(excess_total, bill_total) if priced_any else "unknown"
    if verdict == "fair":  # when most of what was bought should have cost far more, the bill is "unusually cheap", not fair
        usual = {v: sum(e["fair"]["typical"] * e["qty"] for e in out_lines if e["fair"] and (v is None or e["verdict"] == v))
                 for v in (None, "too_cheap")}
        if usual["too_cheap"] > 0.5 * usual[None]:
            verdict = "too_cheap"
    flag_money = sum(f["amount_minor"] for f in flags if f["type"] == "duplicate_line")
    flag_money += max(0, next((f["amount_minor"] for f in flags if f["type"] == "total_mismatch"), 0))
    overpay = excess_total + flag_money
    high_lines = [e for e in out_lines if e["verdict"] in HIGH]

    store.save_check(conn, check_id, req.region_id, req.currency, bill_total, verdict)
    conn.commit()

    return {
        "check_id": check_id,
        "theme": theme,  # what kind of bill this is (themes.py), or None when it cannot be told
        "currency": req.currency,
        "verdict": verdict,
        "language": lang,
        "summary": explainer.summary(lang, verdict, 0, req.currency),
        "total_minor": bill_total,
        "lines_total_minor": bill.lines_total_minor,
        "tax_minor": bill.tax_minor,
        "discount_minor": bill.discount_minor,
        "overpay_estimate_minor": overpay,
        "lines": out_lines,
        "flags": flags,
        "questions": explainer.questions_for(lang, req.category or _main_category(catalogue, out_lines), triggers),
        "negotiation_message": explainer.negotiation_message(lang, high_lines, req.currency, parts=theme in REPAIR_THEMES),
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
