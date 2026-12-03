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
DEFAULT_NEAR_M, WALKING_M, MAX_RESULTS = 300, 800, 200
# The public server queues requests when busy (30-40 s is common) and answers 429/502/503/504 when the queue is full.
TIMEOUT_S, RETRIES, BUSY = 90, 3, {429, 502, 503, 504}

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
PLACE = re.compile(r"\bin\s+((?:the\s+)?[A-Z][\w'’.-]*(?:[ ,]+[A-Z][\w'’.-]*)*)\s*\??\s*$")


class QueryError(ValueError):
    """The question could not be turned into a map query."""


def parse(text: str) -> dict:
    place_match = PLACE.search(text.strip())
    place = place_match[1].strip() if place_match else None
    body = text[: place_match.start()] if place_match else text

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
        after = [k for s, _, k in found if s > relation.start() and k != target]
        near = after[0] if after else None
    radius = None
    if near:
        r = RADIUS.search(body)
        if r:
            radius = int(float(r[1]) * (1000 if r[2].lower().startswith("k") else 1))
        else:
            radius = WALKING_M if "walking distance" in body.lower() else DEFAULT_NEAR_M
    return {"target": target, "target_tags": CATEGORIES[target][1], "near": near,
            "near_tags": CATEGORIES[near][1] if near else None, "radius_m": radius, "place": place}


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


def build_query(parsed: dict, bbox: list[float] | None = None, limit: int = MAX_RESULTS) -> str:
    """bbox is [south, west, north, east], used when the question names no place."""
    if parsed.get("place"):
        name = parsed["place"].replace('"', "")
        header, scope = f'area["name"="{name}"]->.a;\n', "(area.a)"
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


def run(query: str) -> list[dict]:
    for attempt in range(RETRIES + 1):
        res = httpx.post(OVERPASS_URL, data={"data": query}, timeout=TIMEOUT_S,
                         headers={"User-Agent": "talk-to-the-map-demo/1.0"})
        if res.status_code not in BUSY or attempt == RETRIES:
            break
        time.sleep(2 * 2 ** attempt)  # 2, 4, 8 s
    res.raise_for_status()
    return to_features(res.json().get("elements", []))
