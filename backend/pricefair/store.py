"""Price data storage. SQLite for the free pilot; the same tables move to PostgreSQL later.

Money is always integer minor units plus a currency code. No personal data is stored here:
a contributor is a one-way hash, and regions are districts, not addresses.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from .engine import FairRange, PricePoint, blend, fair_range

SCHEMA = """
CREATE TABLE IF NOT EXISTS regions (
    id TEXT PRIMARY KEY,
    parent_id TEXT REFERENCES regions(id),
    name TEXT NOT NULL,
    adjust REAL NOT NULL DEFAULT 1.0   -- price level relative to the parent region
);
CREATE TABLE IF NOT EXISTS price_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_code TEXT NOT NULL,
    quality_tier TEXT NOT NULL DEFAULT 'unknown',
    region_id TEXT NOT NULL REFERENCES regions(id),
    observed_on TEXT NOT NULL,          -- ISO date
    price_minor INTEGER NOT NULL CHECK (price_minor > 0),
    currency TEXT NOT NULL,
    source_type TEXT NOT NULL,          -- user_bill_confirmed | user_quote | published | official | survey | catalogue | demo
    trust REAL NOT NULL,
    quality REAL NOT NULL DEFAULT 1.0,
    contributor TEXT,                   -- one-way hash, never a name or phone number
    check_id TEXT,
    excluded INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_points_cell ON price_points (item_code, region_id, observed_on);
