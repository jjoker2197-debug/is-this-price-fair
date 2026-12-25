"""Starting price data, loaded each time the server starts.

1. REAL prices posted online in India (data/real_prices.csv): one row per source with the lowest and highest
   price it showed, its link and the date it was checked. Stored as source_type 'published'.
2. World Bank price levels (data/price_levels.csv), so every other country starts from India's prices turned
   into its own money. Those ranges are labelled "estimate" (store.estimate).
3. THE WORLD GUIDE (data/world_guide.txt): usual ranges for everyday items of every bill type, and a usual price
   for repair items without a collected price (data/demo_base_prices.csv). Written estimates, labelled "estimate".
4. DEMO regions ("Demo City", "Demo Village"): made-up places and prices for testing, labelled "demo".

Bills people share (source types user_*) are never touched here.
"""

from __future__ import annotations

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

from . import store
from .guide import default_scale, load_fx, load_guide
from .taxonomy import Catalogue

DEMO_REGIONS = [
    # id, name, parent, adjust (price level relative to parent)
    ("demo-country", "Demo Country", None, 1.0),
    ("demo-state", "Demo State", "demo-country", 1.0),
    ("demo-city", "Demo City", "demo-state", 1.1),
    ("demo-village", "Demo Village", "demo-state", 0.85),
    # India as a whole: every Indian state, district, city and village borrows from here (see places.py).
    ("geo:in", "IN", None, 1.0),
]
# How many demo points each region gets per item: a covered state, a growing city, a thin village.
POINTS_PER_REGION = {"demo-state": 25, "demo-city": 12, "demo-village": 2}

# Each published item gets about this many points, shared equally between its sources, so one source
# never outweighs another and an item with real prices is as well covered as a demo item was.
PUBLISHED_POINTS_PER_ITEM = 30
PUBLISHED_MIN_PER_SOURCE = 6


def _rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(line for line in f if not line.startswith("#")))


def real_item_codes(real_csv: Path) -> set[str]:
    return {r["item_code"] for r in _rows(real_csv)} if real_csv.exists() else set()


def seed_published(conn, real_csv: Path, region_id: str = "geo:in", currency: str = "INR", today: date | None = None) -> int:
    """Turn each source's lowest..highest price into evenly spread points (geometric steps)."""
    today = today or date.today()
    if not store.region_exists(conn, region_id):
        store.add_region(conn, region_id, region_id[4:].upper(), None, 1.0)
    by_item: dict[str, list[dict]] = {}
    for row in _rows(real_csv):
        by_item.setdefault(row["item_code"], []).append(row)
    count = 0
    for code, sources in by_item.items():
        per_source = max(PUBLISHED_MIN_PER_SOURCE, math.ceil(PUBLISHED_POINTS_PER_ITEM / len(sources)))
        for src in sources:
            low, high = float(src["low"]) * 100, float(src["high"]) * 100
            for i in range(per_source):
                price = low * (high / low) ** (i / (per_source - 1))
                store.add_point(conn, item_code=code, region_id=region_id, price_minor=max(1, round(price)),
                                currency=currency, source_type="published", observed_on=today)
                count += 1
            conn.execute("INSERT INTO price_refs (item_code, region_id, source, url, checked_on) VALUES (?, ?, ?, ?, ?)",
                         (code, region_id, src["source"], src["url"] or None, src["checked_on"] or None))
    return count


def load_price_levels(conn, levels_csv: Path) -> int:
    rows = [(r["country_code"], r["currency"], float(r["per_rupee"]), int(r["year"])) for r in _rows(levels_csv)]
    store.set_price_levels(conn, rows)
    return len(rows)


def seed_demo(conn, base_prices_csv: Path, currency: str = "INR", today: date | None = None, rng_seed: int = 42) -> int:
    """Made-up prices for the made-up demo regions only."""
    today = today or date.today()
    rnd = random.Random(rng_seed)
    for region_id, name, parent, adjust in DEMO_REGIONS:
        store.add_region(conn, region_id, name, parent, adjust)
    adjust_of = {r[0]: r[3] for r in DEMO_REGIONS}
    count = 0
    for row in _rows(base_prices_csv):
        base_minor = float(row["base_price_major"]) * 100
        for region_id, n in POINTS_PER_REGION.items():
            level = adjust_of[region_id] * (adjust_of["demo-state"] if region_id.startswith("demo-") and region_id != "demo-state" else 1.0)
            for _ in range(n):
                price = base_minor * level * math.exp(rnd.gauss(0, 0.18))  # about +/-18% spread
                store.add_point(
                    conn, item_code=row["item_code"], region_id=region_id, price_minor=max(1, int(price)),
                    currency=currency, source_type="demo",
                    observed_on=today - timedelta(days=rnd.randint(0, 170)),
                )
                count += 1
    conn.commit()
    return count


GUIDE_POINTS = 20                       # points per guide item, evenly spread over its range
USUAL_LOW, USUAL_HIGH = 0.7, 1.4        # the range around a repair item's single usual price


def _spread(low: float, high: float, n: int) -> list[float]:
    low, high = max(low, 0.01), max(high, 0.01)
    return [low * (high / low) ** (i / (n - 1)) for i in range(n)]


def seed_guide(conn, data_dir: Path, today: date | None = None) -> int:
    """The world guide as India's starting ranges, plus every item's scale for other countries."""
    day = (today or date.today()).isoformat()
    guide = load_guide(data_dir / "world_guide.txt")
    ranges = {item.code: (low, high) for item, low, high, _ in guide if item.unit != "percent"}
    scales = {item.code: scale for item, _, _, scale in guide}
    collected = real_item_codes(data_dir / "real_prices.csv")
    usual = {r["item_code"]: float(r["base_price_major"]) for r in _rows(data_dir / "demo_base_prices.csv")}
    for item in Catalogue.load(data_dir / "catalogue.csv").items:
        scales[item.code] = default_scale(item)
        if item.code in usual and item.code not in collected:
            ranges[item.code] = (usual[item.code] * USUAL_LOW, usual[item.code] * USUAL_HIGH)
    trust = store.SOURCE_TRUST["guide"]
    conn.executemany(
        """INSERT INTO price_points (item_code, region_id, observed_on, price_minor, currency, source_type, trust)
           VALUES (?, 'geo:in', ?, ?, 'INR', 'guide', ?)""",
        [(code, day, max(1, round(p * 100)), trust) for code, (low, high) in ranges.items()
         for p in _spread(low, high, GUIDE_POINTS)])
    store.set_scales(conn, scales)
    return len(ranges)


def seed_all(conn, data_dir: Path, demo: bool = True, today: date | None = None) -> dict:
    """Replace the starting data (published, demo, price levels) and keep every price people shared."""
    conn.execute("DELETE FROM price_points WHERE source_type IN ('published', 'demo', 'guide')")
    conn.execute("DELETE FROM price_refs")
    real_csv = data_dir / "real_prices.csv"
    counts = {"published": 0, "demo": 0, "price_levels": 0, "guide": 0}
    if not store.region_exists(conn, "geo:in"):
        store.add_region(conn, "geo:in", "IN", None, 1.0)
    if real_csv.exists():
        counts["published"] = seed_published(conn, real_csv, today=today)
    if (data_dir / "price_levels.csv").exists():
        counts["price_levels"] = load_price_levels(conn, data_dir / "price_levels.csv")
    store.set_fx(conn, load_fx(data_dir / "fx_rates.csv"))
    counts["guide"] = seed_guide(conn, data_dir, today)
    if demo:
        counts["demo"] = seed_demo(conn, data_dir / "demo_base_prices.csv", today=today)
    conn.commit()
    return counts
