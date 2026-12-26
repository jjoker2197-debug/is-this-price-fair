"""Live price research: reading prices out of web text, and what an online answer changes on a bill."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from pricefair.api import create_app
from pricefair.places import place_words
from pricefair.research import Researcher, prices_in, range_from

PAGES = [
    {"title": "Zorbing in Goa", "url": "https://a.example/zorb", "content": "One session costs ₹800 per person. Call 9812345678."},
    {"title": "Zorbing price", "url": "https://www.b.example/z", "content": "Rs. 1,000 for two rounds"},
    {"title": "Adventure park", "url": "https://c.example/", "content": "Entry from INR 900 only, save 20%"},
]


def web(pages, calls=None, status=200):
    def answer(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        if request.url.host == "api.tavily.com":
            return httpx.Response(status, json={"results": pages})
        return httpx.Response(200, json={"items": []})
    return httpx.Client(transport=httpx.MockTransport(answer))


@pytest.mark.parametrize("text,currency,expected", [
    ("from ₹1,25,000 to Rs 2 lakh", "INR", [125000, 200000]), ("$1,299.99 or US$5", "USD", [1299.99, 5]),
    ("12,50 € pro Stück", "EUR", [12.5]), ("Rp 50.000", "IDR", [50000]), ("KSh 1,500/=", "KES", [1500]),
    ("costs A$50 here", "USD", []), ("save 20% in 2026", "INR", []), ("₦12,000 per night", "NGN", [12000]),
])
def test_prices_in_web_text(text, currency, expected):
    sep = "," if currency in ("EUR", "IDR") else "."
    assert prices_in(text, currency, sep) == expected


def test_two_websites_must_agree():
    assert range_from(PAGES[:1], "INR", 900) is None
    assert range_from(PAGES[:1] * 3, "INR", 900) is None  # the same website three times is one website
    found = range_from(PAGES, "INR", 900)
    assert found["low"] < 800 < found["typical"] == 900 < 1000 < found["high"]
    assert [s["url"] for s in found["sources"]][0] == "https://c.example/"


def test_prices_about_something_else_are_ignored():
    odd = [{"url": "https://x.example/", "content": "₹5"}, {"url": "https://y.example/", "content": "₹90,000"}]
    assert range_from(odd, "INR", 900) is None


def test_another_model_number_is_another_product():
    pages = [
        {"title": "iPhone prices in India", "url": "https://a.example/", "content": "iPhone 16: ₹69,900. iPhone 15: ₹54,900. iPhone 15 Pro ₹99,900"},
        {"title": "iPhone 15 price", "url": "https://b.example/", "content": "Now only ₹52,000 at this shop"},
        {"title": "iPhone 16 vs iPhone 17", "url": "https://c.example/", "content": "From ₹79,900 to ₹82,900"},
    ]
    found = range_from(pages, "INR", 72000, item="iPhone 15 128GB")
    assert sorted(s["price"] for s in found["sources"]) == [52000, 54900]
    assert range_from(pages, "INR", 72000, item="iPhone 14") is None  # nobody names it: better the estimate


def test_the_range_reaches_the_ends_that_pages_name():
    pages = [{"url": f"https://{n}.example/", "content": f"Oil change: $35 to $75 for normal oil, $65 to ${top} for full synthetic"}
             for n, top in (("a", 125), ("b", 110), ("c", 130))]
    found = range_from(pages, "USD", 60)
    assert found["low"] <= 40 and found["high"] >= 110 and 60 <= found["typical"] <= 75


def test_a_wrong_guess_does_not_hide_the_real_prices():
    pages = [{"url": f"https://{n}.example/", "content": f"Full synthetic oil change ${p}"} for n, p in (("a", 85), ("b", 99))]
    assert range_from(pages, "USD", 8) is None
    assert range_from(pages, "USD", 8, paid=95)["low"] < 85


def test_the_model_number_is_searched_for():
    calls = []
    client = TestClient(create_app(":memory:", demo=False, researcher=Researcher(key="k", client=web([], calls))))
    client.post("/v1/research", json=body(["iPhone 15 128GB 72000"]))
    assert "iPhone 15 128" in json.loads(calls[0].content)["query"]


def test_social_posts_do_not_count_as_websites():
    pages = [{"url": "https://www.instagram.com/popular/x", "content": "₹900"}, {"url": "https://m.facebook.com/x", "content": "₹900"}, PAGES[2]]
    assert range_from(pages, "INR", 900) is None
    shop = {"url": "https://www.fedex.com/x", "content": "₹950"}  # ends in "x.com" but is not X
    assert range_from([shop, PAGES[2]], "INR", 900) is not None


def body(rows, **more):
    return {"rows": rows, "region_id": "geo:city:IN|Goa|Panaji", "currency": "INR", **more}


def test_research_answers_a_line_nothing_else_could():
    calls = []
    app = create_app(":memory:", demo=False, researcher=Researcher(key="k", daily_limit=10, client=web(PAGES, calls)))
    client = TestClient(app)
    first = client.post("/v1/check", json=body(["Zorbing session 1500"])).json()
    assert first["verdict"] == "unknown" and first["web_search"] is True
    res = client.post("/v1/research", json=body(["Zorbing session 1500"])).json()
    line = res["lines"][0]
    assert res["researched"] == {"asked": 1, "found": 1}
    assert line["basis"]["kind"] == "live" and line["verdict"] == "high" and len(line["basis"]["sources"]) == 3
    assert line["overpay_minor"] > 0 and res["verdict"] != "unknown"
    sent = json.loads(calls[0].content)
    assert sent["country"] == "india" and "Panaji" in sent["query"] and "1500" not in sent["query"]
    # The answer is remembered: no second search, and the plain check knows it too.
    client.post("/v1/research", json=body(["Zorbing session 1500"]))
    assert len(calls) == 1
    assert client.post("/v1/check", json=body(["Zorbing session 1000"])).json()["lines"][0]["verdict"] == "fair"


def test_collected_prices_are_not_replaced_by_a_search():
    calls = []
    client = TestClient(create_app(":memory:", demo=False, researcher=Researcher(key="k", client=web(PAGES, calls))))
    res = client.post("/v1/research", json=body(["CBC test 300"])).json()
    assert res["lines"][0]["basis"]["kind"] == "real" and calls == []


def test_without_a_key_or_when_the_search_fails_the_check_still_answers():
    for researcher in (Researcher(key="", client=web(PAGES)), Researcher(key="k", client=web([], status=500))):
        client = TestClient(create_app(":memory:", demo=False, researcher=researcher))
        res = client.post("/v1/research", json=body(["Masala dosa 90"])).json()
        assert res["lines"][0]["basis"]["kind"] == "estimate" and res["researched"] == {"asked": 0, "found": 0}


def test_daily_limit_protects_the_free_searches():
    calls = []
    r = Researcher(key="k", daily_limit=2, client=web(PAGES, calls))
    for _ in range(5):
        r.look_up("Zorbing", "Goa, India", "IN", "India", "INR", 900)
    assert len(calls) == 2


def test_open_prices_for_loose_vegetables():
    def answer(request):
        item = {"price_per": "KILOGRAM", "location": {"osm_address_country_code": "FR"}}
        other = {"price": 90, "price_per": "KILOGRAM", "location": {"osm_address_country_code": "FI"}}
        return httpx.Response(200, json={"items": [other] + [{**item, "price": p} for p in (2, 2.5, 3, 3.5, 4)]})
    r = Researcher(key="", client=httpx.Client(transport=httpx.MockTransport(answer)))
    client = TestClient(create_app(":memory:", demo=False, researcher=r))
    res = client.post("/v1/research", json={"rows": ["Tomato 1 kg 9.00"], "region_id": "geo:country:FR", "currency": "EUR"}).json()
    line = res["lines"][0]
    assert line["basis"]["kind"] == "live" and line["fair"]["typical"] == 300 and line["verdict"] == "very_high"


def test_a_search_never_names_the_village():
    assert place_words("geo:village:IN|Punjab|Sangrur Tahsil|Andheri") == ("Punjab, India", "IN", "India")
    assert place_words("geo:country:US") == ("United States", "US", "United States")


def test_app_is_only_told_a_search_is_possible_when_it_is():
    client = TestClient(create_app(":memory:", demo=False, researcher=Researcher(key="")))
    lines = client.post("/v1/check", json=body(["Atta 5 kg 285", "Tomato 1 kg 40", "Masala dosa 90"])).json()["lines"]
    assert [ln["search"]["online"] for ln in lines] == [False, True, False]
