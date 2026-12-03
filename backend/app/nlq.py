"""Plain-language place questions -> Overpass QL -> OpenStreetMap features.

    "cafes within 500 m of a metro station in Berlin"

The parser is rule-based so every step is inspectable: which thing you want,
what it should be near, how far, and where. `llm.py` can take over parsing for
phrasings the rules do not cover.
"""
from __future__ import annotations

import os
import re
import time

import httpx

OVERPASS_URL = os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
# Looks up which place a name means. Set NOMINATIM_URL to an empty value to match by name only.
NOMINATIM_URL = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
USER_AGENT = {"User-Agent": "talk-to-the-map-demo/1.0"}
_places: dict[str, dict] = {}  # successful lookups, so each name is asked for once
DEFAULT_NEAR_M, WALKING_M, MAX_RESULTS = 300, 800, 200
# The public server queues requests when busy (30-40 s is common) and answers 429/502/503/504 when the queue is full.
TIMEOUT_S, RETRIES, BUSY, MAX_WAIT_S = 90, 3, {429, 502, 503, 504}, 30

# key: (regex of ways people say it, OSM tag filters)
CATEGORIES: dict[str, tuple[str, list[str]]] = {
    "metro station": (r"(metro|subway|underground|u-bahn) stations?", ["railway=station", "station=subway"]),
    "train station": (r"(train|railway|rail) stations?", ["railway=station"]),
    "bus stop": (r"bus (stops?|stations?)", ["highway=bus_stop"]),
    "charging station": (r"(ev |electric )?charging (stations?|points?)", ["amenity=charging_station"]),
    "fuel station": (r"(gas|petrol|fuel|filling) stations?", ["amenity=fuel"]),
    "cafe": (r"caf[eé]s?|coffee shops?|coffee", ["amenity=cafe"]),
    "restaurant": (r"restaurants?|places to eat", ["amenity=restaurant"]),
    "bar": (r"bars?|pubs?", ["amenity~\"^(bar|pub)$\""]),
    "pharmacy": (r"pharmac(y|ies)|chemists?|drug ?stores?", ["amenity=pharmacy"]),
    "hospital": (r"hospitals?", ["amenity=hospital"]),
    "school": (r"schools?", ["amenity=school"]),
    "bank": (r"banks?", ["amenity=bank"]),
    "atm": (r"atms?|cash machines?", ["amenity=atm"]),
    "library": (r"librar(y|ies)", ["amenity=library"]),
    "cinema": (r"cinemas?|movie theat(er|re)s?", ["amenity=cinema"]),
    "supermarket": (r"supermarkets?|grocery stores?", ["shop=supermarket"]),
    "bakery": (r"baker(y|ies)", ["shop=bakery"]),
    "bookshop": (r"book ?(shops?|stores?)", ["shop=books"]),
    "park": (r"parks?", ["leisure=park"]),
    "playground": (r"playgrounds?", ["leisure=playground"]),
    "gym": (r"gyms?|fitness cent(er|re)s?", ["leisure=fitness_centre"]),
    "hotel": (r"hotels?", ["tourism=hotel"]),
    "museum": (r"museums?", ["tourism=museum"]),
}
RELATION = re.compile(r"\b(within|near|nearby|close to|next to|around|by|walking distance)\b", re.I)
RADIUS = re.compile(r"within\s+(\d+(?:\.\d+)?)\s*(km|kilomet(?:er|re)s?|m|met(?:er|re)s?)\b", re.I)
PLACE = re.compile(r"\b[Ii]n\s+((?:the\s+)?[A-Z][\w'’.-]*(?:[ ,]+[A-Z][\w'’.-]*)*)")


class QueryError(ValueError):
    """The question could not be turned into a map query."""


class OverpassBusy(RuntimeError):
    """The Overpass server kept refusing the request (rate limit or full queue)."""


class OverpassTimeout(RuntimeError):
    """The Overpass server did not finish the query in time."""


def parse(text: str) -> dict:
    places = list(PLACE.finditer(text))
    place_match = places[-1] if places else None  # the place can sit anywhere: "parks in Paris with a playground nearby"
    place = place_match[1].strip(" ,.") if place_match else None
    body = text[: place_match.start()] + " " + text[place_match.end():] if place_match else text

    found = []
    for key, (pattern, tags) in CATEGORIES.items():
        for m in re.finditer(rf"\b(?:{pattern})\b", body, re.I):
            if not any(m.start() < e and s < m.end() for s, e, _ in found):  # earlier (more specific) keys win overlaps
                found.append((m.start(), m.end(), key))
    found.sort()
    if not found:
        raise QueryError("I could not tell what kind of place you are looking for. Try: cafes, pharmacies, parks...")

    relation = RELATION.search(body)
    target, near = found[0][2], None
    if relation:
        others = [(s, k) for s, _, k in found if k != target]
        after = [k for s, k in others if s > relation.start()]
        # "... with a playground nearby": the relation word comes last, so take the second thing named
        near = after[0] if after else others[0][1] if others else None
    radius = None
    if near:
        r = RADIUS.search(body)
        if r:
            radius = int(float(r[1]) * (1000 if r[2].lower().startswith("k") else 1))
        else:
            radius = WALKING_M if "walking distance" in body.lower() else DEFAULT_NEAR_M
    return {"target": target, "target_tags": CATEGORIES[target][1], "near": near,
            "near_tags": CATEGORIES[near][1] if near else None, "radius_m": radius, "place": place}


