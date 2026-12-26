"""Remember prices found online, prices people shared and how many searches were used, while the free server sleeps.

The free server forgets its own disk each time it sleeps. When REDIS_URL is set (a free Render Key Value store, see
render.yaml), every online answer is also written there and read back at the next start, so the same item is not
searched twice within two weeks. The store may be emptied by Render at any time: it is a helper, never the only copy
of something that matters, and without it the app works the same but searches more often.

Kept for a found price: the item's words, country, currency, price range, links. Kept for a shared price, only after the
person's clear yes: what store.price_points holds (item code, area, date, price, one-way contributor hash). Never a photo,
a name, or the text of a bill.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from datetime import date

from . import store
from .persist import COLUMNS

log = logging.getLogger("pricefair.memory")

KEEP_SECONDS = 14 * 24 * 3600
KEEP_SHARED_SECONDS = 190 * 24 * 3600  # a little longer than the 180 days a shared price counts
MOST_LOADED = 20_000


class Memory:
    def __init__(self, url: str | None = None, client=None, tries: int = 2):
        self.db = client
        if client is None and (url or "").strip():
            import redis  # only needed when the store is set
            self.db = redis.Redis.from_url(url.strip(), decode_responses=True, socket_timeout=3, socket_connect_timeout=3)
        self.on = False
        for left in reversed(range(tries if self.db is not None else 0)):
            try:
                self.db.ping()
                self.on = True
                break
            except Exception as exc:  # the store may still be starting
                log.warning("Price store not reachable: %s", type(exc).__name__)
                if left:
                    time.sleep(2)

    def load_into(self, conn: sqlite3.Connection) -> int:
        """Copy every remembered online answer into the server's own database. Returns how many."""
        if not self.on:
            return 0
        n = 0
        try:
            for answer in self.every("live:*"):
                store.put_live(conn, answer)
                n += 1
        except Exception as exc:
            log.error("Could not read remembered prices: %s", type(exc).__name__)
        conn.commit()
        return n

    def every(self, pattern: str):
        """Everything kept under names like this."""
        names = []
        for name in self.db.scan_iter(match=pattern, count=500):
            names.append(name)
            if len(names) >= MOST_LOADED:
                break
        for i in range(0, len(names), 500):
            for raw in self.db.mget(names[i:i + 500]):
                if raw:
                    yield json.loads(raw)

    def save(self, answers: list[dict]) -> None:
        if not self.on:
            return
        try:
            for a in answers:
                self.db.set(f"live:{a['country']}:{a['currency']}:{a['key']}", json.dumps(a, ensure_ascii=False), ex=KEEP_SECONDS)
        except Exception as exc:
            log.error("Could not remember prices: %s", type(exc).__name__)

    def searches(self, day: date) -> tuple[int, int]:
        """(used this month, used this day)."""
        if not self.on:
            return 0, 0
        try:
            month, today = self.db.mget([f"searches:{day:%Y-%m}", f"searches:{day}"])
            return int(month or 0), int(today or 0)
        except Exception as exc:
            log.error("Could not read the search count: %s", type(exc).__name__)
            return 0, 0

    def count_search(self, day: date) -> None:
        if not self.on:
            return
        try:
            for name, days in ((f"searches:{day:%Y-%m}", 40), (f"searches:{day}", 2)):
                self.db.incr(name)
                self.db.expire(name, days * 24 * 3600)
        except Exception as exc:
            log.error("Could not count a search: %s", type(exc).__name__)


class SharedMemory:
    """Keeps shared prices in the same store: what persist.Persist does, for when there is no outside database.

    All prices of one check are kept under one name, so saving a check twice never counts it twice.
    """

    def __init__(self, memory: Memory):
        self.memory = memory

    @property
    def on(self) -> bool:
        return self.memory.on

    def load_into(self, conn: sqlite3.Connection) -> int:
        if not self.on:
            return 0
        n = 0
        try:
            for points in self.memory.every("shared:*"):
                conn.executemany(f"INSERT INTO price_points ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                                 [[p[c] for c in COLUMNS] for p in points])
                n += len(points)
        except Exception as exc:
            log.error("Could not read shared prices: %s", type(exc).__name__)
        conn.commit()
        return n

    def save(self, points: list[dict]) -> None:
        """points: all shared prices of one check (store.points_of_check)."""
        if not self.on or not points:
            return
        try:
            self.memory.db.set(f"shared:{points[0]['check_id']}", json.dumps(points), ex=KEEP_SHARED_SECONDS)
        except Exception as exc:
            log.error("Could not save shared prices: %s", type(exc).__name__)

    def confirm(self, check_id: str, trust: float) -> None:
        """The person paid what was quoted: that check's prices count fully from now on."""
        if not self.on:
            return
        try:
            raw = self.memory.db.mget([f"shared:{check_id}"])[0]
        except Exception as exc:
            log.error("Could not confirm shared prices: %s", type(exc).__name__)
            return
        if raw:
            self.save([{**p, "source_type": "user_bill_confirmed", "trust": trust} if p["source_type"] == "user_quote" else p
                       for p in json.loads(raw)])
