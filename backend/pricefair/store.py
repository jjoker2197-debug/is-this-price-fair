"""Price data storage. SQLite for the free pilot; the same tables move to PostgreSQL later.

Money is always integer minor units plus a currency code. No personal data is stored here:
a contributor is a one-way hash, and regions are districts, not addresses.
"""

from __future__ import annotations

import hashlib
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
    source_type TEXT NOT NULL,          -- user_bill_confirmed | user_quote | official | survey | catalogue | demo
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
    "catalogue": 0.7,
    "user_quote": 0.6,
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


def _points(conn, item_code, region_id, currency, today, window_days, quality_tier) -> list[PricePoint]:
    sql = """SELECT price_minor, observed_on, trust, quality, contributor FROM price_points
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
    return out


@dataclass
class CellEstimate:
    range: FairRange
    local_n: int
    borrowed_n_eff: float  # effective points that came from parent regions


def estimate(
    conn: sqlite3.Connection, item_code: str, region_id: str, currency: str,
    today: date | None = None, window_days: int = 180, quality_tier: str = "unknown",
) -> CellEstimate | None:
    """Fair range for an item in a region, blending up the region chain (blueprint section 10.5)."""
    today = today or date.today()
    chain = region_chain(conn, region_id)
    if not chain:
        return None
    top_down = list(reversed(chain))
    parent_range: FairRange | None = None
    borrowed = 0.0
    # Walk from the top region down to the local one, blending at each level.
    # A region's `adjust` is its price level relative to its parent (for example 0.8 for a village).
    for idx, region in enumerate(top_down):
        local = fair_range(_points(conn, item_code, region["id"], currency, today, window_days, quality_tier))
        adjust = region["adjust"] if idx > 0 else 1.0
        blended = blend(local, parent_range, adjust=adjust)
        if idx == len(top_down) - 1:
            if blended is None:
                return None
            return CellEstimate(range=blended, local_n=local.n if local else 0, borrowed_n_eff=borrowed)
        if local is not None:
            borrowed += local.n_eff
        parent_range = blended
    return None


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


def confirm_quote_points(conn, check_id: str) -> int:
    """The user paid what was quoted: upgrade that check's quote points to confirmed-bill trust."""
    cur = conn.execute(
        "UPDATE price_points SET source_type = 'user_bill_confirmed', trust = ? WHERE check_id = ? AND source_type = 'user_quote'",
        (SOURCE_TRUST["user_bill_confirmed"], check_id),
    )
    return cur.rowcount
