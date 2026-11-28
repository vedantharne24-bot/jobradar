import json

import pytest

from jobradar.rerank import Reranker, order_by_rerank, parse_response

RESUME = "Student. Projects in Python and FastAPI, used PostgreSQL. Some React."


def reply(results):
    return json.dumps({"results": results})


def test_parse_strips_think_block_and_code_fence():
    text = "<think>hmm</think>```json\n" + reply(
        [{"job_id": 1, "score": 80, "matched_skills": ["Python"], "missing_skills": [],
          "reason": "good"}]
    ) + "\n```"
    [r] = parse_response(text, {1}, RESUME)
    assert r.score == 80


def test_parse_drops_unknown_and_duplicate_ids():
    text = reply([
        {"job_id": 1, "score": 70, "reason": "a"},
        {"job_id": 1, "score": 10, "reason": "dup"},
        {"job_id": 99, "score": 90, "reason": "made up id"},
    ])
    results = parse_response(text, {1, 2}, RESUME)
    assert [(r.job_id, r.score) for r in results] == [(1, 70)]


def test_parse_removes_skills_not_in_resume():
    text = reply([{"job_id": 1, "score": 60, "reason": "x",
                   "matched_skills": ["Python", "Kubernetes", "postgres", "teamwork"]}])
    [r] = parse_response(text, {1}, RESUME)
    assert r.matched_skills == ["Python", "postgres"]


def test_parse_removes_missing_skills_the_resume_has():
    text = reply([{"job_id": 1, "score": 60, "reason": "x",
                   "missing_skills": ["FastAPI", "Kubernetes"]}])
    [r] = parse_response(text, {1}, RESUME)
    assert r.missing_skills == ["Kubernetes"]


def test_parse_rejects_bad_score():
    with pytest.raises(ValueError):
        parse_response(reply([{"job_id": 1, "score": 150, "reason": "x"}]), {1}, RESUME)


def test_parse_rejects_non_json():
    with pytest.raises(ValueError):
        parse_response("sorry, I can't", {1}, RESUME)


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages, **kw):
        self.calls.append(messages)
        return self.replies.pop(0)


def job(i):
    return {"id": i, "title": f"Job {i}", "level": "intern", "company": "Acme", "location": "",
            "remote": True, "skills": ["Python"], "description": "desc"}


def test_reranker_retries_once_after_bad_reply():
    llm = FakeLLM(["not json", reply([{"job_id": 1, "score": 55, "reason": "ok"}])])
    reasons = Reranker(llm=llm).rerank(RESUME, [job(1)])
    assert reasons[1].score == 55
    assert len(llm.calls) == 2
    assert "not valid" in llm.calls[1][-1]["content"]


def test_reranker_gives_up_after_two_bad_replies():
    llm = FakeLLM(["nope", "still nope"])
    assert Reranker(llm=llm).rerank(RESUME, [job(1)]) == {}


def test_order_by_rerank_puts_unscored_last():
    jobs = [job(1), job(2), job(3)]
    llm = FakeLLM([reply([{"job_id": 2, "score": 90, "reason": "a"},
                          {"job_id": 1, "score": 40, "reason": "b"}])])
    reasons = Reranker(llm=llm).rerank(RESUME, jobs)
    assert [j["id"] for j in order_by_rerank(jobs, reasons)] == [2, 1, 3]
