"""The two things the app does: search with a typed query, and match a pasted resume."""

from dataclasses import dataclass, field

import psycopg

from .embed import Embedder
from .models import MatchReason
from .rerank import Reranker, order_by_rerank
from .search import Filters, fetch_jobs, resume_keyword_query, search_ids
from .skills import extract_skills

RESUME_EMBED_CHARS = 4000


@dataclass
class MatchResult:
    jobs: list[dict]
    resume_skills: list[str]
    reasons: dict[int, MatchReason] = field(default_factory=dict)


def search(conn: psycopg.Connection, embedder: Embedder, query: str, filters: Filters,
           mode: str = "hybrid", limit: int = 20) -> list[dict]:
    qvec = embedder.embed_query(query) if mode != "keyword" else None
    ids = search_ids(conn, mode=mode, filters=filters,
                     keyword_query=query if mode != "vector" else None, qvec=qvec, limit=limit)
    return fetch_jobs(conn, ids)


def match_resume(conn: psycopg.Connection, embedder: Embedder, resume: str, filters: Filters,
                 *, mode: str = "hybrid", limit: int = 20,
                 reranker: Reranker | None = None, rerank_top: int = 10) -> MatchResult:
    skills = extract_skills(resume)
    qvec = embedder.embed_query(resume[:RESUME_EMBED_CHARS]) if mode != "keyword" else None
    keyword_query = resume_keyword_query(skills) if mode != "vector" else None
    ids = search_ids(conn, mode=mode, filters=filters, keyword_query=keyword_query,
                     qvec=qvec, limit=limit)
    jobs = fetch_jobs(conn, ids)

    result = MatchResult(jobs=jobs, resume_skills=skills)
    if reranker and jobs:
        top = jobs[:rerank_top]
        result.reasons = reranker.rerank(resume, top)
        result.jobs = order_by_rerank(top, result.reasons) + jobs[rerank_top:]
    return result
