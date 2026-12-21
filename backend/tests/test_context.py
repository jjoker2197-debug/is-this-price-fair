"""The checker reads the whole bill: device words, bill context, and asking instead of guessing."""

import csv

import pytest
from fastapi.testclient import TestClient

from pricefair.api import DATA_DIR, create_app
from pricefair.taxonomy import Catalogue, subcategory_hints


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(db_path=":memory:", demo=True))


def check(client, rows, category=None):
    body = {"region_id": "demo-city", "currency": "INR", "rows": rows}
    if category:
        body["category"] = category
    return client.post("/v1/check", json=body).json()


def test_every_catalogue_item_has_a_demo_price():
    with open(DATA_DIR / "catalogue.csv", encoding="utf-8") as f:
        codes = {r["item_code"] for r in csv.DictReader(f)}
    with open(DATA_DIR / "demo_base_prices.csv", encoding="utf-8") as f:
        priced = {r["item_code"] for r in csv.DictReader(f)}
    assert codes - priced == set()


@pytest.mark.parametrize("text,device,leaning", [
    ("Tractor tyre 18000", ["farm.tractor"], []),
    ("Car AC service", ["vehicle.car"], ["appliance.air_conditioner"]),
    ("AC gas refill", [], ["appliance.air_conditioner"]),
    ("मोबाइल स्क्रीन", ["electronics.phone"], []),
    ("Front brake pads", [], []),
])
def test_device_and_leaning_words(text, device, leaning):
    assert subcategory_hints(text) == (device, leaning)


def test_line_that_names_its_device_only_matches_that_device(client):
    line = check(client, ["Tractor tyre 18000"])["lines"][0]
    assert line["item_code"] == "FARM-TR-006" and line["verdict"] == "fair"


def test_rest_of_the_bill_decides_car_or_bike(client):
    car = check(client, ["Front brake pads 2400", "Wheel alignment 650", "Car AC service 1500"])["lines"][0]
    assert car["item_code"] == "VEH-CAR-007" and car["verdict"] == "fair"
    bike = check(client, ["Front brake pads 650", "Chain sprocket kit 1600", "Spark plug 160"])["lines"][0]
    assert bike["item_code"] == "VEH-2W-008" and bike["verdict"] == "fair"


def test_unclear_line_asks_instead_of_guessing(client):
    # A bike part at Rs 600 is fair; a car part at Rs 2400 is fair. Alone, the line could be either.
    line = check(client, ["Front brake pads 2400"])["lines"][0]
    assert line["verdict"] == "unknown" and line["reason"] == "ambiguous"
    assert line["clarify"]
    assert {o["category"] for o in line["clarify_options"]} == {"vehicle.two_wheeler", "vehicle.car"}


def test_choosing_an_option_answers_the_line(client):
    line = check(client, ["Front brake pads 2400"], category="vehicle.car")["lines"][0]
    assert line["item_code"] == "VEH-CAR-007" and line["verdict"] == "fair"


def test_alternatives_that_agree_still_give_a_verdict(client):
    # Rs 400 of engine oil is fair whether it is for a bike or a car: no need to ask.
    line = check(client, ["Engine oil 1 400 400"])["lines"][0]
    assert line["verdict"] == "fair" and line["reason"] is None


def test_installation_is_not_uninstallation():
    cat = Catalogue.load(DATA_DIR / "catalogue.csv", DATA_DIR / "synonyms.csv")
    m = cat.match("AC installation", "appliance")
    assert m.item.code == "APP-AC-006"
    assert all(a.code != "APP-AC-007" for a in m.alternatives)


def test_reason_says_why_there_is_no_verdict(client):
    assert check(client, ["Zzqx widget 999"])["lines"][0]["reason"] == "no_match"
    assert check(client, ["Tap replacement 400"])["lines"][0]["reason"] is None


