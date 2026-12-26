"""Prices found online and the search count outlive a server that goes to sleep."""

import fnmatch
import json
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from pricefair.api import create_app
from pricefair.memory import KEEP_SECONDS, KEEP_SHARED_SECONDS, Memory
from pricefair.research import MONTHLY_SEARCHES, Researcher

PAGES = [{"url": "https://a.example/", "content": "One session ₹800"}, {"url": "https://b.example/", "content": "₹1,000 per session"}]
BILL = {"rows": ["Zorbing session 950"], "region_id": "geo:city:IN|Goa|Panaji", "currency": "INR"}


class FakeStore:
    """The few Redis commands the app uses."""

    def __init__(self):
        self.data, self.life = {}, {}

    def ping(self): return True
    def set(self, k, v, ex=None): self.data[k], self.life[k] = v, ex
    def mget(self, names): return [self.data.get(n) for n in names]
    def scan_iter(self, match, count): return [k for k in self.data if fnmatch.fnmatch(k, match)]
    def incr(self, k): self.data[k] = str(int(self.data.get(k, 0)) + 1)
    def expire(self, k, s): self.life[k] = s


class Down(FakeStore):
    def ping(self): raise ConnectionError


class Breaks(FakeStore):
    def set(self, *a, **k): raise ConnectionError
    def incr(self, k): raise ConnectionError


def server(db, calls):
    def answer(request):
        calls.append(request)
        return httpx.Response(200, json={"results": PAGES})
    memory = Memory(client=db, tries=1)
    web = httpx.Client(transport=httpx.MockTransport(answer))
    return TestClient(create_app(":memory:", demo=False, memory=memory, researcher=Researcher(key="k", client=web, memory=memory)))


def test_a_found_price_is_still_known_after_the_server_slept():
    db, calls = FakeStore(), []
    first = server(db, calls)
    assert first.post("/v1/research", json=BILL).json()["lines"][0]["basis"]["kind"] == "live"
    assert len(calls) == 1
    awake = server(db, calls)  # a new, empty server
    health = awake.get("/health").json()
    assert health["found_prices_kept"] and health["found_prices_reloaded"] == 1 and health["searches_this_month"] == 1
    line = awake.post("/v1/check", json=BILL).json()["lines"][0]
    assert line["basis"]["kind"] == "live" and line["verdict"] == "fair" and len(line["basis"]["sources"]) == 2
    awake.post("/v1/research", json=BILL)
    assert len(calls) == 1  # not searched again


def test_only_the_words_the_country_and_prices_are_kept():
    db = FakeStore()
    server(db, []).post("/v1/research", json={**BILL, "rows": ["Shree Ganesh Adventures", *BILL["rows"], "Phone 9812345678"]})
    kept = [k for k in db.data if k.startswith("live:")]
    assert kept and all(db.life[k] == KEEP_SECONDS for k in kept)
    text = json.dumps([k + db.data[k] for k in kept], ensure_ascii=False)
    assert "Panaji" not in text and "9812345678" not in text and "950" not in text


@pytest.mark.parametrize("db", [Down(), Breaks(), None])
def test_without_the_store_everything_still_works(db):
    calls = []
    line = server(db, calls).post("/v1/research", json=BILL).json()["lines"][0]
    assert line["basis"]["kind"] == "live" and len(calls) == 1


def test_the_month_never_runs_out():
    r = Researcher(key="k", memory=Memory(client=FakeStore()))
    total = 0
    for day in range(1, 32):  # every day as busy as allowed
        r._day, r._used = date(2027, 1, day), 0
        today = r._limit()
        assert today > 0 or day > 25
        r._used, r._used_month, total = today, r._used_month + today, total + today
        assert r._limit() == today  # using searches does not change today's limit
    assert 32 < Researcher(key="k", memory=Memory(client=FakeStore()))._limit() and total <= MONTHLY_SEARCHES
    assert Researcher(key="k")._limit() == 32  # without a remembered count: the safe number


SHARED = {"region_id": "geo:village:IN|Punjab|Sangrur Tahsil|Andheri", "currency": "INR", "rows": ["CBC test 300", "Wheel alignment 550"]}


def paid(c, res, **more):
    return c.post(f"/v1/checks/{res['check_id']}/outcome", json={"paid_as_quoted": True, "device_id": "phone-1", **more}).json()


def test_a_shared_price_is_still_known_after_the_server_slept():
    db = FakeStore()
    c = server(db, [])
    res = c.post("/v1/check", json=SHARED).json()
    assert not [k for k in db.data if k.startswith("shared:")]  # nothing leaves the check without a yes
    assert paid(c, res, share=True)["shared"] == 2 and paid(c, res, share=True)["shared"] == 0
    kept = [k for k in db.data if k.startswith("shared:")]
    assert len(kept) == 1 and db.life[kept[0]] == KEEP_SHARED_SECONDS and "phone-1" not in db.data[kept[0]]
    awake = server(db, [])
    health = awake.get("/health").json()
    assert health["shared_prices_kept"] is True and health["shared_prices"] == 2
    line = awake.post("/v1/check", json=SHARED).json()["lines"][0]
    assert line["basis"]["local_points"] == 1 and line["basis"]["kind"] == "local"
    assert server(db, []).get("/health").json()["shared_prices"] == 2  # waking up again never counts it twice


def test_a_quote_that_was_paid_stays_confirmed_after_the_server_slept():
    db = FakeStore()
    c = server(db, [])
    res = c.post("/v1/check", json={**SHARED, "contribute": True, "device_id": "phone-1"}).json()
    key = next(k for k in db.data if k.startswith("shared:"))
    assert {p["source_type"] for p in json.loads(db.data[key])} == {"user_quote"}
    assert paid(c, res)["confirmed_points"] == 2
    assert {(p["source_type"], p["trust"]) for p in json.loads(db.data[key])} == {("user_bill_confirmed", 1.0)}
    assert server(db, []).get("/health").json()["shared_prices"] == 2


@pytest.mark.parametrize("db", [Down(), Breaks()])
def test_sharing_works_when_the_store_is_down(db):
    c = server(db, [])
    assert paid(c, c.post("/v1/check", json=SHARED).json(), share=True)["shared"] == 2
