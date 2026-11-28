# Evaluation

How good is the ranking? This folder answers that with hand labels.

- `profiles/` - five made-up student profiles (backend, ML/LLM, frontend, data analyst, devops).
- `label.py` - pools the top results from keyword, vector and hybrid search for each profile and asks
  you to grade each job: **2** = would apply, **1** = maybe / partly fits, **0** = not a fit
  (wrong field, or too senior for a student).
- `labels.jsonl` - the grades. Stored by `source` + `source_id` so they survive a database rebuild.
- `run_eval.py` - computes P@5 (grade >= 1 counts as relevant) and nDCG@10 for each retrieval
  mode, optionally with LLM re-ranking, and writes a table to `results/`.

```bash
uv run python -m evals.label           # grade jobs (q to stop, it resumes where you left off)
uv run python -m evals.run_eval         # keyword / vector / hybrid
uv run python -m evals.run_eval --rerank  # + LLM re-ranking (slow on a laptop GPU)
```

Caveats worth knowing before reading the numbers:

- Only pooled results get labels, so an unlabeled job counts as not relevant. `judged@10` in the
  table shows how much of the top 10 was actually labeled.
- Jobs close every day, so labels slowly go stale. Re-run `label.py` to fill the gaps.
- One person labeled everything, so the grades reflect one person's judgement.
