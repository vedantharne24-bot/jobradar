import math


def precision_at_k(ranked: list, grades: dict, k: int, threshold: int = 1) -> float:
    """Share of the top k with grade >= threshold. Unjudged results count as not relevant."""
    return sum(1 for doc in ranked[:k] if grades.get(doc, 0) >= threshold) / k


def _dcg(gains: list[int]) -> float:
    return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(ranked: list, grades: dict, k: int) -> float:
    ideal = _dcg(sorted(grades.values(), reverse=True)[:k])
    if ideal == 0:
        return 0.0
    return _dcg([grades.get(doc, 0) for doc in ranked[:k]]) / ideal


def judged_at_k(ranked: list, grades: dict, k: int) -> float:
    """How much of the top k has a label at all - low values mean the other numbers are shaky."""
    return sum(1 for doc in ranked[:k] if doc in grades) / k
