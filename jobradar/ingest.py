import logging
import tomllib
from dataclasses import asdict, dataclass

import httpx
import psycopg

from .models import JobPosting
from .skills import extract_skills
from .sources import FETCHERS
from .text import content_hash, detect_level, fingerprint

log = logging.getLogger(__name__)


@dataclass
class BoardStats:
    fetched: int = 0
    inserted: int = 0
    updated: int = 0
    closed: int = 0
    duplicates: int = 0


def load_boards(path: str) -> list[tuple[str, str, str]]:
    with open(path, "rb") as f:
        data = tomllib.load(f)
    return [
        (source, slug, name)
        for source, boards in data.items()
        for slug, name in boards.items()
    ]


def _row(p: JobPosting, chash: str) -> dict:
    skills = extract_skills(f"{p.title}\n{p.description}")
    return {
        **p.model_dump(),
        "skills": skills,
        "skills_text": " ".join(skills),
        "level": detect_level(p.title),
        "fingerprint": fingerprint(p.company, p.title, p.location),
        "content_hash": chash,
    }


def upsert_postings(conn: psycopg.Connection, postings: list[JobPosting],
                    rebuild: bool = False) -> BoardStats:
    """Save one board's postings. Jobs that are the same as last time are not written again.

    `rebuild` writes all of them, for when the skill list or the level rules changed.
    """
    stats = BoardStats(fetched=len(postings))
    if not postings:
        return stats
    source, board = postings[0].source, postings[0].board
    saved = {
        r["source_id"]: r
        for r in conn.execute(
            """select source_id, content_hash, url, remote, closed_at from jobs
               where source = %s and source_id = any(%s)""",
            (source, [p.source_id for p in postings]),
        )
    }

    new, changed = {}, {}  # by source_id, because a board can list the same job twice
    for p in postings:
        chash = content_hash(p.title, p.company, p.location, p.description)
        old = saved.get(p.source_id)
        if old is None:
            new[p.source_id] = _row(p, chash)
            continue
        same = (old["content_hash"], old["url"], old["remote"], old["closed_at"]) == (
            chash, p.url, p.remote, None)
        if rebuild or not same:
            changed[p.source_id] = _row(p, chash)
            stats.updated += old["content_hash"] != chash

    # the same role is sometimes listed on more than one board - keep the first one we saw
    taken = {
        r["fingerprint"]
        for r in conn.execute(
            """select fingerprint from jobs where fingerprint = any(%s) and closed_at is null
               and not (source = %s and board = %s)""",
            ([row["fingerprint"] for row in new.values()], source, board),
        )
    }
    insert = [row for row in new.values() if row["fingerprint"] not in taken]
    stats.inserted, stats.duplicates = len(insert), len(new) - len(insert)

    # executemany sends the rows in batches, one round trip per row is slow on a remote database
    with conn.cursor() as cur:
        cur.executemany(
            """update jobs set company = %(company)s, title = %(title)s,
                   location = %(location)s, remote = %(remote)s, level = %(level)s,
                   url = %(url)s, description = %(description)s, skills = %(skills)s,
                   skills_text = %(skills_text)s, fingerprint = %(fingerprint)s,
                   content_hash = %(content_hash)s, posted_at = %(posted_at)s,
                   updated_at = now(), closed_at = null
               where source = %(source)s and source_id = %(source_id)s""",
            list(changed.values()),
        )
        cur.executemany(
            """insert into jobs (source, board, source_id, company, title, location, remote,
                   level, url, description, skills, skills_text, fingerprint, content_hash,
                   posted_at)
               values (%(source)s, %(board)s, %(source_id)s, %(company)s, %(title)s,
                   %(location)s, %(remote)s, %(level)s, %(url)s, %(description)s, %(skills)s,
                   %(skills_text)s, %(fingerprint)s, %(content_hash)s, %(posted_at)s)""",
            insert,
        )
    return stats


def close_missing(conn: psycopg.Connection, source: str, board: str, seen_ids: set[str]) -> int:
    """Jobs that disappeared from a board since the last run are treated as closed."""
    if not seen_ids:
        # an empty response is more likely a broken board than every job closing at once
        log.warning("%s/%s returned no jobs, not closing anything", source, board)
        return 0
    cur = conn.execute(
        """update jobs set closed_at = now()
           where source = %s and board = %s and closed_at is null
             and not (source_id = any(%s))""",
        (source, board, list(seen_ids)),
    )
    return cur.rowcount


def ingest_board(
    conn: psycopg.Connection, client: httpx.Client, source: str, board: str, name: str,
    rebuild: bool = False,
) -> BoardStats | None:
    run_id = conn.execute(
        "insert into ingest_runs (source, board) values (%s, %s) returning id", (source, board)
    ).fetchone()["id"]
    conn.commit()

    try:
        postings = FETCHERS[source](client, board, name)
    except (httpx.HTTPError, KeyError, ValueError) as e:
        # a failed fetch must not close the board's jobs, so stop here
        conn.execute(
            "update ingest_runs set finished_at = now(), error = %s where id = %s",
            (f"{type(e).__name__}: {e}"[:500], run_id),
        )
        conn.commit()
        log.warning("%s/%s failed: %s", source, board, e)
        return None

    stats = upsert_postings(conn, postings, rebuild)
    stats.closed = close_missing(conn, source, board, {p.source_id for p in postings})
    conn.execute(
        """update ingest_runs set finished_at = now(), fetched = %(fetched)s,
               inserted = %(inserted)s, updated = %(updated)s, closed = %(closed)s,
               duplicates = %(duplicates)s
           where id = %(id)s""",
        {**asdict(stats), "id": run_id},
    )
    conn.commit()
    return stats


def ingest_all(conn: psycopg.Connection, boards: list[tuple[str, str, str]],
               rebuild: bool = False) -> BoardStats:
    total = BoardStats()
    headers = {"User-Agent": "jobradar (student project)"}
    with httpx.Client(timeout=60, headers=headers, follow_redirects=True) as client:
        for source, board, name in boards:
            stats = ingest_board(conn, client, source, board, name, rebuild)
            if stats is None:
                continue
            log.info("%s/%s: %s", source, board, stats)
            for field in asdict(total):
                setattr(total, field, getattr(total, field) + getattr(stats, field))
    return total
