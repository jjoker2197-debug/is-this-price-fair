"""Remember prices found online, and how many searches were used, while the free server sleeps.

The free server forgets its own disk each time it sleeps. When REDIS_URL is set (a free Render Key Value store, see
render.yaml), every online answer is also written there and read back at the next start, so the same item is not
searched twice within two weeks. The store may be emptied by Render at any time: it is a helper, never the only copy
of something that matters, and without it the app works the same but searches more often.

Kept: the item's words, country, currency, price range, links. Never a photo, a place smaller than the country, or a bill.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from datetime import date

from . import store

log = logging.getLogger("pricefair.memory")

KEEP_SECONDS = 14 * 24 * 3600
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
            names = []
            for name in self.db.scan_iter(match="live:*", count=500):
                names.append(name)
                if len(names) >= MOST_LOADED:
                    break
            for i in range(0, len(names), 500):
                for raw in self.db.mget(names[i:i + 500]):
                    if raw:
                        store.put_live(conn, json.loads(raw))
                        n += 1
        except Exception as exc:
            log.error("Could not read remembered prices: %s", type(exc).__name__)
        conn.commit()
        return n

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
