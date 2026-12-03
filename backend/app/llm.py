"""Optional parsing by an open-source model (served by Ollama) for questions the rules cannot handle.

Enable it with LLM_ENABLED=1. Defaults: Ollama on this machine and the llama3.2
model. Override with LLM_BASE_URL and LLM_MODEL; any server that speaks the
OpenAI chat format works. The model returns OSM tags directly, so it can cover
place types missing from CATEGORIES. Not exercised by the tests: it needs a
running model server.
"""
from __future__ import annotations

import json
import os
import re

import httpx

PROMPT = """Turn the question into JSON for an OpenStreetMap search. Keys:
target_tags: list with the one "key=value" OSM tag for the thing wanted, in real OSM tagging (amenity=..., shop=..., leisure=..., tourism=..., natural=...)
near_tags: list with the one "key=value" tag of a second kind of thing it must be near, or null when the question names only one kind of thing
radius_m: integer metres for "near" (default 300), or null when near_tags is null
place: city or area name exactly as written in the question, or null
The place is never a tag. Reply with JSON only.

Question: florists in Ghent
{"target_tags": ["shop=florist"], "near_tags": null, "radius_m": null, "place": "Ghent"}

Question: hairdressers within 400 m of a tram stop in Basel
{"target_tags": ["shop=hairdresser"], "near_tags": ["railway=tram_stop"], "radius_m": 400, "place": "Basel"}

Question: is there a campsite close to a beach
{"target_tags": ["tourism=camp_site"], "near_tags": ["natural=beach"], "radius_m": 300, "place": null}

Question: """
TAG = re.compile(r"^[a-z][a-z_:]*=[a-z0-9_]+$")  # drops free text ("dentist") and names used as tags ("name=Rome")


def _tags(value) -> list[str]:
    return [t for t in value or [] if isinstance(t, str) and TAG.match(t) and not t.startswith("name")]


def enabled() -> bool:
    return os.getenv("LLM_ENABLED", "").lower() in ("1", "true", "yes")


def parse(text: str) -> dict | None:
    try:
        res = httpx.post(
            os.getenv("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {os.getenv('LLM_API_KEY', 'ollama')}"},
            json={"model": os.getenv("LLM_MODEL", "llama3.2"), "temperature": 0, "response_format": {"type": "json_object"},
                  "messages": [{"role": "user", "content": PROMPT + text}]},
            timeout=120,
        )
        res.raise_for_status()
        content = res.json()["choices"][0]["message"]["content"]
        data = json.loads(content[content.index("{"): content.rindex("}") + 1])
        tags = _tags(data.get("target_tags"))
        if not tags:
            return None
        near = _tags(data.get("near_tags")) or None
        return {"target": tags[0], "target_tags": tags, "near": near[0] if near else None, "near_tags": near,
                "radius_m": int(data.get("radius_m") or 300) if near else None, "place": data.get("place")}
    except Exception:
        return None
