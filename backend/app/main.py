"""FastAPI service: a question in, an Overpass query and map features out."""
from __future__ import annotations

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import llm, nlq

app = FastAPI(title="Talk to the Map")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

EXAMPLES = [
    "cafes within 500 m of a metro station in Berlin",
    "pharmacies near a hospital in Hamburg",
    "playgrounds within walking distance of a school in Paris",
    "bookshops in Amsterdam",
]


class Question(BaseModel):
    text: str = Field(min_length=3)
    bbox: list[float] | None = Field(None, description="[south, west, north, east] of the visible map")
    dry_run: bool = Field(False, description="build the query but do not send it to Overpass")


@app.get("/api/examples")
def examples():
    return {"examples": EXAMPLES, "categories": sorted(nlq.CATEGORIES), "llm_enabled": llm.enabled()}


@app.post("/api/query")
def query(q: Question):
    try:
        try:
            parsed, method = nlq.parse(q.text), "rules"
        except nlq.QueryError:
            parsed = llm.parse(q.text) if llm.enabled() else None
            if not parsed:
                raise
            method = "llm"
        where = nlq.geocode(parsed.get("place"))
        ql = nlq.build_query(parsed, q.bbox, where=where)
    except nlq.QueryError as err:
        raise HTTPException(status_code=422, detail=str(err))
    out = {"parsed": parsed, "parse_method": method, "place_found": where["label"] if where else None,
           "overpass_ql": ql, "features": [], "count": 0}
    if q.dry_run:
        return out
    try:
        out["features"] = nlq.run(ql)
    except nlq.OverpassBusy as err:
        raise HTTPException(status_code=503, headers={"Retry-After": "30"},
                            detail=f"The Overpass server is busy or rate-limiting ({err}). Wait half a minute and try again.")
    except nlq.OverpassTimeout as err:
        raise HTTPException(status_code=504,
                            detail=f"The Overpass server took too long ({err}). Try a smaller area or radius.")
    except httpx.HTTPError as err:
        raise HTTPException(status_code=502, detail=f"The Overpass server did not answer: {err}")
    out["count"] = len(out["features"])
    return out
