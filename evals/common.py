import json
from pathlib import Path

import psycopg

from jobradar.embed import Embedder
from jobradar.search import Filters, resume_keyword_query, search_ids
from jobradar.skills import extract_skills

HERE = Path(__file__).parent
PROFILES = HERE / "profiles"
LABELS = HERE / "labels.jsonl"
MODES = ["keyword", "vector", "hybrid"]


def load_profiles() -> dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(PROFILES.glob("*.txt"))}


def load_labels() -> dict[tuple[str, str, str], int]:
    """(profile, source, source_id) -> grade. Later lines win, so re-labeling works."""
    labels = {}
    if LABELS.exists():
        for line in LABELS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                labels[(row["profile"], row["source"], row["source_id"])] = row["grade"]
    return labels


def retrieve(conn: psycopg.Connection, embedder: Embedder, resume: str, mode: str,
             limit: int) -> list[int]:
    qvec = embedder.embed_query(resume[:4000]) if mode != "keyword" else None
    kq = resume_keyword_query(extract_skills(resume)) if mode != "vector" else None
    return search_ids(conn, mode=mode, filters=Filters(), keyword_query=kq, qvec=qvec,
                      limit=limit)


def job_keys(conn: psycopg.Connection, ids: list[int]) -> dict[int, tuple[str, str]]:
    rows = conn.execute(
        "select id, source, source_id from jobs where id = any(%s)", (ids,)
    ).fetchall()
    return {r["id"]: (r["source"], r["source_id"]) for r in rows}
