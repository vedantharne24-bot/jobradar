# jobradar

**Try it: [jobradar-rose-two.vercel.app](https://jobradar-rose-two.vercel.app)**

Search and resume matching over real job postings, refreshed daily from companies' public
job boards. You can search with a normal query, or upload a resume (PDF) and get ranked jobs with a
short reason for each match and the skills you're missing.

Right now it indexes **~14,700 open jobs from 123 companies** (Greenhouse, Lever and Ashby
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
more likely a broken API than every job closing at once. Jobs that didn't change since the last
run aren't written again, which is most of them.

**Index.** Embeddings (768 dims) are made from the title, company, location, skills and 1,500
characters of the description, counted from where it starts talking about the job. More than half of
the postings open with a long company intro, so taking the first 1,500 characters often missed the
role. Each vector remembers which model and which text it was made from, so a daily refresh only
embeds jobs that changed, and switching the model re-embeds everything by itself.

**Retrieval.** Keyword search and vector search each return their top 50, and the two lists
are merged with reciprocal rank fusion (k = 60). RRF only looks at ranks, so there's no need
to make `ts_rank` and cosine distance comparable. Filters (remote, location, level) are
applied inside both queries; for the vector side, pgvector's iterative scan keeps the HNSW
search going when a filter removes most of the candidates.

For a resume, skills are pulled out with a dictionary (see [`skills.py`](jobradar/skills.py)) and
turned into an OR query for the keyword side. The whole resume is embedded for the vector side.

**Re-ranking.** The top 10 go to an LLM in batches of 5. The reply has to validate against a
pydantic schema (`job_id`, `same_field`, `score` 0-100, `matched_skills`, `missing_skills`, `reason`). If it
doesn't, the validation error is sent back once and the model gets a second try. After that:

- results for job ids that weren't in the batch are dropped (the model does invent them)
- a "matched" skill has to actually be in the resume, and a "missing" one can't be
- a job in another profession (`same_field: false`) can't score above 30. Before this, a recruiting job
  at an AI company could get 85 for a software student
- if a batch fails twice, or the LLM is down, those jobs keep their retrieval order instead of failing
  the request

The LLM and embedding clients use the OpenAI-compatible API, so the same code runs against a
local Ollama, Cloudflare Workers AI or another hosted provider by changing env vars.

**Privacy.** Resumes aren't stored. Emails, links and phone numbers are removed before the text goes to
a model. To count visitors, the page makes up a random id and keeps it in the browser; the
database only has that id, the day and how often it searched, matched or opened a job
([`usage.py`](jobradar/usage.py)). `jobradar.cli usage` prints it per day.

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

Tests: `uv run pytest`. No model needed. The tests that save jobs use the local database, in a schema of
their own, and are skipped when it isn't running.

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
- **Speed.** On the live site the jobs come in about a second and the AI scores after about 11. With
  `qwen3:8b` on an RTX 4060 laptop the scores take 40 s.

## Deploying

Runs on free plans: the page and API on [Vercel](https://vercel.com), Postgres on
[Neon](https://neon.com) and both models on [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/).

1. Neon: create a project (Postgres 17, region AWS US East 1, close to Vercel's default) and copy the
   connection string.
2. Cloudflare: copy the account id and create an API token with the Workers AI permission.
3. GitHub: add `DATABASE_URL`, `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` as repository secrets and run
   the [refresh](.github/workflows/refresh.yml) workflow once. It creates the tables, collects the jobs and
   embeds them, and then repeats every morning.
4. Vercel: import the repository and add the same three values as environment variables.

With the Cloudflare values set, AI scores are limited to 10 per visitor and 120 per day, because the
free plan has a daily quota. After that the jobs still come, without scores.

The [`Dockerfile`](Dockerfile) works for hosts that run containers. The embedding model has to be the same
for indexing and queries, and pgvector's HNSW index supports up to 2,000 dims.
