"""Every kind of bill gets a verdict: the world guide, bill themes, pack sizes, and rows that are not items."""

import pytest
from fastapi.testclient import TestClient

from pricefair import store
from pricefair.api import DATA_DIR, create_app
from pricefair.bill_parser import parse_rows
from pricefair.guide import load_guide
from pricefair.seed import seed_all
from pricefair.themes import THEMES

INDIA = "geo:country:IN"


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(":memory:", demo=False))


def check(client, rows, region=INDIA, currency="INR", **more):
    return client.post("/v1/check", json={"rows": rows, "region_id": region, "currency": currency, **more}).json()


BILLS = {
    "food": ["2 Masala Dosa 180", "1 Paneer Butter Masala 280", "4 Butter Naan 200", "Service Charge 10% 66"],
    "grocery": ["Aashirvaad Atta 5kg 285", "Toor Dal 1kg 170", "Sunflower oil 1L 145", "Eggs 12 90"],
    "bike": ["Engine oil 1 400", "Chain sprocket kit 1 1450", "Brake shoe rear 1 320"],
    "car": ["Wheel alignment 500", "Cabin filter 600", "Car wash 400"],
    "fuel": ["Petrol 5.2 litre 105 546", "Tyre air 10"],
    "travel": ["Airport taxi 900", "Domestic flight 5600", "Toll 85"],
    "hotel": ["Deluxe room 2 nights 7000", "Extra bed 800", "Laundry 200"],
    "health": ["CBC test 350", "Paracetamol 650 strip 30", "ICU charges 2 days 24000"],
    "electronics": ["iPhone 15 128GB 61000", "Phone cover 300"],
    "appliance": ["Split AC 1.5 ton 41000", "AC installation 1500"],
    "home": ["Plumber visit charge 200", "Sofa cleaning 900"],
    "build": ["Cement bag 20 400 8000", "TMT steel bar 100 kg 6500", "Red brick 1000 9 9000"],
    "utility": ["Electricity 245 units 1800", "Broadband 799", "Mobile recharge 28 days 299"],
    "fashion": ["Jeans 1 1499", "Saree 2200"],
    "beauty": ["Facial 1200", "Bridal makeup 25000"],
    "jewellery": ["Gold chain 22k 10 g 122000", "Making charges 12% 14640"],
    "furniture": ["Sofa set 32000", "Office chair 6500"],
    "education": ["School term fee 25000", "Notebook 6 60 360", "School bus fee 1500"],
    "event": ["Wedding photography 45000", "Catering per plate 200 650 130000", "DJ 15000"],
    "fun": ["Movie ticket 2 280 560", "Gym membership 3 months 4500"],
    "pets": ["Vet consultation 500", "Dog grooming 1200"],
    "farm": ["Urea bag 4 266 1064", "Pesticide 480"],
    "courier": ["Courier charges 90", "Tata Ace hire 1200"],
    "office": ["Lawyer consultation 1500", "Notary 200", "ITR filing 1000"],
    "rent": ["2 BHK rent 22000", "Brokerage 22000"],
}


def test_there_is_a_sample_bill_for_every_theme():
    assert set(BILLS) == set(THEMES)


@pytest.mark.parametrize("theme", THEMES)
def test_every_kind_of_bill_is_recognised_and_judged(client, theme):
    res = check(client, BILLS[theme])
    assert res["theme"] == theme
    assert res["verdict"] == "fair", [(ln["raw_text"], ln["verdict"], ln["fair"]) for ln in res["lines"]]
    assert all(ln["verdict"] == "fair" for ln in res["lines"]), [(ln["raw_text"], ln["verdict"]) for ln in res["lines"]]


@pytest.mark.parametrize("country,currency", [("US", "USD"), ("GB", "GBP"), ("DE", "EUR"), ("NG", "NGN"), ("JP", "JPY"),
                                              ("BR", "BRL"), ("AE", "AED"), ("ID", "IDR"), ("ZW", "ZWG"), ("AR", "ARS")])
def test_every_theme_has_a_range_in_every_country(client, country, currency):
    for theme, rows in BILLS.items():
        res = check(client, rows, f"geo:country:{country}", currency)
        assert all(ln["fair"] or ln["reason"] == "ambiguous" for ln in res["lines"]), (theme, country)


