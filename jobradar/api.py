from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import get_settings
from .db import make_pool
from .embed import Embedder
from .matching import match_resume, search
from .rerank import Reranker
from .resume import MAX_BYTES, ResumeError, resume_text
from .search import Filters, fetch_jobs
from .skills import extract_skills

STATIC = Path(__file__).with_name("static")
Mode = Literal["hybrid", "keyword", "vector"]
Level = Literal["intern", "entry", "senior", "unspecified"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.pool = make_pool()
    app.state.embedder = Embedder(settings)
    app.state.reranker = Reranker(settings)
    yield
    app.state.pool.close()


app = FastAPI(title="jobradar", lifespan=lifespan)


def job_out(job: dict, reason=None) -> dict:
    out = {k: v for k, v in job.items() if k != "description"}
    out["snippet"] = " ".join(job["description"][:300].split())
    if reason:
        out["match"] = reason.model_dump(exclude={"job_id"})
    return out


@app.get("/api/search")
def api_search(
    request: Request,
    q: str = Query(min_length=2, max_length=300),
    mode: Mode = "hybrid",
    remote: bool = False,
    location: str | None = None,
    level: Level | None = None,
    limit: int = Query(20, ge=1, le=50),
):
    filters = Filters(remote=remote, location=location, level=level)
    with request.app.state.pool.connection() as conn:
        jobs = search(conn, request.app.state.embedder, q, filters, mode=mode, limit=limit)
    return {"results": [job_out(j) for j in jobs]}


class MatchRequest(BaseModel):
    resume: str = Field(min_length=50, max_length=20000)
    remote: bool = False
    location: str | None = None
    level: Level | None = None
    mode: Mode = "hybrid"
    rerank: bool = True
    limit: int = Field(20, ge=1, le=50)


@app.post("/api/match")
def api_match(request: Request, body: MatchRequest):
    settings = get_settings()
    filters = Filters(remote=body.remote, location=body.location, level=body.level)
    reranker = request.app.state.reranker if body.rerank else None
    with request.app.state.pool.connection() as conn:
        result = match_resume(conn, request.app.state.embedder, body.resume, filters,
                              mode=body.mode, limit=body.limit, reranker=reranker,
                              rerank_top=settings.rerank_top)
    return {
        "resume_skills": result.resume_skills,
        "reranked": bool(result.reasons),
        "results": [job_out(j, result.reasons.get(j["id"])) for j in result.jobs],
    }


@app.post("/api/resume")
def api_resume(file: UploadFile):
    """Text of an uploaded resume. Nothing is saved: the page puts the text in the box for checking."""
    data = file.file.read(MAX_BYTES + 1)  # one byte over is enough to know it's too big
    try:
        return {"text": resume_text(data, file.filename or "")}
    except ResumeError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/jobs/{job_id}")
def api_job(request: Request, job_id: int):
    with request.app.state.pool.connection() as conn:
        jobs = fetch_jobs(conn, [job_id])
    if not jobs:
        raise HTTPException(404, "job not found")
    return jobs[0]


class TextIn(BaseModel):
    text: str = Field(max_length=20000)


@app.post("/api/skills")
def api_skills(body: TextIn):
    """Same skill dictionary the index uses - lets other services check skill claims."""
    return {"skills": extract_skills(body.text)}


@app.get("/api/stats")
def api_stats(request: Request):
    with request.app.state.pool.connection() as conn:
        counts = conn.execute(
            """select count(*) filter (where closed_at is null) as open_jobs,
                      count(distinct company) filter (where closed_at is null) as companies,
                      count(*) filter (where closed_at is null and level = 'intern') as internships
               from jobs"""
        ).fetchone()
        last = conn.execute(
            "select max(finished_at) as last_refresh from ingest_runs where error is null"
        ).fetchone()
    return {**counts, **last}


class Page(StaticFiles):
    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        # no-cache = ask the server every time, so a new version of the page shows up straight away
        resp.headers["Cache-Control"] = "no-cache"
        return resp


# last, because it matches every path the routes above don't
app.mount("/", Page(directory=STATIC, html=True))
