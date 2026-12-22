import pytest
from fastapi.testclient import TestClient

from jobradar.api import app

client = TestClient(app)  # no "with": the page needs neither the database nor a model


@pytest.mark.parametrize("path, kind", [
    ("/", "text/html"), ("/style.css", "text/css"), ("/app.js", "javascript"), ("/favicon.svg", "image/svg"),
    ("/share.jpg", "image/jpeg"),
])
def test_page_files_are_served_and_revalidated(path, kind):
    resp = client.get(path)
    assert resp.status_code == 200 and kind in resp.headers["content-type"]
    assert resp.headers["cache-control"] == "no-cache"


def test_page_does_not_hide_the_api():
    skills = client.post("/api/skills", json={"text": "Python and Docker"}).json()["skills"]
    assert skills == ["Docker", "Python"]
    assert client.get("/api/nope").status_code == 404
