"""'I paid this amount': sharing a bill's prices on a clear yes, and keeping shared prices across restarts."""

from fastapi.testclient import TestClient

from pricefair.api import create_app
from pricefair.persist import Persist

PLACE = "geo:village:IN|Punjab|Sangrur Tahsil|Andheri"
BILL = {"region_id": PLACE, "currency": "INR", "rows": ["CBC test 300", "Wheel alignment 550"]}


def _app(tmp_path, keeper=None, name="a.db"):
    return TestClient(create_app(str(tmp_path / name), demo=False, persist=keeper))



def test_nothing_is_shared_without_a_yes(tmp_path):
    c = _app(tmp_path)
    res = c.post("/v1/check", json=BILL).json()
    assert res["shareable_lines"] == 2
    out = c.post(f"/v1/checks/{res['check_id']}/outcome", json={"paid_as_quoted": True}).json()
    assert out["shared"] == 0


def test_paid_and_shared_adds_confirmed_prices_once(tmp_path):
    c = _app(tmp_path)
    res = c.post("/v1/check", json=BILL).json()
    body = {"paid_as_quoted": True, "share": True, "device_id": "phone-1"}
    assert c.post(f"/v1/checks/{res['check_id']}/outcome", json=body).json()["shared"] == 2
    assert c.post(f"/v1/checks/{res['check_id']}/outcome", json=body).json()["shared"] == 0
    again = c.post("/v1/check", json=BILL).json()
    assert again["lines"][0]["basis"]["local_points"] == 1
    assert again["lines"][0]["basis"]["kind"] == "local"


def test_shared_prices_survive_a_restart(tmp_path):
    keeper_url = f"sqlite:///{tmp_path / 'outside.db'}"
    c = _app(tmp_path, Persist(keeper_url), "first.db")
    assert c.get("/health").json()["shared_prices_kept"] is True
    res = c.post("/v1/check", json=BILL).json()
    c.post(f"/v1/checks/{res['check_id']}/outcome", json={"paid_as_quoted": True, "share": True, "device_id": "p"})
    # A new server with an empty disk reads the shared prices back.
    c2 = _app(tmp_path, Persist(keeper_url), "second.db")
    assert c2.get("/health").json()["shared_prices"] == 2
    again = c2.post("/v1/check", json=BILL).json()
    assert again["lines"][0]["basis"]["local_points"] == 1


def test_sharing_switch_on_saves_quotes_outside_too(tmp_path):
    keeper_url = f"sqlite:///{tmp_path / 'outside.db'}"
    c = _app(tmp_path, Persist(keeper_url))
    c.post("/v1/check", json={**BILL, "contribute": True, "device_id": "p2"})
    c2 = _app(tmp_path, Persist(keeper_url), "b.db")
    assert c2.get("/health").json()["shared_prices"] == 2


def test_bad_database_address_does_not_stop_the_server(tmp_path):
    c = _app(tmp_path, Persist("postgresql://nobody@127.0.0.1:1/none?connect_timeout=1"))
    assert c.get("/health").json()["shared_prices_kept"] is False
    assert c.post("/v1/check", json=BILL).status_code == 200
