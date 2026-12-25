"""The item catalogue and matching of messy bill words to catalogue items.

MVP matcher: normalise text, expand common bill abbreviations, then score each catalogue item by
token overlap plus fuzzy similarity against its English name and its synonyms in any language.
Later this is replaced by embeddings + a re-ranker (blueprint section 8.1), behind the same API.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from .textnorm import has_no_space_script, is_no_space_char, is_word_char, norm
from .themes import theme_of

ABBREVIATIONS = {
    "brk": "brake", "brks": "brake", "frnt": "front", "fr": "front", "frt": "front", "rr": "rear",
    "assy": "assembly", "repl": "replacement", "chng": "change", "svc": "service", "serv": "service",
    "srvc": "service", "lab": "labour", "labr": "labour", "labor": "labour", "eng": "engine",
    "flt": "filter", "filt": "filter", "fltr": "filter", "batt": "battery", "bat": "battery",
    "acc": "accelerator", "accl": "accelerator", "chk": "check", "plg": "plug", "tyr": "tyre",
    "tire": "tyre", "tires": "tyre", "tyres": "tyre", "pads": "pad", "shoes": "shoe", "plugs": "plug",
    "filters": "filter", "kt": "kit", "clch": "clutch", "clt": "clutch", "ac": "ac", "inst": "installation",
}
STOPWORDS = {"the", "and", "with", "for", "of", "set", "new", "a", "an", "to", "nos", "no", "pcs", "pc",
             # units and money words say how a line is counted, not what it is
             "per", "sq", "ft", "sqft", "sft", "litre", "liter", "ltr", "ml", "kg", "metre", "meter", "mtr",
             "piece", "qty", "rs", "inr"}

# Words on a bill line that name the thing being repaired. A device word ("tractor", "laptop") settles
# which part of the catalogue a line belongs to; a leaning word ("ac", "ssd") only tips the balance.
DEVICE_WORDS: dict[str, list[str]] = {
    "vehicle.car": ["car", "cars", "sedan", "suv", "hatchback", "four wheeler", "4 wheeler", "कार"],
    "vehicle.two_wheeler": ["bike", "motorcycle", "motorbike", "scooter", "scooty", "moped", "two wheeler",
                            "2 wheeler", "बाइक", "स्कूटर", "मोटरसाइकिल"],
    "farm.tractor": ["tractor", "trolley", "rotavator", "cultivator", "harvester", "ट्रैक्टर"],
    "farm.pump": ["submersible", "borewell", "monoblock", "सबमर्सिबल"],
    "electronics.phone": ["phone", "mobile", "smartphone", "iphone", "cellphone", "मोबाइल", "फोन", "फ़ोन"],
    "electronics.laptop": ["laptop", "macbook", "लैपटॉप"],
    "appliance.fridge": ["fridge", "refrigerator", "freezer", "फ्रिज", "फ़्रिज"],
    "appliance.washing_machine": ["washing machine", "washer", "वॉशिंग मशीन"],
    "appliance.water_heater": ["geyser", "water heater", "गीज़र", "गीजर"],
    "appliance.water_purifier": ["ro", "purifier", "water purifier", "आरओ"],
    "appliance.air_conditioner": ["air conditioner", "split ac", "window ac"],
    "appliance.tv": ["tv", "television", "led tv", "smart tv", "टीवी"],
    "appliance.microwave": ["microwave", "otg", "माइक्रोवेव"],
    "appliance.chimney": ["chimney", "चिमनी"],
    "health.dental": ["dental", "tooth", "teeth", "dentist", "दांत"],
    "health.eye": ["spectacle", "spectacles", "specs", "eyeglass", "चश्मा"],
}
LEANING_WORDS: dict[str, list[str]] = {
    "vehicle.car": ["5w30", "5w40", "5w20", "0w20", "alignment"],
    "appliance.air_conditioner": ["ac", "एसी"],
    "electronics.laptop": ["ssd", "ram", "hdd"],
    "farm.pump": ["pump"],
    "home.electrical": ["inverter", "mcb", "wiring", "switchboard"],
    "home.plumbing": ["tap", "flush", "basin", "leakage"],
}
PREFER_BOOST = 0.12  # how far a line leans toward the kind of thing the rest of the bill is about
CLOSE_CALL = 0.05    # candidates this close to the best are treated as possible alternatives


def normalise(text: str) -> str:
    """Lower-case text in any script. Letters, combining marks (Indic and Thai vowel signs) and
    digits are kept; everything else becomes a space."""
    t = norm(text)
    t = "".join(ch if (is_word_char(ch) or ch.isspace()) else " " for ch in t)
    t = re.sub(r"\b(\d)\s*(?:bhk|rk)\b", r"\1bhk", t)  # "2 BHK": the number is the thing's name, not a count
    t = re.sub(r"\b(\d{1,3})\s*inch(?:es)?\b", r"\1inch", t)  # a 55 inch TV is not a 32 inch TV
    return re.sub(r"\s+", " ", t).strip()


def _split_no_space(tok: str) -> list[str]:
    """Chinese, Japanese, Thai etc. have no spaces: use overlapping 2-character pieces instead."""
    out, run, other = [], [], []

    def flush_run():
        if len(run) == 1:
            out.append(run[0])
        else:
            out.extend(run[i] + run[i + 1] for i in range(len(run) - 1))
        run.clear()

    for ch in tok:
        if is_no_space_char(ch):
            if other:
                out.append("".join(other))
                other.clear()
            run.append(ch)
        else:
            if run:
                flush_run()
            other.append(ch)
    if run:
        flush_run()
    if other:
        out.append("".join(other))
    return out


def tokens(text: str) -> list[str]:
    out = []
    for tok in normalise(text).split():
        tok = ABBREVIATIONS.get(tok, tok)
        if tok in STOPWORDS or tok.isdigit():
            continue
        for part in tok.split():
            out.extend(_split_no_space(part) if has_no_space_script(part) else [part])
    return out


def _named_in(words: list[str], padded: str, toks: set[str]) -> bool:
    return any((f" {w} " in padded) if " " in w else (w in toks) for w in words)


def subcategory_hints(text: str) -> tuple[list[str], list[str]]:
    """(device, leaning): the kinds of thing a bill line names, as 'category.subcategory' keys."""
    t = normalise(text)
    padded, toks = f" {t} ", set(t.split())
    device = [key for key, words in DEVICE_WORDS.items() if _named_in(words, padded, toks)]
    leaning = [key for key, words in LEANING_WORDS.items() if key not in device and _named_in(words, padded, toks)]
    return device, leaning


# The single-word pieces of each device word: ignored when scoring that device's own items, so
# "tractor tyre" can match "Tractor rear tyre" on "tyre" and a plain "brake pads" line is not pulled
# toward or away from "Car brake pads front" just because the catalogue name carries the word "car".
_LEANING_TOKENS = {w for words in LEANING_WORDS.values() for w in words}
_DEVICE_TOKENS: dict[str, set[str]] = {
    key: {piece for w in words for piece in tokens(w)} - _LEANING_TOKENS for key, words in DEVICE_WORDS.items()
}


@dataclass
class Item:
    code: str
    category: str
    subcategory: str
    name_en: str
    unit: str
    line_kind: str
    quality_tiers: str
    names: list[str] = field(default_factory=list)  # name_en + synonyms in any language
    names_by_lang: dict[str, list[str]] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.category}.{self.subcategory}"

    @property
    def theme(self) -> str:
        return theme_of(self.category, self.subcategory)

    def display_name(self, lang: str) -> str:
        """The item's name in the user's language if we have one, else English."""
        base = lang.split("-")[0]
        if base == "en":
            return self.name_en
        for key in (lang, base):
            if self.names_by_lang.get(key):
                return self.names_by_lang[key][0]
        return self.name_en


@dataclass
class Match:
    item: Item
    confidence: float
    runner_up: Item | None = None
    alternatives: list[Item] = field(default_factory=list)  # every candidate within CLOSE_CALL of the best


class Catalogue:
    def __init__(self, items: list[Item]):
        self.items: list[Item] = []
        self.by_code: dict[str, Item] = {}
        self.percent: dict[str, tuple[float, float]] = {}  # items charged as a share of the bill (tip, making charge)
        self._names: dict[str, list[list[str]]] = {}      # item code -> the words of each of its names
        self._index: dict[str, set[str]] = {}             # word -> codes of the items that use it
        self._near: dict[str, tuple[str, ...]] = {}       # bill word -> catalogue words spelled almost the same
        self.add(items)

    def add(self, items: list[Item]) -> None:
        for item in items:
            self.items.append(item)
            self.by_code[item.code] = item
            self.reindex(item)

    def reindex(self, item: Item) -> None:
        """Call after an item gets more names."""
        self._names[item.code] = [toks for name in item.names if (toks := tokens(name))]
        for toks in self._names[item.code]:
            for tok in toks:
                self._index.setdefault(tok, set()).add(item.code)
        self._near.clear()

    def _codes_sharing_a_word(self, line_tokens: list[str]) -> set[str]:
        """Only these items can match the line, so only these are scored."""
        found: set[str] = set()
        for tok in line_tokens:
            if tok not in self._near:
                # Misspelled words nearly always keep their first letter or their ending, which spares most comparisons.
                close = [w for w in self._index if w == tok or (
                    len(tok) > 3 and abs(len(w) - len(tok)) <= max(2, len(tok) // 3)
                    and (w[0] == tok[0] or w[-2:] == tok[-2:]) and _similar(tok, w) >= 0.8)]
                if len(self._near) > 5000:
                    self._near.clear()
                self._near[tok] = tuple(close)
            for w in self._near[tok]:
                found |= self._index[w]
        return found

    @classmethod
    def load(cls, catalogue_csv: Path, synonyms_csv: Path | None = None) -> "Catalogue":
        items: list[Item] = []
        with open(catalogue_csv, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                item = Item(
                    code=row["item_code"], category=row["category"], subcategory=row["subcategory"],
                    name_en=row["name_en"], unit=row["unit"], line_kind=row["line_kind"],
                    quality_tiers=row["quality_tiers"],
                )
                item.names.append(item.name_en)
                items.append(item)
        cat = cls(items)
        if synonyms_csv and synonyms_csv.exists():
            with open(synonyms_csv, encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    item = cat.by_code.get(row["item_code"])
                    if item:
                        item.names.append(row["name"])
                        lang = (row.get("language") or "").strip()
                        if lang:
                            item.names_by_lang.setdefault(lang, []).append(row["name"])
            for item in items:
                cat.reindex(item)
        return cat

    def rough_items(self, theme: str | None) -> list[Item]:
        """Items that together show what one thing on this kind of bill usually costs."""
        units = {"food": ("plate", "glass"), "grocery": ("piece", "kg", "litre"), "fuel": ("litre", "kg")}.get(theme or "", ())
        return [i for i in self.items if i.theme == theme and i.unit in units]

    def candidates(self, category: str | None) -> list[Item]:
        """Items in the given category ('vehicle', 'vehicle.two_wheeler') or theme ('food', 'bike')."""
        pool = [i for i in self.items if i.category != "any"]
        if not category:
            return pool
        main, _, sub = category.partition(".")
        filtered = [i for i in pool if (i.category == main and (not sub or i.subcategory in (sub, "any")))
                    or (not sub and i.theme == main)]
        return filtered or pool

    def match(self, text: str, category: str | None = None, prefer: list[str] | None = None,
              restrict: list[str] | None = None) -> Match | None:
        """Best catalogue item for one bill line.

        restrict: only consider these 'category.subcategory' keys (the line names the device itself).
        prefer:   lean toward these keys (what the rest of the bill is about) without excluding others.
        """
        line_tokens = tokens(text)
        if not line_tokens:
            return None
        pool = self.candidates(category)
        if restrict:
            # The device's own items, and anything whose name says that device itself ("car insurance").
            said = set().union(*(_DEVICE_TOKENS.get(k, set()) for k in restrict)) & set(line_tokens)
            ours = [i for i in self.items if i.key in restrict]
            named = [i for i in self.items if i.key not in restrict and any(said & set(n) for n in self._names[i.code])]
            pool = (ours + named) or pool
        line_names_device = bool(subcategory_hints(text)[0])
        scored: list[tuple[float, Item]] = []
        possible = self._codes_sharing_a_word(line_tokens)
        for item in pool:
            if item.code not in possible:
                continue
            # A device word is neutral for that device's own items: when the line names the device,
            # or names no device at all, it should not decide between "Brake pads" and "Car brake pads".
            # In the world guide the device can be the thing on sale ("iPhone"), so there it counts.
            neutral = _DEVICE_TOKENS.get(item.key, set()) if not item.code.startswith("W-") and (not line_names_device or (restrict and item.key in restrict)) else set()
            line = [t for t in line_tokens if t not in neutral] or line_tokens
            best = 0.0
            for name_tokens in self._names[item.code]:
                best = max(best, _score(line, [t for t in name_tokens if t not in neutral] or name_tokens))
            if prefer and (item.key in prefer or item.theme in prefer):
                best += PREFER_BOOST
            scored.append((best, item))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        if not scored or scored[0][0] <= 0:
            return None
        best_score, best_item = scored[0]
        alternatives = [item for score, item in scored[1:] if score >= best_score - CLOSE_CALL]
        return Match(item=best_item, confidence=round(min(best_score, 1.0), 3),
                     runner_up=alternatives[0] if alternatives else None, alternatives=alternatives)


def _opposites(a: str, b: str) -> bool:
    """'installation' and 'uninstallation' look alike but mean the reverse."""
    return any(a == p + b or b == p + a for p in ("un", "dis", "de"))


@lru_cache(maxsize=200_000)
def _similar(a: str, b: str) -> float:
    """0..1. "tomatos" is "tomato", but short words must match exactly: "tea" is not "tee"."""
    if a == b:
        return 1.0
    if _opposites(a, b) or (min(len(a), len(b)) <= 3 and a.isascii()):
        return 0.0
    m = SequenceMatcher(None, a, b)
    return m.ratio() if m.real_quick_ratio() >= 0.8 and m.quick_ratio() >= 0.8 else 0.0


def _token_hit(token: str, others: list[str]) -> float:
    if token in others:
        return 1.0
    best = max((_similar(token, o) for o in others), default=0.0)
    return best if best >= 0.8 else 0.0


# Words that say what kind of work was done but not on what: "cleaning" alone must not turn
# "dental cleaning" into a geyser service.
GENERIC_WORDS = {"service", "servicing", "cleaning", "clean", "repair", "repairing", "replacement", "change",
                 "installation", "install", "fitting", "charge", "charges", "fee", "fees", "labour", "work",
                 "test", "visit", "visiting", "checkup", "check", "new", "complete", "full", "general", "kit",
                 "session", "package", "plan", "item", "special", "extra"}


def _score(line: list[str], name: list[str]) -> float:
    """0..1. Rewards covering the catalogue name's words, penalises extra unexplained words lightly."""
    if not name:
        return 0.0
    coverage = sum(_token_hit(t, line) for t in name) / len(name)
    hits = [_token_hit(t, name) for t in line]
    precision = sum(hits) / len(line)
    score = 0.55 * coverage + 0.25 * precision
    if score >= 0.3:  # below this the line cannot reach a usable score, so the slow comparison is skipped
        score += 0.20 * SequenceMatcher(None, " ".join(line), " ".join(name)).ratio()
    matched = [t for t, h in zip(line, hits) if h]
    missed = [t for t, h in zip(line, hits) if not h and t not in GENERIC_WORDS]
    if matched and missed and all(t in GENERIC_WORDS for t in matched):
        score *= 0.6  # only a generic word agrees, while the word that names the thing does not
    elif len(name) == 1 and len(missed) >= 2:
        score *= 0.75  # "butter garlic prawns" is not butter
    return score
