"""Load DEMO price data so the app has something to compare against before real bills arrive.

WARNING: every price created here is a made-up placeholder for testing the software.
It is NOT real market data. Delete it (source_type = 'demo') before any public launch and
replace it with collected bills, field surveys and official price lists.
"""

from __future__ import annotations

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

from . import store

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
POINTS_PER_REGION = {"demo-state": 25, "demo-city": 12, "demo-village": 2, "geo:in": 25}


def seed_demo(conn, base_prices_csv: Path, currency: str = "INR", today: date | None = None, rng_seed: int = 42) -> int:
    today = today or date.today()
    rnd = random.Random(rng_seed)
    for region_id, name, parent, adjust in DEMO_REGIONS:
        store.add_region(conn, region_id, name, parent, adjust)
    adjust_of = {r[0]: r[3] for r in DEMO_REGIONS}
    count = 0
    with open(base_prices_csv, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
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
