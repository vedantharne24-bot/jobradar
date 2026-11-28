"""Score each retrieval mode against the hand labels. Run: uv run python -m evals.run_eval"""

import argparse
import statistics
from datetime import datetime

from jobradar.config import get_settings
from jobradar.db import connect
from jobradar.embed import Embedder
from jobradar.metrics import judged_at_k, ndcg_at_k, precision_at_k
from jobradar.rerank import Reranker, order_by_rerank
from jobradar.search import fetch_jobs

from .common import HERE, MODES, job_keys, load_labels, load_profiles, retrieve


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rerank", action="store_true", help="also score hybrid + LLM re-ranking")
    args = parser.parse_args()

    labels = load_labels()
    if not labels:
        raise SystemExit("no labels yet - run: uv run python -m evals.label")
    profiles = load_profiles()
    settings = get_settings()
    embedder = Embedder(settings)
    reranker = Reranker(settings) if args.rerank else None

    modes = MODES + (["hybrid+rerank"] if args.rerank else [])
    scores = {m: {"p@5": [], "ndcg@10": [], "judged@10": []} for m in modes}

    with connect() as conn:
        for name, resume in profiles.items():
            grades_by_key = {(s, sid): g for (p, s, sid), g in labels.items() if p == name}
            if not grades_by_key:
                print(f"skipping {name}: no labels")
                continue
            for mode in modes:
                ids = retrieve(conn, embedder, resume, mode.split("+")[0], 20)
                if mode == "hybrid+rerank":
                    jobs = fetch_jobs(conn, ids)
                    top = jobs[: settings.rerank_top]
                    reasons = reranker.rerank(resume, top)
                    ids = [j["id"] for j in order_by_rerank(top, reasons) + jobs[len(top):]]
                keys = job_keys(conn, ids)
                ranked = [keys[i] for i in ids]
                scores[mode]["p@5"].append(precision_at_k(ranked, grades_by_key, 5))
                scores[mode]["ndcg@10"].append(ndcg_at_k(ranked, grades_by_key, 10))
                scores[mode]["judged@10"].append(judged_at_k(ranked, grades_by_key, 10))

    lines = [
        f"# Eval run {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"profiles: {len(profiles)}, labels: {len(labels)}, "
        f"embeddings: {settings.embed_model}, llm: {settings.llm_model}",
        "",
        "| mode | P@5 | nDCG@10 | judged@10 |",
        "|---|---|---|---|",
    ]
    for mode, s in scores.items():
        if s["p@5"]:
            lines.append(f"| {mode} | {statistics.mean(s['p@5']):.3f} | "
                         f"{statistics.mean(s['ndcg@10']):.3f} | "
                         f"{statistics.mean(s['judged@10']):.2f} |")
    report = "\n".join(lines) + "\n"
    print(report)
    out = HERE / "results" / f"{datetime.now():%Y%m%d-%H%M}.md"
    out.write_text(report, encoding="utf-8")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
