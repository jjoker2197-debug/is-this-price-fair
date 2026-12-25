"""Any place in the world: search, nearest town, and prices for places that have no bills yet."""

import pytest
from fastapi.testclient import TestClient

from pricefair import places
from pricefair.api import create_app

FEATURES = {
    "andheri": [
        {"osm_key": "place", "osm_value": "village", "name": "Andheri", "county": "Sangrur Tahsil",
         "state": "Punjab", "country": "India", "countrycode": "IN"},
        {"osm_key": "place", "osm_value": "postcode", "name": "148001", "countrycode": "IN"},
        {"osm_key": "shop", "osm_value": "bakery", "name": "Andheri Bakes", "countrycode": "IN"},
    ],
    "germany": [{"osm_key": "place", "osm_value": "country", "name": "Deutschland", "country": "Germany",
                 "countrycode": "DE"}],
    "maharashtra": [{"osm_key": "place", "osm_value": "state", "name": "Maharashtra", "country": "India",
                     "countrycode": "IN"}],
    "bandra": [{"osm_key": "place", "osm_value": "suburb", "name": "Bandra West", "city": "Mumbai",
                "county": "Mumbai Suburban", "state": "Maharashtra", "country": "India", "countrycode": "IN"}],
}


class FakeSearch(places.PlaceSearch):
    calls = 0

    def fetch(self, path, params):
        FakeSearch.calls += 1
        if path == "/reverse":
            return {"features": [{"properties": {"osm_key": "shop", "name": "Corner shop", "city": "Lonavala",
                                                 "county": "Mawal", "state": "Maharashtra", "country": "India",
                                                 "countrycode": "IN"}}]}
        return {"features": [{"properties": p} for p in FEATURES.get(params["q"].lower(), [])]}


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(str(tmp_path / "t.db"), demo=True, place_search=FakeSearch()))


def test_search_finds_villages_and_skips_non_places(client):
    found = client.get("/v1/places", params={"q": "Andheri"}).json()
    assert len(found) == 1
    village = found[0]
    assert village["id"] == "geo:village:IN|Punjab|Sangrur Tahsil|Andheri"
    assert village["label"] == "Sangrur Tahsil, Punjab, India" and village["currency"] == "INR"


def test_country_state_and_suburb(client):
    de = client.get("/v1/places", params={"q": "Germany"}).json()[0]
    assert de["id"] == "geo:country:DE" and de["name"] == "Germany" and de["currency"] == "EUR"
    assert client.get("/v1/places", params={"q": "Maharashtra"}).json()[0]["id"] == "geo:state:IN|Maharashtra"
    suburb = client.get("/v1/places", params={"q": "Bandra"}).json()[0]
    assert suburb["id"] == "geo:suburb:IN|Maharashtra|Mumbai Suburban|Mumbai|Bandra West"


def test_searches_are_cached(client):
    before = FakeSearch.calls
    client.get("/v1/places", params={"q": "Andheri"})
    client.get("/v1/places", params={"q": "andheri "})
    assert FakeSearch.calls - before == 1


def test_nearest_town_from_a_point(client):
    near = client.get("/v1/places/near", params={"lat": 18.7512, "lon": 73.4019}).json()
    assert near["id"] == "geo:place:IN|Maharashtra|Mawal|Lonavala" and near["name"] == "Lonavala"


def test_any_indian_village_gets_prices(client):
    body = {"region_id": "geo:village:IN|Punjab|Sangrur Tahsil|Andheri", "currency": "INR",
            "rows": ["Car AC service 2600", "Wheel alignment 650"]}
    res = client.post("/v1/check", json=body).json()
    assert res["prices_here"] is True
    assert all(ln["verdict"] != "unknown" for ln in res["lines"])
    assert res["lines"][0]["basis"]["region_id"] == "geo:in/punjab/sangrur-tahsil/andheri"


def test_other_countries_get_a_labelled_estimate(client):
    body = {"region_id": "geo:country:DE", "currency": "EUR", "rows": ["Car AC service 60", "CBC test 400"]}
    res = client.post("/v1/check", json=body).json()
    assert res["prices_here"] is True and res["basis_kinds"]
    cbc = res["lines"][1]
    assert cbc["basis"]["kind"] == "estimate" and cbc["basis"]["sources"]
    assert cbc["verdict"] == "very_high"  # 400 euros for a blood count
    assert cbc["fair"]["high"] < 40_00


