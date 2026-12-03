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

- `app/nlq.py`: rule-based parser (what, near what, how far, where), Overpass QL builder, result conversion.
- `app/llm.py`: optional parsing by an open-source model through Ollama, for phrasings the rules miss.
- `app/main.py`: `POST /api/query` (with `dry_run` to see the query only), `GET /api/examples`.

## Use real data

No download needed: data comes live from **OpenStreetMap** through the public Overpass API. Set `OVERPASS_URL` to use a different Overpass server.

Optional open-source language model, served locally by [Ollama](https://ollama.com):

```bash
ollama pull llama3.2
LLM_ENABLED=1 uvicorn app.main:app --reload
```

Any Ollama model works: set `LLM_MODEL`. With Docker: `LLM_ENABLED=1 docker compose --profile llm up --build`, then `docker compose exec ollama ollama pull llama3.2`.

## What is real and what is not

- The 6 tests check the parser, the generated query and the retry logic, and mock the network call (6 passed in 0.23 s on Python 3.13).
- Live queries were run through the Docker stack against the public Overpass server on 2026-12-03. The four bundled examples returned 200, 25, 200 and 89 places (200 is the result cap) and took 42 to 53 s each.
- The public server was at capacity during that run: many requests were refused with 502 before any work was done. The backend retries a busy server three times (after 2, 4 and 8 s) and waits up to 90 s per attempt, so a search can be slow, and can still fail with a 502 when the server stays full.
- The rules know about two dozen place types (see `CATEGORIES`). Anything else needs the language-model path or a new entry.
- Places are matched by the exact OpenStreetMap `name`, which is usually the local one. Measured: `in Lisbon` (mapped as Lisboa) and `in Edinburgh` (mapped as City of Edinburgh) return nothing, and `in Vienna` (mapped as Wien) returns playgrounds from other places called Vienna. Names shared by several places will search all of them.
- The public Overpass server is rate-limited and meant for light use.
- The language-model path (`LLM_ENABLED=1`, Ollama) was not run and has no tests.