CREATE TABLE IF NOT EXISTS checks (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    region_id TEXT NOT NULL,
    currency TEXT NOT NULL,
    total_minor INTEGER,
    verdict TEXT
);
CREATE TABLE IF NOT EXISTS price_refs (   -- where a published price came from, shown to the user
    item_code TEXT NOT NULL,
    region_id TEXT NOT NULL,
    source TEXT NOT NULL,
    url TEXT,
    checked_on TEXT
);
CREATE TABLE IF NOT EXISTS price_levels (  -- World Bank price level: a rupee's worth of spending in local money
    country_code TEXT PRIMARY KEY,
    currency TEXT NOT NULL,
    per_rupee REAL NOT NULL,
    year INTEGER
);
CREATE TABLE IF NOT EXISTS fx_rates (      -- market exchange rate: what one rupee buys
    currency TEXT PRIMARY KEY,
    per_inr REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS item_scale (    -- how strongly an item's price follows local living costs (guide.py)
    item_code TEXT PRIMARY KEY,
    scale REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS live_prices (   -- prices found online for one bill line in one country (research.py)
    key TEXT NOT NULL,
    country TEXT NOT NULL,
    currency TEXT NOT NULL,
    low REAL, typical REAL, high REAL,     -- major units; NULL when the search found nothing usable
    sources TEXT NOT NULL,                 -- JSON [{source, url, price}]
    checked_at TEXT NOT NULL,
    PRIMARY KEY (key, country, currency)
);
CREATE TABLE IF NOT EXISTS pending_lines (  -- a checked bill's prices, kept 2 days in case the person says "I paid this"
    check_id TEXT NOT NULL,
    item_code TEXT NOT NULL,
    quality_tier TEXT NOT NULL,
    region_id TEXT NOT NULL,
    price_minor INTEGER NOT NULL,
    currency TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outcomes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    check_id TEXT NOT NULL REFERENCES checks(id),
    final_paid_minor INTEGER,
    satisfaction INTEGER,
    created_at TEXT NOT NULL
);
"""

SOURCE_TRUST = {
    "user_bill_confirmed": 1.0,
    "official": 0.9,
    "survey": 0.9,
    "partner": 0.9,
    "published": 0.9,   # a price posted online by a shop, clinic or service (real_prices.csv)
    "catalogue": 0.7,
    "user_quote": 0.6,
    "guide": 0.9,       # the world price guide: written estimates (world_guide.txt)
    "demo": 0.8,
}


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def hash_contributor(raw_id: str) -> str:
    return hashlib.sha256(("pricefair:" + raw_id).encode()).hexdigest()[:24]


def add_region(conn: sqlite3.Connection, region_id: str, name: str, parent_id: str | None = None, adjust: float = 1.0) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO regions (id, parent_id, name, adjust) VALUES (?, ?, ?, ?)",
        (region_id, parent_id, name, adjust),
    )


def region_exists(conn: sqlite3.Connection, region_id: str) -> bool:
    return conn.execute("SELECT 1 FROM regions WHERE id = ?", (region_id,)).fetchone() is not None


def region_chain(conn: sqlite3.Connection, region_id: str) -> list[sqlite3.Row]:
    """The region and its parents, most local first."""
    chain, seen, current = [], set(), region_id
    while current and current not in seen:
        seen.add(current)
        row = conn.execute("SELECT * FROM regions WHERE id = ?", (current,)).fetchone()
        if row is None:
            break
        chain.append(row)
        current = row["parent_id"]
    return chain


def add_point(
    conn: sqlite3.Connection, *, item_code: str, region_id: str, price_minor: int, currency: str,
    source_type: str, observed_on: date | None = None, quality_tier: str = "unknown",
    contributor: str | None = None, check_id: str | None = None, quality: float = 1.0,
) -> None:
    conn.execute(
        """INSERT INTO price_points (item_code, quality_tier, region_id, observed_on, price_minor, currency,
               source_type, trust, quality, contributor, check_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            item_code, quality_tier, region_id, (observed_on or date.today()).isoformat(), price_minor,
            currency, source_type, SOURCE_TRUST.get(source_type, 0.5), quality, contributor, check_id,
        ),
    )


def _points(conn, item_code, region_id, currency, today, window_days, quality_tier, sources: set | None = None) -> list[PricePoint]:
    sql = """SELECT price_minor, observed_on, trust, quality, contributor, source_type FROM price_points
             WHERE item_code = ? AND region_id = ? AND currency = ? AND excluded = 0
               AND julianday(?) - julianday(observed_on) BETWEEN 0 AND ?"""
    args: list = [item_code, region_id, currency, today.isoformat(), window_days]
    if quality_tier and quality_tier != "unknown":
        sql += " AND quality_tier IN (?, 'unknown')"
        args.append(quality_tier)
    out = []
    for row in conn.execute(sql, args):
        age = (today - date.fromisoformat(row["observed_on"])).days
        out.append(PricePoint(row["price_minor"], age, row["trust"], row["quality"], row["contributor"]))
        if sources is not None:
            sources.add(row["source_type"])
    return out


@dataclass
class CellEstimate:
    range: FairRange
    local_n: int
    borrowed_n_eff: float  # effective points that came from parent regions
    sources: frozenset = frozenset()  # source types behind the range; "estimate" = converted from India's prices
    country: str | None = None        # the area whose published sources back the range (for showing the links)

    @property
    def kind(self) -> str:
        """What the range rests on, for the label next to it: demo | local | estimate | real."""
        if "demo" in self.sources:
            return "demo"
        if any(s.startswith("user_") for s in self.sources):
            return "local"
        if "estimate" in self.sources or "guide" in self.sources:
            return "estimate"
        return "real"


# A price converted from another country is a rough guide: widen it so a fair price is not called high.
ESTIMATE_LOW, ESTIMATE_HIGH = 0.7, 1.5
ESTIMATE_WEIGHT = 0.8  # the converted prices count a little less than the same prices at home
HOME = "geo:in"
POSTED_BAND = (0.10, 0.90)  # quantiles for prices posted online by many shops (see engine.fair_range)        # the country with collected prices; others are converted from it


LEVEL_IF_UNKNOWN = 1.5   # price level against India, for the few countries the World Bank file leaves out


def native_currency(conn, country: str) -> str | None:
    row = conn.execute("SELECT currency FROM price_levels WHERE country_code = ?", (country,)).fetchone()
    if row:
        return row["currency"]
    from .places import CURRENCY  # here, because places.py imports this module
    return CURRENCY.get(country)


def conversion(conn, item_code: str, country: str, currency: str) -> float | None:
    """What India's price for an item is multiplied by in another country: exchange rate x price level ^ scale.

    A phone costs about the same everywhere (scale near 0); a meal follows living costs (near 1); a doctor or a
    plumber rises faster than living costs in rich countries (near 2).
    """
    rates = dict(conn.execute("SELECT currency, per_inr FROM fx_rates WHERE currency IN (?, ?)",
                              (currency, native_currency(conn, country) or "")).fetchall())
    fx = rates.get(currency)
    if fx is None:
        return None
    if country == HOME[4:].upper():
        return fx
    row = conn.execute("SELECT currency, per_rupee FROM price_levels WHERE country_code = ?", (country,)).fetchone()
    native_fx = rates.get(row["currency"]) if row else None
    level = row["per_rupee"] / native_fx if native_fx else LEVEL_IF_UNKNOWN
    scale = conn.execute("SELECT scale FROM item_scale WHERE item_code = ?", (item_code,)).fetchone()
    return fx * level ** (scale["scale"] if scale else 1.0)


def _converted(conn, item_code: str, top_region: str, currency: str, today: date, window_days: int) -> CellEstimate | None:
    """India's range for an item in another country, or in another currency."""
    if not top_region.startswith("geo:") or "/" in top_region or (top_region == HOME and currency == "INR"):
        return None
    factor = conversion(conn, item_code, top_region[4:].upper(), currency)
    if factor is None:
        return None
    home = estimate(conn, item_code, HOME, "INR", today, window_days, convert=False)
    if home is None:
        return None
    r = home.range
    if top_region == HOME:  # same place, other money: nothing is guessed except the exchange rate
        return CellEstimate(FairRange(r.low * factor, r.typical * factor, r.high * factor, 0, 0.0, r.spread), 0,
                            r.n_eff + home.borrowed_n_eff, home.sources, HOME)
    rng = FairRange(r.low * factor * ESTIMATE_LOW, r.typical * factor, r.high * factor * ESTIMATE_HIGH, 0, 0.0, r.spread)
    sources = {"estimate"} | ({"demo"} if "demo" in home.sources else set())
    return CellEstimate(rng, 0, (r.n_eff + home.borrowed_n_eff) * ESTIMATE_WEIGHT, frozenset(sources), HOME)


def estimate(
    conn: sqlite3.Connection, item_code: str, region_id: str, currency: str,
    today: date | None = None, window_days: int = 180, quality_tier: str = "unknown", convert: bool = True,
) -> CellEstimate | None:
    """Fair range for an item in a region, blending up the region chain (blueprint section 10.5).

    A country with no prices of its own starts from India's prices converted by its price level, and every
    bill people share there pulls the range toward what is really paid.
    """
    today = today or date.today()
    chain = region_chain(conn, region_id)
    if not chain:
        return None
    top_down = list(reversed(chain))
    sources: set = set()
    parent_range: FairRange | None = None
    borrowed = 0.0
    backing = None
    if convert:
        start = _converted(conn, item_code, top_down[0]["id"], currency, today, window_days)
        if start is not None:
            parent_range, borrowed, backing = start.range, start.borrowed_n_eff, start.country
            sources |= start.sources
    # Walk from the top region down to the local one, blending at each level.
    # A region's `adjust` is its price level relative to its parent (for example 0.8 for a village).
    for idx, region in enumerate(top_down):
        found: set = set()
        pts = _points(conn, item_code, region["id"], currency, today, window_days, quality_tier, found)
        band = (0.0, 1.0) if found == {"guide"} else POSTED_BAND if found and found <= {"published", "guide"} else (0.25, 0.75)
        local = fair_range(pts, *band)
        sources |= found
        if "published" in found:
            backing = region["id"]
        adjust = region["adjust"] if idx > 0 else 1.0
        blended = blend(local, parent_range, adjust=adjust)
        if idx == len(top_down) - 1:
            if blended is None:
                return None
            return CellEstimate(range=blended, local_n=local.n if local else 0, borrowed_n_eff=borrowed,
                                sources=frozenset(sources), country=backing)
        if local is not None:
            borrowed += local.n_eff
        parent_range = blended
    return None


def refs(conn, item_code: str, region_id: str | None, limit: int = 3) -> list[dict]:
    """Up to `limit` published sources for an item, for the 'where this comes from' links."""
    if not region_id:
        return []
    rows = conn.execute("SELECT source, url, checked_on FROM price_refs WHERE item_code = ? AND region_id = ? LIMIT ?",
                        (item_code, region_id, limit))
    return [dict(r) for r in rows]


def set_price_levels(conn, rows: list[tuple[str, str, float, int]]) -> None:
    conn.execute("DELETE FROM price_levels")
    conn.executemany("INSERT INTO price_levels (country_code, currency, per_rupee, year) VALUES (?, ?, ?, ?)", rows)


def set_fx(conn, rates: dict[str, float]) -> None:
    conn.executemany("INSERT OR REPLACE INTO fx_rates (currency, per_inr) VALUES (?, ?)", list(rates.items()))


def set_scales(conn, scales: dict[str, float]) -> None:
    conn.executemany("INSERT OR REPLACE INTO item_scale (item_code, scale) VALUES (?, ?)", list(scales.items()))


def save_live(conn, key: str, country: str, currency: str, found: dict | None) -> dict:
    """Keep one online answer, also an empty one. Returns what was kept, so it can be remembered elsewhere too."""
    f = found or {}
    answer = {"key": key, "country": country, "currency": currency, "low": f.get("low"), "typical": f.get("typical"),
              "high": f.get("high"), "sources": f.get("sources", []), "checked_at": datetime.now(timezone.utc).isoformat()}
    put_live(conn, answer)
    return answer


def put_live(conn, a: dict) -> None:
    conn.execute("INSERT OR REPLACE INTO live_prices VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (a["key"], a["country"], a["currency"], a["low"], a["typical"], a["high"], json.dumps(a["sources"]), a["checked_at"]))


def get_live(conn, key: str, country: str, currency: str, max_age_days: int = 14) -> dict | None:
    """The last online search for a line, found or not; None when it was never searched or is too old."""
    row = conn.execute("""SELECT * FROM live_prices WHERE key = ? AND country = ? AND currency = ?
                          AND julianday('now') - julianday(checked_at) <= ?""", (key, country, currency, max_age_days)).fetchone()
    return None if row is None else {**dict(row), "sources": json.loads(row["sources"])}


def save_check(conn, check_id: str, region_id: str, currency: str, total_minor: int, verdict: str) -> None:
    conn.execute(
        "INSERT INTO checks (id, created_at, region_id, currency, total_minor, verdict) VALUES (?, ?, ?, ?, ?, ?)",
        (check_id, datetime.now(timezone.utc).isoformat(), region_id, currency, total_minor, verdict),
    )


def get_check(conn, check_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM checks WHERE id = ?", (check_id,)).fetchone()


def save_outcome(conn, check_id: str, final_paid_minor: int | None, satisfaction: int | None) -> None:
    conn.execute(
        "INSERT INTO outcomes (check_id, final_paid_minor, satisfaction, created_at) VALUES (?, ?, ?, ?)",
        (check_id, final_paid_minor, satisfaction, datetime.now(timezone.utc).isoformat()),
    )


def add_pending(conn, check_id: str, item_code: str, quality_tier: str, region_id: str, price_minor: int, currency: str) -> None:
    conn.execute("INSERT INTO pending_lines VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (check_id, item_code, quality_tier, region_id, price_minor, currency, datetime.now(timezone.utc).isoformat()))


def share_paid(conn, check_id: str, contributor: str) -> list[dict]:
    """The person paid this bill and agreed to share it: its prices become confirmed points. Returns them."""
    if conn.execute("SELECT 1 FROM price_points WHERE check_id = ?", (check_id,)).fetchone():
        return []  # shared already (sharing was on, or the button was pressed twice)
    rows = conn.execute("SELECT * FROM pending_lines WHERE check_id = ?", (check_id,)).fetchall()
    added = []
    for r in rows:
        add_point(conn, item_code=r["item_code"], region_id=r["region_id"], price_minor=r["price_minor"],
                  currency=r["currency"], source_type="user_bill_confirmed", quality_tier=r["quality_tier"],
                  contributor=contributor, check_id=check_id)
    conn.execute("DELETE FROM pending_lines WHERE check_id = ?", (check_id,))
    return points_of_check(conn, check_id)


def points_of_check(conn, check_id: str) -> list[dict]:
    cols = "item_code, quality_tier, region_id, observed_on, price_minor, currency, source_type, trust, quality, contributor, check_id"
    return [dict(r) for r in conn.execute(f"SELECT {cols} FROM price_points WHERE check_id = ?", (check_id,))]


def forget_old_pending(conn, days: int = 2) -> None:
    conn.execute("DELETE FROM pending_lines WHERE julianday('now') - julianday(created_at) > ?", (days,))


def confirm_quote_points(conn, check_id: str) -> int:
    """The user paid what was quoted: upgrade that check's quote points to confirmed-bill trust."""
    cur = conn.execute(
        "UPDATE price_points SET source_type = 'user_bill_confirmed', trust = ? WHERE check_id = ? AND source_type = 'user_quote'",
        (SOURCE_TRUST["user_bill_confirmed"], check_id),
    )
    return cur.rowcount
