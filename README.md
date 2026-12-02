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

Open http://localhost:8080 (API docs at http://localhost:8000/docs). The
Docker files were written carefully but could not be built in the environment
that produced this project, so treat the first build as a test.

## How it works

- `app/nlq.py`: rule-based parser (what, near what, how far, where), Overpass QL builder, result conversion.
- `app/llm.py`: optional parsing by an open-source model through Ollama, for phrasings the rules miss.
- `app/main.py`: `POST /api/query` (with `dry_run` to see the query only), `GET /api/examples`.

## Use real data

The project runs immediately on a small bundled sample. To switch to real data:

No download needed: data comes live from **OpenStreetMap** through the public Overpass API. Set `OVERPASS_URL` to use a different Overpass server.

Optional open-source language model, served locally by [Ollama](https://ollama.com):

```bash
ollama pull llama3.2
LLM_ENABLED=1 uvicorn app.main:app --reload
```

Any Ollama model works: set `LLM_MODEL`. With Docker: `LLM_ENABLED=1 docker compose --profile llm up --build`, then `docker compose exec ollama ollama pull llama3.2`.

## What is real and what is not

- Live queries against Overpass were **not run from the build environment**; the tests check the parser and the generated query, and mock the network call. Try the examples first.
- The rules know about two dozen place types (see `CATEGORIES`). Anything else needs the language-model path or a new entry.
- Places are matched by exact name (`in Berlin`). Names shared by several places will search all of them.
- The public Overpass server is rate-limited and meant for light use.
