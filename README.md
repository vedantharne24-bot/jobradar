# jobradar

Search and resume matching over real job postings, refreshed daily from companies' public
job boards. You can search with a normal query, or upload a resume (PDF) and get ranked jobs with a
short reason for each match and the skills you're missing.

Right now it indexes **~14,800 open jobs from 124 companies** (Greenhouse, Lever and Ashby
boards, listed in [`boards.toml`](boards.toml)). None of the sources need an API key.

## How it works

```
 boards.toml ──> fetch (greenhouse / lever / ashby) ──> normalise ──> dedupe ──> postgres
                                                                                   │
                                                  only new / changed jobs ──> embeddings (pgvector)

 query / resume ──┬─> full-text search (tsvector, title > skills > description) ──┐
                  │                                                                 ├─> RRF ──> top 10 ──> LLM re-rank ──> results
                  └─> vector search (hnsw, cosine) ────────────────────────────────┘                  (score, reason, missing skills)
```

**Ingest.** Each source has a small fetcher that maps its JSON into one `JobPosting` model.
The same role is sometimes listed on more than one board, so every job gets a fingerprint
(company + title + first part of the location, normalised) and later copies are skipped.
A job that disappears from its board on the next run gets `closed_at` set instead of being
deleted. If a board fails or returns zero jobs, nothing on it is closed: an empty response is
more likely a broken API than every job closing at once.

**Index.** Embeddings use `nomic-embed-text` (768 dims) on title, company, location, skills
and the first 1,500 characters of the description. The start of a posting is usually the role and
requirements, and the tail is benefits and legal text. A content hash means a daily refresh
only re-embeds jobs that actually changed.

**Retrieval.** Keyword search and vector search each return their top 50, and the two lists
are merged with reciprocal rank fusion (k = 60). RRF only looks at ranks, so there's no need
to make `ts_rank` and cosine distance comparable. Filters (remote, location, level) are
applied inside both queries; for the vector side, pgvector's iterative scan keeps the HNSW
search going when a filter removes most of the candidates.

For a resume, skills are pulled out with a dictionary (see [`skills.py`](jobradar/skills.py)) and
turned into an OR query for the keyword side. The whole resume is embedded for the vector side.

**Re-ranking.** The top 10 go to an LLM in batches of 5. The reply has to validate against a
pydantic schema (`job_id`, `score` 0-100, `matched_skills`, `missing_skills`, `reason`). If it
doesn't, the validation error is sent back once and the model gets a second try. After that:

- results for job ids that weren't in the batch are dropped (the model does invent them)
- a "matched" skill has to actually be in the resume, and a "missing" one can't be
- if a batch fails twice, those jobs keep their retrieval order instead of failing the request

The LLM and embedding clients use the OpenAI-compatible API, so the same code runs against a
local Ollama or a hosted provider (Groq, Gemini, ...) by changing env vars.

## Running it locally

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), Docker and [Ollama](https://ollama.com)
with `nomic-embed-text` and `qwen3:8b` pulled.

```bash
cp .env.example .env
docker compose up -d db                     # postgres 17 + pgvector on port 5442
uv sync
uv run python -m jobradar.cli init-db
uv run python -m jobradar.cli refresh       # ingest all boards + embed (~10 min on a laptop GPU)
uv run uvicorn jobradar.api:app --port 8010 # http://127.0.0.1:8010
```

CLI:

```bash
uv run python -m jobradar.cli search "backend intern python" --level intern
uv run python -m jobradar.cli match evals/profiles/backend_intern.txt --remote
uv run python -m jobradar.cli stats
```

API: `GET /api/search?q=...`, `POST /api/resume` (PDF or TXT file to text),
`POST /api/match`, `GET /api/jobs/{id}`, `GET /api/stats`.

Tests: `uv run pytest` (unit tests, no database or model needed).

## Evaluation

[`evals/`](evals/) has five sample student profiles, a labelling tool that pools results from
all three retrieval modes, and a script that reports P@5 and nDCG@10 per mode (optionally
with re-ranking). See [`evals/README.md`](evals/README.md).

| mode | P@5 | nDCG@10 |
|---|---|---|
| keyword | - | - |
| vector | - | - |
| hybrid | - | - |
| hybrid + LLM re-rank | - | - |

*(labelling in progress, numbers go here once there are enough labels to mean something)*

## Known issues

- **Seniority.** About 60% of the indexed jobs are senior roles, and a student's resume still
  pulls some of them into the top 10. The re-ranker is told to score them low but doesn't
  always do it. The `level` filter works around it for now.
- **Skill dictionary.** Predictable but limited: it only knows ~80 skills, and "Go", "R" and "C"
  are left out on purpose because they match normal English.
- **Level detection** is a regex on the title, so "Software Engineer" with no level word ends
  up as `unspecified`.
- **Speed.** Matching with re-ranking takes ~30 s on an RTX 4060 laptop with `qwen3:8b`. Search
  without the LLM takes well under a second once warm.

## Deploying

- Database: any Postgres with pgvector (Neon and Supabase free tiers both have it).
- App: the `Dockerfile` runs on Render / Railway / Fly; set the env vars from `.env.example`.
- Refresh: [`.github/workflows/refresh.yml`](.github/workflows/refresh.yml) runs
  `jobradar.cli refresh` daily once the repo secrets are set and `REFRESH_ENABLED=true`.
- The embedding model has to be the same for indexing and queries. Hosted embedding models
  often have more than 2,000 dims, which pgvector's HNSW index doesn't support. Set `EMBED_DIM`
  and `EMBED_SEND_DIM=true` for models that can return fewer.
