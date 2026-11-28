import pytest

from jobradar.metrics import judged_at_k, ndcg_at_k, precision_at_k


def test_precision():
    grades = {"a": 2, "b": 0, "c": 1}
    assert precision_at_k(["a", "b", "c", "d"], grades, 4) == 0.5
    assert precision_at_k(["a", "b", "c", "d"], grades, 4, threshold=2) == 0.25


def test_ndcg_perfect_and_reversed():
    grades = {"a": 2, "b": 1, "c": 0}
    assert ndcg_at_k(["a", "b", "c"], grades, 3) == pytest.approx(1.0)
    assert ndcg_at_k(["c", "b", "a"], grades, 3) < 0.7


def test_ndcg_no_relevant_docs():
    assert ndcg_at_k(["a"], {"a": 0}, 5) == 0.0


def test_judged():
    assert judged_at_k(["a", "x", "y", "b"], {"a": 1, "b": 0}, 4) == 0.5