def test_typical_repair_bills_mostly_get_verdicts(client):
    bills = [
        ["Ceiling fan installation 350", "Switch board repair 250", "MCB 32A replacement 450", "New wiring per point 180"],
        ["Tap replacement 300", "Pipe leakage repair 550", "Flush tank repair 450", "Drain cleaning 600"],
        ["Screen replacement 3800", "Battery replacement 1400", "Charging port repair 650", "Speaker repair 500"],
        ["Laptop keyboard replacement 2600", "SSD 512GB 4800", "Laptop general service 900", "RAM 8GB 2600"],
        ["Tractor service 2500", "Water pump repair 1500", "Submersible pump motor 9000", "Hydraulic oil 1 litre 350"],
    ]
    lines = [ln for rows in bills for ln in check(client, rows)["lines"]]
    priced = [ln for ln in lines if ln["verdict"] != "unknown"]
    assert len(priced) / len(lines) >= 0.9, [ln["raw_text"] for ln in lines if ln["verdict"] == "unknown"]


def test_answering_one_line_leaves_the_others_alone(client):
    # 7000 fits a laptop screen and is far too much for a phone screen, so the app must ask.
    rows = ["Front brake pads 2400", "Wheel alignment 650", "Car AC service 1500", "Screen replacement 7000"]
    before = check(client, rows)["lines"]
    assert before[3]["reason"] == "ambiguous"
    body = {"region_id": "demo-city", "currency": "INR", "rows": rows, "line_categories": {"4": "electronics.phone"}}
    after = client.post("/v1/check", json=body).json()["lines"]
    assert after[3]["item_code"] == "ELE-PH-001" and after[3]["verdict"] != "unknown"
    assert [ln["item_code"] for ln in after[:3]] == [ln["item_code"] for ln in before[:3]]
    assert all(ln["verdict"] != "unknown" for ln in after[:3])


def test_bad_line_category_is_refused(client):
    body = {"region_id": "demo-city", "currency": "INR", "rows": ["Labour 300"], "line_categories": {"1": "DROP TABLE"}}
    assert client.post("/v1/check", json=body).status_code == 422


def test_answer_does_not_change_how_other_lines_are_read(client):
    # Found on the live app: on a short bill, answering "phone" for the screen made the brake pads unclear.
    rows = ["Front brake pads 2400", "Car AC service 2600", "Screen replacement 3800"]
    before = check(client, rows)["lines"]
    body = {"region_id": "demo-city", "currency": "INR", "rows": rows, "line_categories": {"3": "electronics.phone"}}
    after = client.post("/v1/check", json=body).json()["lines"]
    assert [ln["item_code"] for ln in after[:2]] == [ln["item_code"] for ln in before[:2]]
    assert [ln["verdict"] for ln in after[:2]] == [ln["verdict"] for ln in before[:2]]
    assert after[2]["item_code"] == "ELE-PH-001" and after[2]["verdict"] != "unknown"


def test_price_settles_bike_or_car_only_in_the_safe_direction(client):
    # 420 is far too little for car engine oil: it is bike oil. 2,600 fits only the car, so it stays a question
    # (it could be an overcharged bike service).
    cheap = check(client, ["Engine oil 420"])["lines"][0]
    assert cheap["reason"] != "ambiguous" and cheap["item_code"].startswith(("VEH-2W", "FARM"))
    dear = check(client, ["Battery 5500"])["lines"][0]
    assert dear["reason"] == "ambiguous"


def test_bike_bill_without_the_word_bike(client):
    rows = ["General service 450", "Engine oil 1L 420", "Chain lubrication 50", "Brake shoe 280", "Washing 100", "Labour 300"]
    lines = check(client, rows)["lines"]
    assert all(ln["item_code"].startswith("VEH-2W") for ln in lines), [ln["item_code"] for ln in lines]
    assert all(ln["verdict"] != "unknown" for ln in lines)


def test_generic_word_alone_is_not_a_match(client):
    line = check(client, ["Dental cleaning 1000"])["lines"][0]
    assert line["item_code"] == "HLT-DN-001"


@pytest.mark.parametrize("row,code", [("Consultation fee 500", "HLT-CL-001"), ("CBC 350", "HLT-LB-001"),
                                      ("Haircut 200", "PER-SA-001"), ("Blouse stitching 600", "PER-TA-001"),
                                      ("Chimney cleaning 800", "APP-CH-001"), ("Tempered glass 150", "ELE-PH-010")])
def test_everyday_bills_are_known(client, row, code):
    line = check(client, [row])["lines"][0]
    assert line["item_code"] == code and line["verdict"] != "unknown"