def test_guide_is_clean():
    guide = load_guide(DATA_DIR / "world_guide.txt")
    assert len(guide) >= 800
    assert {item.theme for item, *_ in guide} == set(THEMES)
    for item, low, high, _ in guide:
        assert 0 <= low < high, item.name_en


def test_too_expensive_is_still_caught(client):
    res = check(client, ["2 Masala Dosa 1800", "4 Butter Naan 200"])
    assert res["lines"][0]["verdict"] == "very_high" and res["verdict"] == "very_high"
    assert res["overpay_estimate_minor"] > 100000


def test_price_follows_the_pack_size(client):
    small, big = check(client, ["Sugar 500 g 26", "Sugar 5 kg 260"])["lines"]
    assert small["verdict"] == big["verdict"] == "fair"
    assert big["fair"]["high"] == pytest.approx(10 * small["fair"]["high"], rel=0.01)
    assert small["pack"] == "500 g" and big["pack"] == "5 kg"


def test_missing_weight_is_assumed_and_said(client):
    line = check(client, ["Aashirvaad Atta 285"], category="grocery")["lines"][0]
    assert line["pack_assumed"] is True and line["pack"] == "5 kg" and line["confidence_label"] == "low"


def test_shared_price_is_kept_per_kilogram():
    client = TestClient(create_app(":memory:", demo=False))
    before = check(client, ["Sugar 1 kg 50"])["lines"][0]["fair"]["typical"]
    for i in range(30):
        res = check(client, ["Sugar 5 kg 300"])
        client.post(f"/v1/checks/{res['check_id']}/outcome", json={"paid_as_quoted": True, "share": True, "device_id": f"d{i}"})
    after = check(client, ["Sugar 1 kg 50"])["lines"][0]["fair"]["typical"]
    assert before < after < 7000  # pulled toward 60 a kilogram, not toward 300


def test_receipt_rows_that_are_not_items():
    bill = parse_rows(["GSTIN: 29ABCDE1234F1Z5", "Ph: 080 4123 4567", "Bill No: 4521  Table 12", "Date 24/12/2026 21:15",
                       "2 Masala Dosa 180.00", "3 Tea 60", "Round Off 0.40", "Grand Total 240", "Cash 500", "Change 260",
                       "Card No 4111111111111111", "www.example.com 24", "Thank you visit again 1"])
    assert [(ln.description, ln.qty) for ln in bill.lines] == [("Masala Dosa", 2), ("Tea", 3)]
    assert bill.stated_total_minor == 24000


def test_numbers_in_front_count_lines_or_plates():
    numbered = parse_rows(["1 Oil change 450", "2 Chain lube 80", "3 Washing 100"])
    assert [ln.qty for ln in numbered.lines] == [1, 1, 1]
    plates = parse_rows(["2 Coffee 60", "1 Sandwich 90"])
    assert [ln.qty for ln in plates.lines] == [2, 1]


@pytest.mark.parametrize("row", ["iPhone 15 Black 61000", "iPhone 15 61000", "Redmi Note 13 12000", "Class 10 fees 5000",
                                 "Shirt size 42 999", "Tyre 100/90-17 2400", "TV 55 inch 45000"])
def test_a_number_in_the_name_is_not_a_quantity(row):
    line = parse_rows([row]).lines[0]
    assert line.qty == 1 and line.unit_price_minor == int(row.split()[-1]) * 100


def test_screen_size_decides_the_television(client):
    small, big = check(client, ["Samsung TV 32 inch 14000", "Samsung TV 55 inch 60000"])["lines"]
    assert "32" in small["plain_name"] and "55" in big["plain_name"]


def test_a_bill_far_below_the_usual_price_is_called_cheap_not_fair(client):
    assert check(client, ["iPhone 15 128GB 4000", "Phone cover 300"])["verdict"] == "too_cheap"
    assert check(client, ["iPhone 15 128GB 61000", "Phone cover 20"])["verdict"] == "fair"


def test_unlisted_dish_gets_a_rough_answer_that_never_accuses(client):
    res = check(client, ["2 Masala Dosa 180", "4 Butter Naan 200", "Butter Garlic Prawns 420"])
    line = res["lines"][2]
    assert line["basis"]["kind"] == "rough" and line["verdict"] == "fair" and line["confidence_label"] == "low"
    dear = check(client, ["2 Masala Dosa 180", "4 Butter Naan 200", "Butter Garlic Prawns 9000"])["lines"][2]
    assert dear["verdict"] == "unknown" and dear["fair"]


