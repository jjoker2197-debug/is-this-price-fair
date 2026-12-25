"""The world price guide: hundreds of everyday items of every bill type, and how their prices move between countries.

data/world_guide.txt holds usual price ranges for India. They are written estimates, never shown as shop prices.
Another country's range starts from India's:  price x exchange rate x (price level ^ scale)
  - exchange rate: market rate (data/fx_rates.csv, refreshed once a day)
  - price level:   how much dearer everyday life is there than in India (World Bank, data/price_levels.csv)
  - scale:         0 for things with one world price (a phone), about 1 for a meal, about 2 for skilled local work.
"""

from __future__ import annotations

import csv
import logging
import re
import threading
from pathlib import Path

import httpx

from .taxonomy import Item

log = logging.getLogger(__name__)

SCALE = {"goods": 0.1, "fuel": 0.15, "clothes": 0.6, "parts": 0.5, "energy": 0.6, "grocery": 0.85, "hotel": 1.0,
         "rent": 1.1, "dining": 1.15, "ride": 1.5, "lab": 1.2, "service": 1.8, "expert": 2.1, "none": 0.0}
FX_URL = "https://open.er-api.com/v6/latest/INR"

def default_scale(item: Item) -> float:
    """Scale for the items of catalogue.csv, which has no scale column."""
    if item.subcategory == "lab":
        return SCALE["lab"]
    if item.category == "health":
        return SCALE["expert"] if item.line_kind != "part" else SCALE["parts"]
    return SCALE["service"] if item.line_kind in ("labour", "fee") else SCALE["parts"]


def _code(sub: str, name: str) -> str:
    return "W-" + re.sub(r"[^a-z0-9]+", "-", f"{sub} {name}".lower()).strip("-")


def load_guide(path: Path) -> list[tuple[Item, float, float, float]]:
    """[(item, low, high, scale)] in rupees. For unit 'percent', low and high are percentages of the bill."""
    out, seen, head = [], set(), None
    for no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if line.startswith("## "):
            head = [p.strip() for p in line[3:].split("|")]
            if len(head) != 4:
                raise ValueError(f"{path.name}:{no}: a section needs 4 parts")
            continue
        if not line or line.startswith("#"):
            continue
        names, low, high = (p.strip() for p in line.split("|"))
        key, unit, kind, scale = head
        category, sub = key.split(".")
        all_names = [n.strip() for n in names.split(";") if n.strip()]
        code = _code(sub, all_names[0])
        if code in seen:
            raise ValueError(f"{path.name}:{no}: {all_names[0]!r} is listed twice")
        seen.add(code)
        item = Item(code=code, category=category, subcategory=sub, name_en=all_names[0], unit=unit, line_kind=kind,
                    quality_tiers="", names=all_names)
        out.append((item, float(low), float(high), SCALE[scale]))
    _add_world_names(path.with_name("world_names.txt"), {item.name_en: item for item, *_ in out})
    return out


NAME_LANGUAGES = "hi bn mr ta te gu kn ml pa ur ar sw id es pt fr de it ru tr vi th zh ja ko".split()


def _add_world_names(path: Path, by_name: dict[str, Item]) -> None:
    """The everyday items' names in other languages, so that a bill in Tamil or Arabic finds them too."""
    if not path.exists():
        return
    for no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.startswith("#"):
            continue
        name, *columns = (c.strip() for c in raw.split("|"))
        if name not in by_name or len(columns) > len(NAME_LANGUAGES):
            raise ValueError(f"{path.name}:{no}: {name!r} is not in the guide, or the line has too many columns")
        item = by_name[name]
        for lang, column in zip(NAME_LANGUAGES, columns):
            for word in filter(None, (w.strip() for w in column.split("/"))):
                item.names_by_lang.setdefault(lang, []).append(word)
                if word not in item.names:
                    item.names.append(word)


# ---------------------------------------------------------------- exchange rates
def load_fx(path: Path) -> dict[str, float]:
    with open(path, encoding="utf-8", newline="") as f:
        return {r["currency"]: float(r["per_inr"]) for r in csv.DictReader(l for l in f if not l.startswith("#"))}


def fetch_fx() -> dict[str, float] | None:
    try:
        data = httpx.get(FX_URL, timeout=10).json()
        rates = {k: float(v) for k, v in data["rates"].items() if float(v) > 0}
        return rates if data.get("result") == "success" and len(rates) > 100 else None
    except Exception as e:  # the saved snapshot stays in use
        log.warning("exchange rates not refreshed: %s", type(e).__name__)
        return None


def keep_fx_fresh(apply, every_seconds: float = 86400) -> None:
    """Calls apply(rates) now and once a day, in the background."""
    stop = threading.Event()

    def loop():
        while True:
            rates = fetch_fx()
            if rates:
                apply(rates)
            stop.wait(every_seconds)

    threading.Thread(target=loop, daemon=True, name="fx").start()
