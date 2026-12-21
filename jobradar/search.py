from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import psycopg

RRF_K = 60
CANDIDATES = 50  # how many results each retriever contributes before fusion

# Companies write the same place in different ways: "Bengaluru", "Bangalore, Karnataka", "Pune".
# Two out of three jobs in India don't mention the country at all.
BENGALURU = "bengaluru|bangalore"
GURUGRAM = "gurugram|gurgaon"
INDIA = (f"india|{BENGALURU}|{GURUGRAM}|mumbai|pune|hyderabad|chennai|delhi|noida|kolkata|ahmedabad|jaipur"
         "|kochi|chandigarh|coimbatore|indore|karnataka|maharashtra|telangana|tamil nadu|haryana"
         "|uttar pradesh|gujarat|rajasthan|kerala|west bengal|madhya pradesh|andhra pradesh")
PLACES = {"india": INDIA, "bengaluru": BENGALURU, "bangalore": BENGALURU,
          "gurugram": GURUGRAM, "gurgaon": GURUGRAM}


@dataclass
class Filters:
    remote: bool = False
    location: str | None = None
    level: str | None = None
    company: str | None = None
    max_age_days: int | None = None


def _location(text: str) -> tuple[str, str]:
    """SQL condition and its parameter for what someone typed in the location box."""
    text = text.strip()
    if names := PLACES.get(text.lower()):
        return "location ~* %s", rf"\m({names})\M"  # whole words, or "india" would also find Indianapolis
    return "location ilike %s", f"%{text}%"


def _where(f: Filters) -> tuple[str, list]:
    clauses, params = ["closed_at is null"], []
    if f.remote:
        clauses.append("remote")
    if f.location:
        clause, param = _location(f.location)
        clauses.append(clause)
        params.append(param)
    if f.level:
        clauses.append("level = %s")
        params.append(f.level)
    if f.company:
        clauses.append("company ilike %s")
        params.append(f"%{f.company}%")
    if f.max_age_days:
        clauses.append("coalesce(posted_at, first_seen_at) > now() - make_interval(days => %s)")
        params.append(f.max_age_days)
    return " and ".join(clauses), params


def keyword_search(conn: psycopg.Connection, query: str, filters: Filters,
                   limit: int = CANDIDATES) -> list[int]:
    where, params = _where(filters)
    rows = conn.execute(
        f"""select id from jobs, websearch_to_tsquery('english', %s) q
            where tsv @@ q and {where}
            order by ts_rank_cd(tsv, q) desc, id
            limit %s""",
        [query, *params, limit],
    ).fetchall()
    return [r["id"] for r in rows]


def vector_search(conn: psycopg.Connection, qvec: np.ndarray, filters: Filters,
                  limit: int = CANDIDATES) -> list[int]:
    where, params = _where(filters)
    with conn.transaction():
        # with a filter, hnsw can run out of candidates before it finds `limit` matches.
        # iterative scan (pgvector 0.8+) keeps searching the graph until it has enough.
        conn.execute("set local hnsw.ef_search = 100")
        conn.execute("set local hnsw.iterative_scan = relaxed_order")
        rows = conn.execute(
            f"""select id from jobs
                where embedding is not null and {where}
                order by embedding <=> %s
                limit %s""",
            [*params, qvec, limit],
        ).fetchall()
    return [r["id"] for r in rows]


def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """Reciprocal rank fusion: each list adds 1/(k + rank) for every id in it.

    Only ranks are used, so it doesn't matter that ts_rank and cosine distance are on
    completely different scales.
    """
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] += 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))


def search_ids(conn: psycopg.Connection, *, mode: str, filters: Filters,
               keyword_query: str | None, qvec: np.ndarray | None,
               limit: int = 20) -> list[int]:
    keyword = keyword_search(conn, keyword_query, filters) if keyword_query else []
    vector = vector_search(conn, qvec, filters) if qvec is not None else []
    if mode == "keyword":
        return keyword[:limit]
    if mode == "vector":
        return vector[:limit]
    return [doc_id for doc_id, _ in rrf([keyword, vector])[:limit]]


JOB_COLUMNS = """id, source, source_id, company, title, location, remote, level, url, skills, posted_at,
                 left(description, 4000) as description"""


def fetch_jobs(conn: psycopg.Connection, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    rows = conn.execute(
        f"select {JOB_COLUMNS} from jobs where id = any(%s)", (ids,)
    ).fetchall()
    by_id = {r["id"]: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def resume_keyword_query(skills: list[str]) -> str | None:
    """Turn extracted skills into an OR query, e.g. '"Python" or "FastAPI"'.

    ts_rank_cd then favours jobs that mention more of them.
    """
    if not skills:
        return None
    return " or ".join(f'"{s}"' for s in skills)