def test_service_charge_is_judged_as_a_share_of_the_bill(client):
    rows = ["2 Masala Dosa 180", "1 Paneer Butter Masala 280"]
    assert check(client, [*rows, "Service charge 46"])["lines"][2]["verdict"] == "fair"
    assert check(client, [*rows, "Service charge 200"])["lines"][2]["verdict"] == "very_high"


def test_local_work_costs_more_in_rich_countries_but_phones_do_not():
    conn = store.connect(":memory:")
    seed_all(conn, DATA_DIR, demo=False)
    phone = store.conversion(conn, "W-phone-iphone", "US", "USD")
    haircut = store.conversion(conn, "PER-SA-001", "US", "USD")
    fx = conn.execute("SELECT per_inr FROM fx_rates WHERE currency = 'USD'").fetchone()[0]
    assert 1 <= phone / fx < 1.4 and haircut / fx > 8


def test_theme_is_known_while_typing(client):
    def theme(*rows):
        return client.post("/v1/theme", json={"rows": list(rows)}).json()["theme"]
    assert theme("masala dosa") == "food"
    assert theme("CITY HOSPITAL", "x ray 400") == "health"
    assert theme("hello") is None


def test_polite_message_asks_about_parts_only_for_repairs(client):
    assert "brand" not in check(client, ["2 Masala Dosa 1800", "4 Butter Naan 200"])["negotiation_message"]
    assert "brand" in check(client, ["Brake shoe rear 9500", "Chain sprocket kit 1450"], category="bike")["negotiation_message"]


def test_answering_which_one_sets_the_theme(client):
    first = check(client, ["Battery 5500"])
    assert first["theme"] is None
    car = next(o["category"] for o in first["lines"][0]["clarify_options"] if o["label"] == "Car battery")
    assert check(client, ["Battery 5500"], line_categories={"1": car})["theme"] == "car"


@pytest.mark.parametrize("row,word", [("Pen 10", "Pen"), ("Pen drive 64GB 500", "Pen drive"), ("Frying pan 700", "Frying pan"),
                                      ("First aid kit 400", "First aid kit"), ("Paint 900", "Paint"), ("Bed 20000", "bed")])
def test_everyday_things_are_found(client, row, word):
    line = check(client, [row])["lines"][0]
    assert word.lower() in line["plain_name"].lower() and line["verdict"] == "fair"


def test_a_currency_code_that_is_also_a_word():
    assert parse_rows(["Lomo saltado PEN25"]).lines[0].line_total_minor == 2500
    assert parse_rows(["Pen 2 20"]).lines[0].qty == 2


@pytest.mark.parametrize("rows,region,currency", [
    (["மசாலா தோசை 2 180.00", "காபி 2 80.00", "மொத்தம் 260.00"], "geo:country:IN", "INR"),
    (["شاي 2 10.00", "دجاج مشوي 1 45.00", "المجموع 55.00"], "geo:country:AE", "AED"),
    (["Cerveza 3.50", "Patatas fritas 4.50", "Total 8.00"], "geo:country:ES", "EUR"),
    (["ข้าวผัด 60", "น้ำเปล่า 10"], "geo:country:TH", "THB"),
    (["молоко 90", "хлеб 50"], "geo:country:RU", "RUB")])
def test_bills_in_other_languages_get_a_verdict(client, rows, region, currency):
    bill = check(client, rows, region_id=region, currency=currency)
    assert bill["verdict"] == "fair" and all(line["item_code"] and line["fair"] for line in bill["lines"])


@pytest.mark.parametrize("row,name", [
    ("Oil change 95", "Car oil change"), ("Boiler service 120", "Boiler service"), ("Tree removal 700", "Tree removal"),
    ("Snow removal 80", "Snow removal"), ("Tire rotation 30", "Tyre rotation"), ("House cleaning 150", "House cleaning"),
    ("Pet sitting 60", "Dog boarding per day"), ("Urgent care visit 200", "Urgent care visit"), ("Gutter cleaning 160", "Gutter cleaning"),
])
def test_everyday_services_of_other_countries(row, name):
    client = TestClient(create_app(":memory:", demo=False))
    line = client.post("/v1/check", json={"rows": [row], "region_id": "geo:country:US", "currency": "USD"}).json()["lines"][0]
    assert line["plain_name"] == name and line["verdict"] == "fair"
