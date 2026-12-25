"""Real prices posted online (India), World Bank estimates (everywhere else) and the label on each range."""

import csv
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pricefair import store
from pricefair.api import create_app
from pricefair.seed import seed_all, real_item_codes

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    return TestClient(create_app(str(tmp_path_factory.mktemp("db") / "t.db"), demo=True))


def test_real_prices_file_is_clean():
    rows = [r for r in csv.DictReader(l for l in open(DATA / "real_prices.csv", encoding="utf-8") if not l.startswith("#"))]
    codes = {r["item_code"] for r in csv.DictReader(open(DATA / "catalogue.csv", encoding="utf-8"))}
    assert len({r["item_code"] for r in rows}) >= 60
    for r in rows:
        assert r["item_code"] in codes
        assert 0 < float(r["low"]) <= float(r["high"])
        assert r["url"].startswith("https://") and r["source"] and r["checked_on"]


def test_india_uses_real_prices_with_links(client):
    body = {"region_id": "geo:village:IN|Punjab|Sangrur Tahsil|Andheri", "currency": "INR",
            "rows": ["CBC test 280", "Root canal treatment 4500", "Wheel alignment 500"]}
    res = client.post("/v1/check", json=body).json()
    for line in res["lines"]:
        assert line["verdict"] == "fair", line
        assert line["basis"]["kind"] == "real"
        assert line["basis"]["sources"] and line["basis"]["sources"][0]["url"].startswith("https://")
    assert res["basis_kinds"] == ["real"]


def test_items_without_collected_prices_are_labelled_estimate(client):
    uncollected = [r["item_code"] for r in csv.DictReader(open(DATA / "demo_base_prices.csv", encoding="utf-8"))
                   if r["item_code"] not in real_item_codes(DATA / "real_prices.csv")]
    assert "VEH-2W-011" in uncollected  # clutch plate: no fair source found yet
    res = client.post("/v1/check", json={"region_id": "geo:country:IN", "currency": "INR",
                                         "rows": ["Clutch plate 900"], "category": "vehicle.two_wheeler"}).json()
    assert res["lines"][0]["basis"]["kind"] == "estimate" and res["lines"][0]["basis"]["sources"] == []


def test_no_demo_prices_outside_the_demo_regions():
    conn = store.connect(":memory:")
    seed_all(conn, DATA, demo=True)
    places = {r[0] for r in conn.execute("SELECT DISTINCT region_id FROM price_points WHERE source_type = 'demo'")}
    assert places == {"demo-state", "demo-city", "demo-village"}


def test_reseeding_keeps_shared_prices():
    conn = store.connect(":memory:")
    seed_all(conn, DATA, demo=False)
    store.add_point(conn, item_code="HLT-LB-001", region_id="geo:in", price_minor=30000, currency="INR",
                    source_type="user_bill_confirmed", contributor="abc")
    seed_all(conn, DATA, demo=False)
    n = conn.execute("SELECT COUNT(*) FROM price_points WHERE source_type = 'user_bill_confirmed'").fetchone()[0]
    assert n == 1


def test_estimate_converts_and_widens():
    conn = store.connect(":memory:")
    seed_all(conn, DATA, demo=False)
    store.add_region(conn, "geo:gb", "GB", None, 1.0)
    home = store.estimate(conn, "HLT-LB-001", "geo:in", "INR")
    gb = store.estimate(conn, "HLT-LB-001", "geo:gb", "GBP")
    factor = store.conversion(conn, "HLT-LB-001", "GB", "GBP")
    assert gb.kind == "estimate" and gb.country == "geo:in"
    assert gb.range.typical == pytest.approx(home.range.typical * factor)
    assert gb.range.low < home.range.low * factor < home.range.high * factor < gb.range.high


def test_shared_bills_pull_an_estimate_toward_real_prices():
    conn = store.connect(":memory:")
    seed_all(conn, DATA, demo=False)
    store.add_region(conn, "geo:us", "US", None, 1.0)
    before = store.estimate(conn, "HLT-LB-001", "geo:us", "USD")
    for i in range(40):
        store.add_point(conn, item_code="HLT-LB-001", region_id="geo:us", price_minor=4500 + i * 10, currency="USD",
                        source_type="user_bill_confirmed", contributor=f"c{i}")
    after = store.estimate(conn, "HLT-LB-001", "geo:us", "USD")
    assert after.kind == "local"
    assert abs(after.range.typical - 4700) < abs(before.range.typical - 4700)


def test_price_levels_cover_most_countries(client):
    assert client.get("/health").json()["countries_estimated"] >= 150
