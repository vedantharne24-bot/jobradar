"""Counts how the site is used: how many people open it, match a resume, open a job.

`visitor` is a random id that the page makes up and keeps in the browser. Nothing else is stored:
no names, no IP addresses, no resumes, no search text.
"""

import re

import psycopg

KINDS = ["open", "search", "match", "score", "click"]
_VISITOR = re.compile(r"[0-9a-f-]{36}")


def visitor_id(header: str | None) -> str:
    """The id from the X-Visitor header. Everyone without a proper one counts as one visitor."""
    return header if header and _VISITOR.fullmatch(header) else "unknown"


def count(conn: psycopg.Connection, visitor: str, kind: str) -> None:
    conn.execute(
        """insert into usage (visitor, kind) values (%s, %s)
           on conflict (day, visitor, kind) do update set n = usage.n + 1""",
        (visitor, kind),
    )


def may_score(conn: psycopg.Connection, visitor: str, max_mine: int, max_everyone: int) -> bool:
    """False once this visitor, or everyone together, used today's AI scores. 0 means no limit."""
    used = conn.execute(
        """select coalesce(sum(n), 0) as everyone,
                  coalesce(sum(n) filter (where visitor = %s), 0) as mine
           from usage where day = current_date and kind = 'score'""",
        (visitor,),
    ).fetchone()
    return not (max_mine and used["mine"] >= max_mine
                or max_everyone and used["everyone"] >= max_everyone)


def per_day(conn: psycopg.Connection, days: int = 30) -> list[dict]:
    columns = ", ".join(f"coalesce(sum(n) filter (where kind = '{k}'), 0) as {k}" for k in KINDS)
    return conn.execute(
        f"""select day, count(distinct visitor) filter (where visitor <> 'unknown') as people, {columns}
            from usage where day > current_date - %s::int group by day order by day""",
        (days,),
    ).fetchall()


def people(conn: psycopg.Connection) -> int:
    row = conn.execute("select count(distinct visitor) as n from usage where visitor <> 'unknown'")
    return row.fetchone()["n"]
