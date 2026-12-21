"""Keep the prices people share when the server restarts.

The free server forgets its own disk on every restart, so shared prices are also written to an outside
database when DATABASE_URL is set (a free PostgreSQL database, for example from Neon). At start the server
reads them back. Without DATABASE_URL nothing is written anywhere else and shared prices last until restart.

Only what store.price_points already holds is kept: item, area, date, price, currency, source type and the
one-way contributor hash. Never a photo, a name, a phone number or a location.
"""

from __future__ import annotations

import logging
import sqlite3
import threading

log = logging.getLogger("pricefair.persist")

COLUMNS = ("item_code", "quality_tier", "region_id", "observed_on", "price_minor", "currency",
           "source_type", "trust", "quality", "contributor", "check_id")

CREATE = """CREATE TABLE IF NOT EXISTS shared_prices (
    item_code TEXT NOT NULL, quality_tier TEXT NOT NULL, region_id TEXT NOT NULL, observed_on TEXT NOT NULL,
    price_minor BIGINT NOT NULL, currency TEXT NOT NULL, source_type TEXT NOT NULL, trust REAL NOT NULL,
    quality REAL NOT NULL, contributor TEXT, check_id TEXT)"""


class Persist:
    """Writes shared prices to an outside database; does nothing when no address is given."""

    def __init__(self, url: str | None):
        self.url = (url or "").strip()
        self.lock = threading.Lock()
        self.db = None
        self.mark = "%s"
        if not self.url:
            return
        try:
            if self.url.startswith("sqlite:///"):  # used by the tests
                self.db = sqlite3.connect(self.url[len("sqlite:///"):], check_same_thread=False)
                self.mark = "?"
            else:
                import psycopg  # only needed when a PostgreSQL address is set
                self.db = psycopg.connect(self.url, autocommit=True, connect_timeout=15)
            self.db.execute(CREATE)
            self._commit()
        except Exception as exc:  # the app still works, it just forgets shared prices on restart
            log.error("Shared-price database not reachable: %s", type(exc).__name__)
            self.db = None

    @property
    def on(self) -> bool:
        return self.db is not None

    def _commit(self):
        if isinstance(self.db, sqlite3.Connection):
            self.db.commit()

    def load_into(self, conn: sqlite3.Connection) -> int:
        """Copy every saved shared price into the server's own database. Returns how many.

        The area rows (with their village or city price level) are made again the first time someone
        checks a bill there (places.ensure_area); until then the prices simply wait.
        """
        if not self.on:
            return 0
        with self.lock:
            rows = self.db.execute(f"SELECT {', '.join(COLUMNS)} FROM shared_prices").fetchall()
        for row in rows:
            rec = dict(zip(COLUMNS, row))
            conn.execute(f"INSERT INTO price_points ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                         [rec[c] for c in COLUMNS])
        conn.commit()
        return len(rows)

    def save(self, points: list[dict]) -> None:
        if not self.on or not points:
            return
        sql = f"INSERT INTO shared_prices ({', '.join(COLUMNS)}) VALUES ({', '.join([self.mark] * len(COLUMNS))})"
        try:
            with self.lock:
                for p in points:
                    self.db.execute(sql, [p[c] for c in COLUMNS])
                self._commit()
        except Exception as exc:
            log.error("Could not save shared prices: %s", type(exc).__name__)

    def confirm(self, check_id: str, trust: float) -> None:
        if not self.on:
            return
        sql = (f"UPDATE shared_prices SET source_type = 'user_bill_confirmed', trust = {self.mark} "
               f"WHERE check_id = {self.mark} AND source_type = 'user_quote'")
        try:
            with self.lock:
                self.db.execute(sql, [trust, check_id])
                self._commit()
        except Exception as exc:
            log.error("Could not confirm shared prices: %s", type(exc).__name__)

