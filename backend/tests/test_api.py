import pytest
from fastapi.testclient import TestClient

from pricefair.api import DATA_DIR, create_app
from pricefair.taxonomy import Catalogue


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(db_path=":memory:", demo=True))


@pytest.fixture(scope="module")
def catalogue():
    return Catalogue.load(DATA_DIR / "catalogue.csv", DATA_DIR / "synonyms.csv")


@pytest.mark.parametrize(
    "text,category,expected",
    [
        ("Brk shoe frnt", "vehicle.two_wheeler", "VEH-2W-006"),
        ("brake shoe rear", "vehicle.two_wheeler", "VEH-2W-007"),
        ("mobil oil", "vehicle.two_wheeler", "VEH-2W-002"),
        ("oli mesin", None, "VEH-2W-002"),
        ("इंजन ऑयल", None, "VEH-2W-002"),
        ("Display combo replacement", "electronics", "ELE-PH-001"),
        ("AC gas filling", "appliance", "APP-AC-002"),
        ("chain sprocket kit", "vehicle", "VEH-2W-010"),
    ],
)
def test_item_matching(catalogue, text, category, expected):
    m = catalogue.match(text, category)
    assert m is not None and m.item.code == expected, (text, m and m.item.code, m and m.confidence)


def test_health(client):
    assert client.get("/health").json()["ok"] is True


def test_fair_bill(client):
    body = {
        "region_id": "demo-city", "currency": "INR", "category": "vehicle.two_wheeler",
        "rows": ["1. General service 350", "2. Engine oil 1 400 400", "Total 750"],
    }
    r = client.post("/v1/check", json=body).json()
    assert r["verdict"] == "fair", r
    assert all(ln["verdict"] == "fair" for ln in r["lines"])
    assert r["lines"][1]["fair"]["low"] < 40000 * 1.2
    assert r["flags"] == []


def test_overpriced_bill_with_duplicate_and_bad_total(client):
    body = {
        "region_id": "demo-city", "currency": "INR", "category": "vehicle.two_wheeler",
        "rows": [
            "Brk shoe frnt 1 1500.00 1500.00",
            "Engine oil 1 400 400",
            "Engine oil 1 400 400",
            "Grand Total 2600",
        ],
    }
    r = client.post("/v1/check", json=body).json()
    assert r["lines"][0]["item_code"] == "VEH-2W-006"
    assert r["lines"][0]["verdict"] == "very_high"
    assert r["verdict"] in ("high", "very_high")
    types = {f["type"] for f in r["flags"]}
    assert {"duplicate_line", "total_mismatch"} <= types
    assert r["overpay_estimate_minor"] > 0
    assert r["negotiation_message"] and "Brake shoe set front" in r["negotiation_message"]
    assert any("old part" in q for q in r["questions"])


def test_village_prices_are_lower_than_city(client):
    city = client.get("/v1/prices/search", params={"q": "clutch plate", "region_id": "demo-city", "currency": "INR"}).json()
    village = client.get("/v1/prices/search", params={"q": "clutch plate", "region_id": "demo-village", "currency": "INR"}).json()
    assert city["fair"] and village["fair"]
    assert village["fair"]["typical"] < city["fair"]["typical"]


def test_unknown_item_gets_no_verdict_but_an_explanation(client):
    r = client.post("/v1/check", json={"region_id": "demo-city", "currency": "INR", "rows": ["Zzqx widget 999"]}).json()
    line = r["lines"][0]
    assert line["verdict"] == "unknown" and line["fair"] is None
    assert line["explanation"]["what_it_is"]
    assert r["verdict"] == "unknown"


def test_structured_lines_input(client):
    body = {"region_id": "demo-city", "currency": "INR",
            "lines": [{"description": "Screen replacement", "qty": 1, "line_total_minor": 400000}],
            "category": "electronics"}
    r = client.post("/v1/check", json=body).json()
    assert r["lines"][0]["item_code"] == "ELE-PH-001"
    assert r["lines"][0]["verdict"] != "unknown"


def test_contribute_and_confirm_outcome(client):
    body = {"region_id": "demo-village", "currency": "INR", "category": "vehicle.two_wheeler",
            "rows": ["Clutch plate set 1 800 800"], "contribute": True, "device_id": "device-abc"}
    r = client.post("/v1/check", json=body).json()
    out = client.post(f"/v1/checks/{r['check_id']}/outcome", json={"paid_as_quoted": True, "satisfaction": 5}).json()
    assert out == {"ok": True, "confirmed_points": 1, "shared": 0}


def test_validation_errors(client):
    assert client.post("/v1/check", json={"region_id": "nowhere", "currency": "INR", "rows": ["x 1"]}).status_code == 404
    assert client.post("/v1/check", json={"region_id": "demo-city", "currency": "inr", "rows": ["x 1"]}).status_code == 422
    assert client.post("/v1/check", json={"region_id": "demo-city", "currency": "INR"}).status_code == 422
    assert client.post("/v1/checks/nope/outcome", json={}).status_code == 404
