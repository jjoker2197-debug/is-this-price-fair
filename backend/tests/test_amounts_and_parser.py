from decimal import Decimal

import pytest

from pricefair.amounts import amounts_in_text, parse_amount, to_minor
from pricefair.bill_parser import classify_kind, parse_rows


@pytest.mark.parametrize(
    "token,sep,expected",
    [
        ("1,25,000.50", ".", Decimal("125000.50")),   # India
        ("125,000.50", ".", Decimal("125000.50")),    # US / UK
        ("125.000,50", ",", Decimal("125000.50")),    # much of Europe, Brazil
        ("1.250", ",", Decimal("1250")),              # thousands dot
        ("1,250", ".", Decimal("1250")),              # thousands comma
        ("12,50", ".", Decimal("12.50")),             # stray decimal comma
        ("650", ".", Decimal("650")),
        ("650.00", ".", Decimal("650.00")),
    ],
)
def test_parse_amount_formats(token, sep, expected):
    assert parse_amount(token, sep) == expected


def test_amounts_in_text_ignores_codes_and_keeps_order():
    assert amounts_in_text("Clutch plate KB-22 1 650.00") == [Decimal("1"), Decimal("650.00")]
    assert amounts_in_text("Engine oil 5W30 Rs.450") == [Decimal("450")]
    assert amounts_in_text("₹1,25,000") == [Decimal("125000")]


def test_space_is_not_a_thousands_separator():
    # "1 650.00" on a bill is quantity 1 and price 650, never 1650
    assert amounts_in_text("Brake shoe 1 650.00") == [Decimal("1"), Decimal("650.00")]


def test_to_minor():
    assert to_minor(Decimal("650.00")) == 65000
    assert to_minor(Decimal("12.5")) == 1250


def test_parse_rows_full_bill():
    rows = [
        "SHREE AUTO GARAGE",
        "Sr Description Qty Rate Amount",
        "1. Brk shoe frnt 1 650.00 650.00",
        "2 Engine oil 1 450 450",
        "3) Labour charge 350",
        "4. Misc 120",
        "CGST 9% 50.00",
        "SGST 9% 50.00",
        "Discount 20",
        "Grand Total 1650.00",
    ]
    bill = parse_rows(rows)
    assert [ln.description for ln in bill.lines] == ["Brk shoe frnt", "Engine oil", "Labour charge", "Misc"]
    assert [ln.line_total_minor for ln in bill.lines] == [65000, 45000, 35000, 12000]
    assert bill.lines[0].qty == 1 and bill.lines[0].unit_price_minor == 65000
    assert bill.lines[2].line_kind == "labour"
    assert bill.lines[3].line_kind == "consumable"
    assert bill.tax_minor == 10000
    assert bill.discount_minor == 2000
    assert bill.stated_total_minor == 165000
    assert bill.computed_total_minor == 165000
    assert "SHREE AUTO GARAGE" in bill.skipped_rows


def test_quantity_and_unit_price_detection():
    bill = parse_rows(["Spark plug 2 150 300", "Tyre 2 4200", "Bulb 180 360"])
    plug, tyre, bulb = bill.lines
    assert (plug.qty, plug.unit_price_minor, plug.line_total_minor, plug.math_ok) == (2, 15000, 30000, True)
    assert (tyre.qty, tyre.unit_price_minor, tyre.line_total_minor) == (2, 210000, 420000)
    assert (bulb.qty, bulb.unit_price_minor, bulb.line_total_minor) == (2, 18000, 36000)


def test_math_error_is_detected():
    bill = parse_rows(["Air filter 2 250 600"])
    assert bill.lines[0].math_ok is False


def test_taxi_is_not_tax():
    bill = parse_rows(["Taxi fare 300"])
    assert bill.tax_minor == 0 and len(bill.lines) == 1


def test_european_bill():
    bill = parse_rows(["Pastilha de freio 1 180,00 180,00", "Total 180,00"], decimal_sep=",")
    assert bill.lines[0].line_total_minor == 18000
    assert bill.stated_total_minor == 18000


def test_classify_kind():
    assert classify_kind("Visiting charge") == "fee"
    assert classify_kind("Fitting labour") == "labour"
    assert classify_kind("Shop supplies") == "consumable"
    assert classify_kind("Clutch cable") == "part"
