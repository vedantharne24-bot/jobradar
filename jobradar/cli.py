import argparse
import logging

from .config import get_settings
from .db import connect, init_db
from .ingest import ingest_all, load_boards


def cmd_init_db(args):
    init_db()
    print("schema ready")


def cmd_ingest(args):
    boards = load_boards(get_settings().boards_file)
    if args.source:
        boards = [b for b in boards if b[0] == args.source]
    if args.board:
        boards = [b for b in boards if b[1] == args.board]
    with connect() as conn:
        total = ingest_all(conn, boards)
    print(f"boards: {len(boards)}  {total}")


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

    p = sub.add_parser("ingest", help="pull jobs from the boards in boards.toml")
    p.add_argument("--source", choices=["greenhouse", "lever", "ashby"])
    p.add_argument("--board")
    p.set_defaults(func=cmd_ingest)

    sub.add_parser("stats").set_defaults(func=cmd_stats)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
