import httpx

from jobradar import ingest
from jobradar.ingest import close_missing, ingest_board, upsert_postings
from jobradar.models import JobPosting


def job(source_id="1", title="Backend Intern", board="acme", source="lever", **kw):
    fields = {"company": "Acme", "location": "Pune, India", "url": f"https://x.test/{source_id}",
              "description": "About the role: Python and Docker."} | kw
    return JobPosting(source=source, board=board, source_id=source_id, title=title, **fields)


def rows(conn):
    return conn.execute("select * from jobs order by id").fetchall()


def test_new_changed_and_unchanged_jobs(conn):
    first = upsert_postings(conn, [job("1"), job("2", title="Data Intern")])
    assert (first.inserted, first.updated) == (2, 0)
    before = rows(conn)
    assert before[0]["level"] == "intern" and before[0]["skills"] == ["Docker", "Python"]

    again = upsert_postings(conn, [job("1"), job("2", title="Senior Data Engineer")])
    assert (again.inserted, again.updated) == (0, 1)
    after = rows(conn)
    assert after[0] == before[0]  # not touched at all
    assert after[1]["title"] == "Senior Data Engineer" and after[1]["level"] == "senior"
    assert after[1]["updated_at"] > before[1]["updated_at"]
    assert after[1]["first_seen_at"] == before[1]["first_seen_at"]


def test_new_link_is_saved_but_is_not_a_changed_text(conn):
    upsert_postings(conn, [job()])
    assert upsert_postings(conn, [job(url="https://x.test/new")]).updated == 0
    assert rows(conn)[0]["url"] == "https://x.test/new"


def test_rebuild_rewrites_unchanged_jobs(conn):
    upsert_postings(conn, [job()])
    conn.execute("update jobs set skills = '{}'")
    upsert_postings(conn, [job()])
    assert rows(conn)[0]["skills"] == []
    upsert_postings(conn, [job()], rebuild=True)
    assert rows(conn)[0]["skills"] == ["Docker", "Python"]


def test_same_role_on_another_board_is_skipped(conn):
    upsert_postings(conn, [job("1")])
    other = upsert_postings(conn, [job("99", source="ashby", company="ACME Inc", location="Pune")])
    assert (other.inserted, other.duplicates) == (0, 1)
    # the same company may list one role twice on its own board
    assert upsert_postings(conn, [job("2")]).inserted == 1


def test_missing_jobs_are_closed_and_can_come_back(conn):
    upsert_postings(conn, [job("1"), job("2", title="Data Intern")])
    assert close_missing(conn, "lever", "acme", {"1"}) == 1
    assert [r["closed_at"] is None for r in rows(conn)] == [True, False]
    upsert_postings(conn, [job("2", title="Data Intern")])
    assert rows(conn)[1]["closed_at"] is None


def test_broken_or_empty_board_closes_nothing(conn, monkeypatch):
    upsert_postings(conn, [job("1")])

    def broken(*args):
        raise httpx.ConnectError("board is down")

    monkeypatch.setitem(ingest.FETCHERS, "lever", broken)
    assert ingest_board(conn, None, "lever", "acme", "Acme") is None
    monkeypatch.setitem(ingest.FETCHERS, "lever", lambda *args: [])
    assert ingest_board(conn, None, "lever", "acme", "Acme").closed == 0
    assert rows(conn)[0]["closed_at"] is None
    errors = [r["error"] for r in conn.execute("select error from ingest_runs order by id")]
    assert errors == ["ConnectError: board is down", None]
