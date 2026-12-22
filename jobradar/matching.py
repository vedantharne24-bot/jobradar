"""The two things the app does: search with a typed query, and match a pasted resume."""

import logging
from dataclasses import dataclass, field

import httpx
import numpy as np
import psycopg

from .embed import Embedder
from .models import MatchReason
from .rerank import Reranker, order_by_rerank
from .search import Filters, fetch_jobs, resume_keyword_query, search_ids
from .skills import extract_skills

log = logging.getLogger(__name__)

RESUME_EMBED_CHARS = 4000


@dataclass
class MatchResult:
    jobs: list[dict]
    resume_skills: list[str]
    reasons: dict[int, MatchReason] = field(default_factory=dict)


def _query_vector(embedder: Embedder, text: str, mode: str) -> np.ndarray | None:
    if mode == "keyword":
        return None
    try:
        return embedder.embed_query(text)
    except httpx.HTTPError as e:
        if mode == "vector":
            raise
        log.warning("no query vector, using keyword search only: %s", str(e)[:200])
        return None


def search(conn: psycopg.Connection, embedder: Embedder, query: str, filters: Filters,
           mode: str = "hybrid", limit: int = 20) -> list[dict]:
    qvec = _query_vector(embedder, query, mode)
    ids = search_ids(conn, mode=mode, filters=filters,
                     keyword_query=query if mode != "vector" else None, qvec=qvec, limit=limit)
    return fetch_jobs(conn, ids)


def match_resume(conn: psycopg.Connection, embedder: Embedder, resume: str, filters: Filters,
                 *, mode: str = "hybrid", limit: int = 20,
                 reranker: Reranker | None = None, rerank_top: int = 10) -> MatchResult:
    skills = extract_skills(resume)
    qvec = _query_vector(embedder, resume[:RESUME_EMBED_CHARS], mode)
    keyword_query = resume_keyword_query(skills) if mode != "vector" else None
    ids = search_ids(conn, mode=mode, filters=filters, keyword_query=keyword_query,
                     qvec=qvec, limit=limit)
    jobs = fetch_jobs(conn, ids)

    result = MatchResult(jobs=jobs, resume_skills=skills)
    if reranker:
        add_scores(result, resume, reranker, rerank_top)
    return result


def add_scores(result: MatchResult, resume: str, reranker: Reranker, rerank_top: int) -> None:
    """Let the LLM score and re-order the first jobs. Needs no database, and takes the longest."""
    top, rest = result.jobs[:rerank_top], result.jobs[rerank_top:]
    if top:
        result.reasons = reranker.rerank(resume, top)
        result.jobs = order_by_rerank(top, result.reasons) + rest