def geocode(place: str) -> dict | None:
    """Nominatim's best match for a place name: {"label", "area_id"} or, for a place mapped as a point, {"label", "bbox"}.

    None when the lookup is switched off, fails or finds nothing; the query then falls back to matching by name.
    """
    if not NOMINATIM_URL or not place:
        return None
    key = place.lower()
    if key not in _places:
        try:
            res = httpx.get(NOMINATIM_URL, params={"q": place, "format": "jsonv2", "limit": 1}, timeout=10,
                            headers={**USER_AGENT, "Accept-Language": "en"})
            res.raise_for_status()
            hit = res.json()[0]
            found = {"label": hit["display_name"]}
            if hit["osm_type"] in ("relation", "way"):  # Overpass area ids are the OSM id plus a fixed offset
                found["area_id"] = int(hit["osm_id"]) + (3_600_000_000 if hit["osm_type"] == "relation" else 2_400_000_000)
            else:
                south, north, west, east = (float(v) for v in hit["boundingbox"])
                found["bbox"] = [south, west, north, east]
        except (httpx.HTTPError, LookupError, ValueError, TypeError):
            return None
        _places[key] = found
    return _places[key]


def _filters(tags: list[str]) -> str:
    out = []
    for tag in tags:
        if "~" in tag:
            key, value = tag.split("~", 1)
            out.append(f'["{key}"~{value}]')
        else:
            key, value = tag.split("=", 1)
            out.append(f'["{key}"="{value}"]')
    return "".join(out)


def build_query(parsed: dict, bbox: list[float] | None = None, limit: int = MAX_RESULTS, where: dict | None = None) -> str:
    """bbox is [south, west, north, east], used when the question names no place. where is the result of geocode()."""
    if parsed.get("place") and where and where.get("area_id"):
        header, scope = f"area(id:{int(where['area_id'])})->.a;\n", "(area.a)"
    elif parsed.get("place") and where and where.get("bbox"):
        header, scope = "", "({:.5f},{:.5f},{:.5f},{:.5f})".format(*where["bbox"])
    elif parsed.get("place"):
        name = parsed["place"].replace('"', "").replace("\\", "")
        # OSM names are local ("München"); name:en catches the English one ("Munich"). "the Bronx" is mapped as "The Bronx".
        names = [name] if not name.lower().startswith("the ") else ["The " + name[4:], name[4:]]
        areas = "".join(f'area["{key}"="{n}"];' for n in names for key in ("name", "name:en"))
        header, scope = f"({areas})->.a;\n", "(area.a)"
    elif bbox and len(bbox) == 4:
        header, scope = "", "({:.5f},{:.5f},{:.5f},{:.5f})".format(*bbox)
    else:
        raise QueryError('Add a place to the question, for example "... in Berlin", or move the map and search this area.')
    lines = ["[out:json][timeout:25];", header.rstrip()] if header else ["[out:json][timeout:25];"]
    target = _filters(parsed["target_tags"])
    if parsed.get("near_tags"):
        lines.append(f"nwr{_filters(parsed['near_tags'])}{scope}->.near;")
        lines.append(f"nwr{target}(around.near:{int(parsed['radius_m'])}){scope};")
    else:
        lines.append(f"nwr{target}{scope};")
    lines.append(f"out center {int(limit)};")
    return "\n".join(lines)


def to_features(elements: list[dict]) -> list[dict]:
    features = []
    for el in elements:
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lon is None:
            continue
        tags = el.get("tags", {})
        features.append({"id": f"{el.get('type', 'node')}/{el.get('id')}", "name": tags.get("name", "(unnamed)"),
                         "lat": lat, "lon": lon, "address": " ".join(filter(None, [tags.get("addr:street"), tags.get("addr:housenumber")])),
                         "website": tags.get("website", "")})
    return features


def _wait(res, attempt: int) -> float:
    """Seconds to wait before the next try: the server's Retry-After if it sent one, else 2, 4, 8."""
    try:
        asked = float(res.headers.get("Retry-After", 0))
    except ValueError:
        asked = 0
    return min(max(asked, 2 * 2 ** attempt), MAX_WAIT_S)


def run(query: str) -> list[dict]:
    res, timed_out = None, False
    for attempt in range(RETRIES + 1):
        try:
            res = httpx.post(OVERPASS_URL, data={"data": query}, timeout=TIMEOUT_S, headers=USER_AGENT)
        except httpx.TimeoutException:
            if timed_out:  # one more try is enough; a third would keep the user waiting for minutes
                raise OverpassTimeout(f"no answer within {TIMEOUT_S} s, twice")
            timed_out = True
            continue
        if res.status_code not in BUSY:
            break
        if attempt < RETRIES:
            time.sleep(_wait(res, attempt))
    if res is None:
        raise OverpassTimeout(f"no answer within {TIMEOUT_S} s")
    if res.status_code in BUSY:
        raise OverpassBusy(f"status {res.status_code} after {RETRIES + 1} tries")
    res.raise_for_status()
    data = res.json()
    remark = data.get("remark", "")  # Overpass reports its own query timeout inside a 200 answer
    if "timed out" in remark or "out of memory" in remark:
        raise OverpassTimeout(remark)
    return to_features(data.get("elements", []))
