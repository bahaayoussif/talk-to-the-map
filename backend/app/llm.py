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

import httpx

PROMPT = """Turn the question into JSON for an OpenStreetMap search. Keys:
target_tags: list of "key=value" OSM tags for the thing wanted
near_tags: list of "key=value" tags it must be near, or null
radius_m: integer metres for "near" (default 300), or null
place: city or area name, or null
Reply with JSON only.

Question: """


def enabled() -> bool:
    return os.getenv("LLM_ENABLED", "").lower() in ("1", "true", "yes")


def parse(text: str) -> dict | None:
    try:
        res = httpx.post(
            os.getenv("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {os.getenv('LLM_API_KEY', 'ollama')}"},
            json={"model": os.getenv("LLM_MODEL", "llama3.2"), "temperature": 0,
                  "messages": [{"role": "user", "content": PROMPT + text}]},
            timeout=120,
        )
        res.raise_for_status()
        content = res.json()["choices"][0]["message"]["content"]
        data = json.loads(content[content.index("{"): content.rindex("}") + 1])
        tags = [t for t in data.get("target_tags") or [] if "=" in t]
        if not tags:
            return None
        near = [t for t in data.get("near_tags") or [] if "=" in t] or None
        return {"target": tags[0], "target_tags": tags, "near": near[0] if near else None, "near_tags": near,
                "radius_m": int(data.get("radius_m") or 300) if near else None, "place": data.get("place")}
    except Exception:
        return None
