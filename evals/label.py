"""Grade pooled search results by hand. Run: uv run python -m evals.label"""

import argparse
import json
import textwrap

from jobradar.db import connect
from jobradar.embed import Embedder
from jobradar.search import fetch_jobs

from .common import LABELS, MODES, load_labels, load_profiles, retrieve


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", help="only this profile (file name without .txt)")
    parser.add_argument("--k", type=int, default=10, help="top k from each mode go in the pool")
    args = parser.parse_args()

    profiles = load_profiles()
    if args.profile:
        profiles = {args.profile: profiles[args.profile]}
    labels = load_labels()
    embedder = Embedder()

    with connect() as conn, LABELS.open("a", encoding="utf-8") as out:
        for name, resume in profiles.items():
            pool: list[int] = []
            for mode in MODES:
                for job_id in retrieve(conn, embedder, resume, mode, args.k):
                    if job_id not in pool:
                        pool.append(job_id)
            todo = [j for j in fetch_jobs(conn, pool)
                    if (name, j["source"], j["source_id"]) not in labels]
            if not todo:
                print(f"{name}: all {len(pool)} pooled jobs already labeled")
                continue

            print("\n" + "=" * 80)
            print(f"PROFILE {name}\n")
            print(textwrap.indent(resume.strip(), "  "))
            for n, job in enumerate(todo, 1):
                print("\n" + "-" * 80)
                print(f"[{n}/{len(todo)}] {job['title']}  -  {job['company']}")
                print(f"{job['location']}{' (remote)' if job['remote'] else ''} | level: {job['level']}")
                print(f"skills: {', '.join(job['skills'])}")
                print(textwrap.fill(" ".join(job["description"][:700].split()), 100))
                grade = _ask()
                if grade == "q":
                    return
                if grade == "s":
                    continue
                out.write(json.dumps({
                    "profile": name, "source": job["source"],
                    "source_id": job["source_id"], "title": job["title"],
                    "company": job["company"], "grade": grade,
                }) + "\n")
                out.flush()


def _ask():
    while True:
        answer = input("grade [2 apply / 1 maybe / 0 no / s skip / q quit]: ").strip().lower()
        if answer in {"0", "1", "2"}:
            return int(answer)
        if answer in {"s", "q"}:
            return answer


if __name__ == "__main__":
    main()
