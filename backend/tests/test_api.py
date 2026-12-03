import pytest
from fastapi.testclient import TestClient

from app import llm, nlq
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
    assert '(area["name"="Berlin"];area["name:en"="Berlin"];)->.a;' in ql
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
        status_code, headers = 200, {}
        def raise_for_status(self): pass
        def json(self):
            return {"elements": [{"type": "node", "id": 1, "lat": 55.95, "lon": -3.19, "tags": {"name": "Test Books"}},
                                 {"type": "way", "id": 2, "center": {"lat": 55.96, "lon": -3.2}, "tags": {}}]}

    monkeypatch.setattr(nlq.httpx, "post", lambda *a, **k: FakeResponse())
    body = client.post("/api/query", json={"text": "bookshops in Edinburgh"}).json()
    assert body["count"] == 2 and body["features"][0]["name"] == "Test Books" and body["features"][1]["name"] == "(unnamed)"
    assert client.post("/api/query", json={"text": "volcanoes in Iceland"}).status_code == 422


def test_parse_place_in_the_middle_and_trailing_relation():
    p = nlq.parse("parks in Paris with a playground nearby")
    assert (p["target"], p["near"], p["radius_m"], p["place"]) == ("park", "playground", nlq.DEFAULT_NEAR_M, "Paris")
    assert nlq.parse("In Oslo, gyms within 2 kilometres of a park")["place"] == "Oslo"


def test_build_query_english_and_the_names():
    assert 'area["name:en"="Munich"];' in nlq.build_query(nlq.parse("libraries in Munich"))
    ql = nlq.build_query(nlq.parse("banks in the Bronx"))
    assert 'area["name"="The Bronx"];' in ql and 'area["name"="Bronx"];' in ql


class Answer:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self.body, self.headers = status, body or {"elements": []}, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise nlq.httpx.HTTPError(str(self.status_code))

    def json(self):
        return self.body


def answers(monkeypatch, queue):
    """Make httpx.post return (or raise) the queued items in order; collect the sleeps."""
    waits = []

    def post(*a, **k):
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(nlq.httpx, "post", post)
    monkeypatch.setattr(nlq.time, "sleep", waits.append)
    return waits


def test_run_retries_when_overpass_is_busy(monkeypatch):
    one = {"elements": [{"type": "node", "id": 1, "lat": 1.0, "lon": 2.0}]}
    waits = answers(monkeypatch, [Answer(502), Answer(429, headers={"Retry-After": "7"}), Answer(504), Answer(200, one)])
    assert len(nlq.run("q")) == 1 and waits == [2, 7, 8]

    waits = answers(monkeypatch, [Answer(429, headers={"Retry-After": "600"})])
    with pytest.raises(nlq.OverpassBusy):
        nlq.run("q")
    assert waits == [nlq.MAX_WAIT_S] * nlq.RETRIES


def test_run_timeouts(monkeypatch):
    slow = nlq.httpx.ReadTimeout("slow")
    answers(monkeypatch, [slow, Answer(200)])
    assert nlq.run("q") == []
    answers(monkeypatch, [slow])
    with pytest.raises(nlq.OverpassTimeout):
        nlq.run("q")
    answers(monkeypatch, [Answer(200, {"elements": [], "remark": "runtime error: Query timed out in \"query\" at line 3 after 26 seconds."})])
    with pytest.raises(nlq.OverpassTimeout):
        nlq.run("q")


def test_api_reports_busy_and_timeout(monkeypatch):
    answers(monkeypatch, [Answer(429)])
    res = client.post("/api/query", json={"text": "bookshops in Edinburgh"})
    assert res.status_code == 503 and res.headers["Retry-After"] == "30"
    answers(monkeypatch, [nlq.httpx.ReadTimeout("slow")])
    assert client.post("/api/query", json={"text": "bookshops in Edinburgh"}).status_code == 504


def test_llm_answer_is_cleaned(monkeypatch):
    def reply(content):
        monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: Answer(200, {"choices": [{"message": {"content": content}}]}))
        return llm.parse("q")

    p = reply('{"target_tags": ["natural=volcano", "Landform"], "near_tags": ["name=Iceland"], "radius_m": 300, "place": "Iceland"}')
    assert (p["target_tags"], p["near_tags"], p["radius_m"], p["place"]) == (["natural=volcano"], None, None, "Iceland")
    assert reply('{"target_tags": ["dentist"], "place": "Lyon"}') is None
    assert reply("sorry, no idea") is None
