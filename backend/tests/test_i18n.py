import json
import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from pricefair.amounts import amounts_in_text
from pricefair.api import DATA_DIR, create_app
from pricefair.bill_parser import parse_rows
from pricefair.i18n import Translations
from pricefair.taxonomy import Catalogue

I18N = DATA_DIR / "i18n"
FILES = sorted(I18N.glob("*.json"))
ENGLISH = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
SERVER_PH = re.compile(r"\{(\w+)\}")
APP_PH = re.compile(r"%(\d+)\$s")


@pytest.mark.parametrize("path", FILES, ids=[p.stem for p in FILES])
def test_translation_file_is_complete_and_placeholders_match(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    for section, pattern in (("server", SERVER_PH), ("app", APP_PH)):
        missing = set(ENGLISH[section]) - set(data[section])
        assert not missing, f"{path.name} {section} is missing {sorted(missing)}"
        extra = set(data[section]) - set(ENGLISH[section])
        assert not extra, f"{path.name} {section} has unknown keys {sorted(extra)}"
        for key, en_text in ENGLISH[section].items():
            assert sorted(pattern.findall(data[section][key])) == sorted(pattern.findall(en_text)), (path.name, key)
            assert data[section][key].strip(), (path.name, key)


def test_at_least_16_languages():
    assert len(FILES) >= 17


def test_resolve_language_tags():
    tr = Translations(I18N)
    assert tr.resolve("hi-IN") == "hi"
    assert tr.resolve("pt_BR") == "pt"
    assert tr.resolve("in") == "id"          # old Android code for Indonesian
    assert tr.resolve("xx") == "en"          # unknown -> English
    assert tr.resolve(None) == "en"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("इंजन ऑयल १ ४५० ४५०", [Decimal(1), Decimal(450), Decimal(450)]),   # Devanagari digits
        ("ইঞ্জিন অয়েল ৪৫০", [Decimal(450)]),                                 # Bengali digits
        ("زيت المحرك ١٢٥٫٥٠", [Decimal("125.50")]),                           # Arabic digits and decimal mark
        ("机油 450元", [Decimal(450)]),                                          # yuan sign after the number
        ("น้ำมันเครื่อง 450 บาท", [Decimal(450)]),
        ("Oli mesin Rp50.000", [Decimal(50000)]),
        ("Rs.650", [Decimal(650)]),
        ("2 hrs 300", [Decimal(2), Decimal(300)]),                              # 'hrs' is not 'rs'
    ],
)
def test_amounts_in_any_script(text, expected):
    sep = "," if "Rp" in text else "."
    assert amounts_in_text(text, sep) == expected


def test_hindi_bill():
    bill = parse_rows(["१. आगे का ब्रेक शू १ ६५० ६५०", "मज़दूरी ३५०", "जीएसटी ५०", "कुल राशि १०५०"])
    assert [ln.line_total_minor for ln in bill.lines] == [65000, 35000]
    assert bill.lines[1].line_kind == "labour"
    assert bill.tax_minor == 5000 and bill.stated_total_minor == 105000


def test_arabic_bill():
    bill = parse_rows(["زيت المحرك ٤٥٠", "أجرة ٢٠٠", "ضريبة القيمة المضافة ٩٧٫٥", "الإجمالي ٧٤٧٫٥"])
    assert len(bill.lines) == 2 and bill.lines[1].line_kind == "labour"
    assert bill.tax_minor == 9750 and bill.stated_total_minor == 74750


def test_chinese_bill_without_spaces():
    bill = parse_rows(["更换机油 1 450 450", "工时费 200", "合计 650"])
    assert len(bill.lines) == 2 and bill.lines[1].line_kind == "labour"
    assert bill.stated_total_minor == 65000


def test_spanish_and_swahili_keywords():
    es = parse_rows(["Pastillas de freno 900", "Mano de obra 300", "IVA 192", "Total a pagar 1392"])
    assert es.tax_minor == 19200 and es.stated_total_minor == 139200 and es.lines[1].line_kind == "labour"
    sw = parse_rows(["Mafuta ya injini 450", "Kodi 50", "Jumla 500"])
    assert sw.tax_minor == 5000 and sw.stated_total_minor == 50000


def test_hindi_word_not_matched_inside_longer_word():
    # 'कर' (tax) must not match inside 'करना'
    bill = parse_rows(["फिटिंग करना 300"])
    assert bill.tax_minor == 0 and len(bill.lines) == 1


@pytest.mark.parametrize(
    "text,expected",
    [("आगे का ब्रेक शू", "VEH-2W-006"), ("முன் பிரேக் ஷூ", "VEH-2W-006"), ("ইঞ্জিন অয়েল", "VEH-2W-002"),
     ("زيت المحرك", "VEH-2W-002"), ("oli mesin", "VEH-2W-002"), ("aceite de motor", "VEH-2W-002")],
)
def test_matching_local_names(text, expected):
    cat = Catalogue.load(DATA_DIR / "catalogue.csv", DATA_DIR / "synonyms.csv")
    m = cat.match(text, "vehicle")
    assert m and m.item.code == expected and m.confidence >= 0.55, (text, m and m.item.code, m and m.confidence)


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(db_path=":memory:", demo=True))


def test_api_answers_in_hindi(client):
    body = {"region_id": "demo-city", "currency": "INR", "category": "vehicle.two_wheeler", "language": "hi-IN",
            "rows": ["Brk shoe frnt 1 1500.00 1500.00", "Engine oil 1 400 400", "Engine oil 1 400 400"]}
    r = client.post("/v1/check", json=body).json()
    hi = json.loads((I18N / "hi.json").read_text(encoding="utf-8"))["server"]
    assert r["language"] == "hi"
    assert r["summary"].startswith(hi["summary.very_high"].split(".")[0][:10]) or r["summary"].startswith(hi["summary.high"][:10])
    assert r["lines"][0]["plain_name"] == "आगे का ब्रेक शू"
    assert any(f["message"] == hi["flag.duplicate_line"].format(line=2) for f in r["flags"])
    assert r["disclaimer"] == hi["disclaimer"]


def test_api_unknown_language_falls_back_to_english(client):
    r = client.post("/v1/check", json={"region_id": "demo-city", "currency": "INR", "language": "xx",
                                       "rows": ["Engine oil 400"]}).json()
    assert r["language"] == "en" and r["disclaimer"] == ENGLISH["server"]["disclaimer"]


def test_languages_endpoint(client):
    codes = {l["code"] for l in client.get("/v1/languages").json()}
    assert {"en", "hi", "bn", "ta", "ar", "sw", "es"} <= codes
