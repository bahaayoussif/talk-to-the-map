import pytest
from fastapi.testclient import TestClient

from app import nlq
from app.main import app

client = TestClient(app)


def test_parse_target_near_radius_place():
    p = nlq.parse("cafes within 500 m of a metro station in Berlin")
    assert (p["target"], p["near"], p["radius_m"], p["place"]) == ("cafe", "metro station", 500, "Berlin")


def test_parse_variants():
    assert nlq.parse("pharmacies near a hospital in Lisbon")["radius_m"] == nlq.DEFAULT_NEAR_M
    assert nlq.parse("playgrounds within walking distance of a school in Vienna")["radius_m"] == nlq.WALKING_M
    assert nlq.parse("parks within 1.5 km of a train station in New York")["radius_m"] == 1500
    simple = nlq.parse("Bookshops in Edinburgh?")
    assert (simple["target"], simple["near"], simple["place"]) == ("bookshop", None, "Edinburgh")
    with pytest.raises(nlq.QueryError):
        nlq.parse("where is the nearest volcano in Iceland")


def test_build_query_with_area_and_around():
    ql = nlq.build_query(nlq.parse("cafes within 500 m of a metro station in Berlin"))
    assert 'area["name"="Berlin"]->.a;' in ql
    assert 'nwr["railway"="station"]["station"="subway"](area.a)->.near;' in ql
    assert 'nwr["amenity"="cafe"](around.near:500)(area.a);' in ql


def test_build_query_needs_place_or_bbox():
    parsed = nlq.parse("cafes")
    with pytest.raises(nlq.QueryError):
        nlq.build_query(parsed)
    assert "(52.50000,13.30000,52.55000,13.45000)" in nlq.build_query(parsed, [52.5, 13.3, 52.55, 13.45])


def test_api_dry_run_and_mocked_run(monkeypatch):
    dry = client.post("/api/query", json={"text": "bookshops in Edinburgh", "dry_run": True}).json()
    assert dry["count"] == 0 and "shop" in dry["overpass_ql"]

    class FakeResponse:
        status_code = 200
        def raise_for_status(self): pass
        def json(self):
            return {"elements": [{"type": "node", "id": 1, "lat": 55.95, "lon": -3.19, "tags": {"name": "Test Books"}},
                                 {"type": "way", "id": 2, "center": {"lat": 55.96, "lon": -3.2}, "tags": {}}]}

    monkeypatch.setattr(nlq.httpx, "post", lambda *a, **k: FakeResponse())
    body = client.post("/api/query", json={"text": "bookshops in Edinburgh"}).json()
    assert body["count"] == 2 and body["features"][0]["name"] == "Test Books" and body["features"][1]["name"] == "(unnamed)"
    assert client.post("/api/query", json={"text": "volcanoes in Iceland"}).status_code == 422


def test_run_retries_when_overpass_is_busy(monkeypatch):
    class Busy:
        status_code = 502
        def raise_for_status(self): raise nlq.httpx.HTTPError("busy")

    class Ok:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"elements": [{"type": "node", "id": 1, "lat": 1.0, "lon": 2.0}]}

    answers, waits = [Busy(), Busy(), Ok()], []
    monkeypatch.setattr(nlq.httpx, "post", lambda *a, **k: answers.pop(0))
    monkeypatch.setattr(nlq.time, "sleep", waits.append)
    assert len(nlq.run("q")) == 1 and waits == [2, 4]

    monkeypatch.setattr(nlq.httpx, "post", lambda *a, **k: Busy())
    with pytest.raises(nlq.httpx.HTTPError):
        nlq.run("q")
