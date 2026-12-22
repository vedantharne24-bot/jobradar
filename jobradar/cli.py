import argparse
import logging
import time
from pathlib import Path

from . import usage
from .config import get_settings
from .db import connect, init_db
from .embed import Embedder, embed_pending
from .ingest import ingest_all, load_boards
from .llm import LLM
from .matching import match_resume, search
from .rerank import Reranker
from .search import Filters


def _filters(args) -> Filters:
    return Filters(remote=args.remote, location=args.location, level=args.level)


def _print_job(i, job, reason=None):
    where = job["location"] + (" (remote)" if job["remote"] else "")
    print(f"{i:>2}. {job['title']} - {job['company']} | {where} | {job['level']}")
    if reason:
        print(f"    score {reason.score}: {reason.reason}")
        if reason.missing_skills:
            print(f"    missing: {', '.join(reason.missing_skills)}")
    print(f"    {job['url']}")


def cmd_init_db(args):
    init_db()
    print("schema ready")


def cmd_check(args):
    """Can we reach the database and both models? Finds a wrong key before 10 minutes of downloading."""
    def database():
        with connect() as conn:
            return f"{conn.execute('select count(*) as n from jobs').fetchone()['n']} jobs"

    def embeddings():
        vectors = Embedder().embed_documents(["python developer"] * 32, tries=1)  # as many as in a real run
        return f"{len(vectors)} texts, {len(vectors[0])} numbers each"

    def ai_scores():
        return LLM().chat([{"role": "user", "content": 'Reply with this JSON: {"ok": true}'}])[:80]

    failed = 0
    for test in (database, embeddings, ai_scores):
        t = time.perf_counter()
        try:
            print(f"ok      {test.__name__}: {test()} ({time.perf_counter() - t:.1f}s)")
        except Exception as e:
            failed += 1
            print(f"FAILED  {test.__name__}: {type(e).__name__}: {e}")
    raise SystemExit(failed)


def cmd_ingest(args):
    boards = load_boards(get_settings().boards_file)
    if args.source:
        boards = [b for b in boards if b[0] == args.source]
    if args.board:
        boards = [b for b in boards if b[1] == args.board]
    with connect() as conn:
        total = ingest_all(conn, boards, rebuild=args.rebuild)
    print(f"boards: {len(boards)}  {total}")


def cmd_embed(args):
    t = time.perf_counter()
    with connect() as conn:
        n = embed_pending(conn, Embedder(), batch_size=args.batch, limit=args.limit)
    print(f"embedded {n} jobs in {time.perf_counter() - t:.1f}s")


def cmd_usage(args):
    with connect() as conn:
        rows, total = usage.per_day(conn, args.days), usage.people(conn)
    print(f"{'day':<12}{'people':>7}" + "".join(f"{k:>8}" for k in usage.KINDS))
    for r in rows:
        print(f"{r['day']!s:<12}{r['people']:>7}" + "".join(f"{r[k]:>8}" for k in usage.KINDS))
    print(f"different people since the start: {total}")


def cmd_refresh(args):
    """what the daily cron runs"""
    with connect() as conn:
        total = ingest_all(conn, load_boards(get_settings().boards_file))
        print(total)
        print("embedded", embed_pending(conn, Embedder()))


def cmd_search(args):
    with connect() as conn:
        jobs = search(conn, Embedder(), args.query, _filters(args), mode=args.mode,
                      limit=args.limit)
    for i, job in enumerate(jobs, 1):
        _print_job(i, job)


def cmd_match(args):
    resume = Path(args.resume).read_text(encoding="utf-8")
    settings = get_settings()
    reranker = None if args.no_rerank else Reranker(settings)
    t = time.perf_counter()
    with connect() as conn:
        result = match_resume(conn, Embedder(), resume, _filters(args), mode=args.mode,
                              limit=args.limit, reranker=reranker,
                              rerank_top=settings.rerank_top)
    print(f"resume skills: {', '.join(result.resume_skills)}")
    print(f"({time.perf_counter() - t:.1f}s)\n")
    for i, job in enumerate(result.jobs, 1):
        _print_job(i, job, result.reasons.get(job["id"]))


def cmd_stats(args):
    with connect() as conn:
        row = conn.execute(
            """select count(*) filter (where closed_at is null) as open,
                      count(*) filter (where closed_at is not null) as closed,
                      count(*) filter (where closed_at is null and embedding is not null)
                          as embedded,
                      count(distinct company) as companies
               from jobs"""
        ).fetchone()
        print(row)
        for r in conn.execute(
            """select level, count(*) from jobs where closed_at is null
               group by level order by count(*) desc"""
        ):
            print(f"  {r['level']:<12} {r['count']}")


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="jobradar")
    sub = parser.add_subparsers(required=True)

    sub.add_parser("init-db").set_defaults(func=cmd_init_db)
    sub.add_parser("check", help="test the database and both models").set_defaults(func=cmd_check)

    p = sub.add_parser("ingest", help="pull jobs from the boards in boards.toml")
    p.add_argument("--source", choices=["greenhouse", "lever", "ashby"])
    p.add_argument("--board")
    p.add_argument("--rebuild", action="store_true",
                   help="also rewrite unchanged jobs, after changing skills.py or the level rules")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("embed", help="embed new or changed jobs")
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--limit", type=int)
    p.set_defaults(func=cmd_embed)

    sub.add_parser("refresh", help="ingest + embed").set_defaults(func=cmd_refresh)

    def add_filters(p):
        p.add_argument("--mode", choices=["hybrid", "keyword", "vector"], default="hybrid")
        p.add_argument("--remote", action="store_true")
        p.add_argument("--location")
        p.add_argument("--level", choices=["intern", "entry", "senior", "unspecified"])
        p.add_argument("--limit", type=int, default=10)

    p = sub.add_parser("search")
    p.add_argument("query")
    add_filters(p)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("match", help="match a resume (.txt) against open jobs")
    p.add_argument("resume")
    p.add_argument("--no-rerank", action="store_true")
    add_filters(p)
    p.set_defaults(func=cmd_match)

    sub.add_parser("stats").set_defaults(func=cmd_stats)

    p = sub.add_parser("usage", help="how many people used the site, per day")
    p.add_argument("--days", type=int, default=30)
    p.set_defaults(func=cmd_usage)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
