from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from jobradar import api, usage
from jobradar.ingest import upsert_postings
from jobradar.models import MatchReason

from .test_ingest import job

ANN, BOB = "a" * 36, "b" * 36
RESUME = "Student in Pune. Python, Docker. ann@mail.test +91 98765 43210. " + "Built things. " * 5


@pytest.fixture
def client(conn, monkeypatch):
    @contextmanager
    def connection():
        yield conn

    class Embedder:
        def embed_query(self, text):
            raise httpx.ConnectError("no embedding service")  # keyword search still has to work

    class Reranker:
        seen = []

        def rerank(self, resume, jobs):
            self.seen.append(resume)
            return {j["id"]: MatchReason(job_id=j["id"], score=80, reason="fits") for j in jobs}

    state = api.app.state
    monkeypatch.setattr(state, "pool", SimpleNamespace(connection=connection), raising=False)
    monkeypatch.setattr(state, "embedder", Embedder(), raising=False)
    monkeypatch.setattr(state, "reranker", Reranker(), raising=False)
    monkeypatch.setattr(api, "get_settings", lambda: SimpleNamespace(
        rerank_top=10, scores_per_visitor=1, scores_per_day=2, ai_name="TestAI"))
    upsert_postings(conn, [job("1")])
    return TestClient(api.app)


def match(client, visitor, rerank=True):
    body = {"resume": RESUME, "rerank": rerank}
    resp = client.post("/api/match", json=body, headers={"X-Visitor": visitor})
    assert resp.status_code == 200 and len(resp.json()["results"]) == 1
    return resp.json()


def test_scores_stop_at_the_limit_but_jobs_still_come(client, conn):
    assert match(client, ANN)["reranked"]
    second = match(client, ANN)
    assert second["limit_reached"] and not second["reranked"]
    assert match(client, BOB)["reranked"]
    assert match(client, "c" * 36)["limit_reached"]  # two a day for everyone together
    assert not match(client, ANN, rerank=False)["limit_reached"]
    [today] = usage.per_day(conn)
    assert (today["score"], today["match"]) == (2, 1)  # the two that were over the limit don't count


def test_the_llm_never_sees_contact_details(client):
    match(client, ANN)
    [seen] = api.app.state.reranker.seen[-1:]
    assert "Docker" in seen and "ann@" not in seen and "98765" not in seen


def test_counts_people_without_storing_anything_else(client, conn):
    for who in (ANN, ANN, BOB, "<script>"):
        assert client.post("/api/usage", json={"kind": "open"}, headers={"X-Visitor": who}).status_code == 204
    client.post("/api/usage", json={"kind": "click"}, headers={"X-Visitor": ANN})
    client.get("/api/search", params={"q": "backend"}, headers={"X-Visitor": BOB})
    [today] = usage.per_day(conn)
    assert (today["people"], today["open"], today["click"], today["search"]) == (2, 4, 1, 1)
    assert usage.people(conn) == 2
    assert client.post("/api/usage", json={"kind": "score"}).status_code == 422
    stored = {r["visitor"] for r in conn.execute("select visitor from usage")}
    assert stored == {ANN, BOB, "unknown"}