def test_country_without_a_price_level_still_gets_an_estimate(client):
    body = {"region_id": "geo:country:VE", "currency": "VES", "rows": ["Car AC service 90"]}
    res = client.post("/v1/check", json=body).json()
    assert res["prices_here"] is True and res["lines"][0]["basis"]["kind"] == "estimate"


def test_bill_in_another_currency_is_converted(client):
    def cbc(currency):
        body = {"region_id": "geo:country:DE", "currency": currency, "rows": ["CBC test 10"]}
        return client.post("/v1/check", json=body).json()["lines"][0]
    euro, yen = cbc("EUR"), cbc("JPY")
    assert euro["fair"] and yen["fair"]
    assert yen["fair"]["typical"] > 50 * euro["fair"]["typical"]  # a euro is well over 50 yen


@pytest.mark.parametrize("bad", ["geo:village:IND|Punjab", "geo:spaceship:IN|X", "geo:village:IN|a|b|c|d|e",
                                 "geo:village:IN|" + "x" * 61, "geo:village:IN||x"])
def test_bad_place_ids_are_refused(client, bad):
    body = {"region_id": bad, "currency": "INR", "rows": ["Labour 300"]}
    assert client.post("/v1/check", json=body).status_code == 422


def test_country_endpoint(client):
    assert client.get("/v1/countries/in").json() == {"id": "geo:country:IN", "country_code": "IN", "currency": "INR"}
    assert client.get("/v1/countries/zz").status_code == 404


class RefusedSearch(places.PlaceSearch):
    """Photon refuses (as it does from some cloud hosts); the backup answers like Nominatim."""

    def __init__(self):
        super().__init__()
        self.backup_calls = []

    def fetch(self, path, params):
        raise places.PlaceSearchUnavailable("Connection refused")

    def fetch_backup(self, path, params):
        self.backup_calls.append((path, params))
        if path == "/reverse":
            return {"category": "place", "type": "village", "addresstype": "village", "name": "Tungarli",
                    "address": {"village": "Tungarli", "county": "Mawal Subdistrict", "state_district": "Pune District",
                                "state": "Maharashtra", "country": "India", "country_code": "in"}}
        if params.get("featureType") == "country":
            return []
        return [
            {"category": "place", "type": "village", "addresstype": "village", "name": "Andheri",
             "address": {"village": "Andheri", "county": "Sangrur Tahsil", "state_district": "Sangrur",
                         "state": "Punjab", "postcode": "148001", "country": "India", "country_code": "in"}},
            {"category": "place", "type": "suburb", "addresstype": "suburb", "name": "Andheri West",
             "address": {"suburb": "Andheri West", "city": "Mumbai", "state_district": "Mumbai Suburban District",
                         "state": "Maharashtra", "country": "India", "country_code": "in"}},
            {"category": "boundary", "type": "administrative", "addresstype": "state", "name": "Punjab",
             "address": {"state": "Punjab", "country": "India", "country_code": "in"}},
        ]


def test_backup_search_gives_the_same_places_when_photon_refuses():
    search = RefusedSearch()
    found = search.search("Andheri")
    assert found[0]["id"] == "geo:village:IN|Punjab|Sangrur Tahsil|Andheri"
    assert found[1]["id"] == "geo:suburb:IN|Maharashtra|Mumbai Suburban District|Mumbai|Andheri West"
    assert found[2]["id"] == "geo:state:IN|Punjab"
    assert search.search("andheri") == found and len(search.backup_calls) == 2  # cached


def test_backup_reverse_finds_the_village():
    place = RefusedSearch().reverse(18.7512, 73.4071)
    assert place["name"] == "Tungarli" and place["label"] == "Mawal Subdistrict, Maharashtra, India"


def test_backup_is_not_asked_for_two_letters():
    search = RefusedSearch()
    with pytest.raises(places.PlaceSearchUnavailable):
        search.search("An")
    assert search.backup_calls == []
