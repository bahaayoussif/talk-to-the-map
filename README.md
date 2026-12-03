# Talk to the Map

**Portfolio role:** AI Engineer (geospatial)

Ask for places in plain language, such as *cafes within 500 m of a metro station in Berlin*. The question becomes an Overpass query you can read, and the results are drawn on a map.

Stack: Python, FastAPI, React (Vite).

## Run it

Backend (Python 3.10+):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Frontend (Node 18+), in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server forwards `/api` calls to the backend on port 8000.
Interactive API docs are at http://localhost:8000/docs.

Tests:

```bash
cd backend && pytest
```

## Run it with Docker

```bash
docker compose up --build
```

Open http://localhost:8080 (API docs at http://localhost:8000/docs).

Measured on an Apple Silicon Mac with Docker 29.9.3, base images already
pulled: a clean `docker compose build --no-cache` took 17 s, and the images
are 200 MB (backend) and 50 MB (frontend). The frontend bundle is 296 kB
(91 kB gzipped).

## How it works

- `app/nlq.py`: rule-based parser (what, near what, how far, where), place lookup, Overpass QL builder, result conversion.
- `app/llm.py`: optional parsing by an open-source model through Ollama, for phrasings the rules miss.
- `app/main.py`: `POST /api/query` (with `dry_run` to see the query only), `GET /api/examples`.

## Use real data

No download needed: data comes live from **OpenStreetMap** through the public Overpass API. Set `OVERPASS_URL` to use a different Overpass server. Place names are looked up with the public Nominatim service; set `NOMINATIM_URL` to use another server, or to an empty value to match places by name only.

Optional open-source language model, served locally by [Ollama](https://ollama.com):

```bash
ollama pull llama3.2
LLM_ENABLED=1 uvicorn app.main:app --reload
```

Any Ollama model works: set `LLM_MODEL`. With Docker: `LLM_ENABLED=1 docker compose --profile llm up --build`, then `docker compose exec ollama ollama pull llama3.2`.

## What is real and what is not

- The 13 tests check the parser, the place lookup, the generated query, the retry, timeout and rate-limit handling, and the cleaning of the language model's answer. They mock every network call (13 passed in 0.25 s on Python 3.13).
- Live queries were run against the public Overpass server on 2026-12-03. Of 15 varied questions, 14 returned places and 1 returned nothing (`libraries in Copenhagen`, fixed since by the place lookup). Each took 38 to 102 s; the server was at capacity and refused many requests before doing any work.
- A busy or rate-limiting server (429, 502, 503, 504) is retried three times, waiting 2, 4 and 8 s or the server's `Retry-After` (30 s at most). A request that gets no answer in 90 s is retried once. After that the API answers 503 (busy, with `Retry-After`) or 504 (too slow), so a search can be slow and can still fail.
- The rules know about two dozen place types (see `CATEGORIES`). Anything else needs the language-model path or a new entry. A type the rules do not know can be mistaken for one they do: `veterinarians within 1 km of a dog park` is read as a search for parks.
- A place name is resolved by Nominatim, which picks the best-known match, and the search runs inside that one area. Measured through the Docker stack: `in Edinburgh` now finds 57 bookshops in the City of Edinburgh, and `in Vienna`, `in Dublin`, `in Paris` and `in San Francisco` return places only in Austria, Ireland, France and California (before, each also returned places in other countries). The matched place is shown above the results.
- A place that OpenStreetMap maps as a point has no boundary, so the search uses the rectangle Nominatim gives for it, which can reach past the real limits. `in Copenhagen` works this way (69 libraries).
- The best-known match can be the wrong one if you meant a smaller namesake (Paris in Texas); write `in Paris, Texas`.
- If Nominatim cannot be reached or finds nothing, the place is matched by its exact OpenStreetMap name or English name, which misses some places and searches every place sharing the name.
- The public Overpass and Nominatim servers are rate-limited and meant for light use. Lookups are remembered while the backend runs, so each place name is asked for once.
- The language-model path was run with llama3.2 in the Ollama container (CPU, 3 to 11 s per question) on 8 questions the rules cannot handle. It named the right place in all 8, but chose a tag that exists in OpenStreetMap for only 1 (`volcanoes in Iceland` -> `natural=volcano`, 114 places live). The others got plausible but wrong tags such as `shop=dentist` or `shop=post_office`, which find nothing. Treat this path as a fallback that often returns an empty map; a larger model may do better and was not tried.
