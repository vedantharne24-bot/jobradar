import httpx

from jobradar.sources import ashby, greenhouse, lever

GREENHOUSE = {
    "jobs": [
        {
            "id": 101,
            "title": " Backend Engineer ",
            "company_name": "Acme",
            "location": {"name": "Remote - India"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
            "content": "&lt;p&gt;Python and Postgres&lt;/p&gt;",
            "first_published": "2026-11-01T10:00:00-04:00",
        }
    ]
}

LEVER = [
    {
        "id": "abc-1",
        "text": "Data Analyst",
        "categories": {"location": "Pune", "allLocations": ["Pune", "Mumbai"]},
        "workplaceType": "hybrid",
        "hostedUrl": "https://jobs.lever.co/acme/abc-1",
        "descriptionPlain": "Intro text.",
        "lists": [{"text": "What you'll do", "content": "<li>SQL dashboards</li>"}],
        "additionalPlain": "",
        "createdAt": 1767225600000,
    }
]

ASHBY = {
    "jobs": [
        {
            "id": "u-1",
            "title": "ML Engineer",
            "location": "Bengaluru",
            "secondaryLocations": [{"location": "Delhi"}],
            "isRemote": False,
            "workplaceType": "OnSite",
            "isListed": True,
            "jobUrl": "https://jobs.ashbyhq.com/acme/u-1",
            "descriptionPlain": "PyTorch, LLMs",
            "publishedAt": "2026-10-01T00:00:00+00:00",
        },
        {"id": "u-2", "title": "Hidden", "isListed": False, "jobUrl": "x"},
    ]
}


def client_returning(payload):
    return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload)))


def test_greenhouse():
    [job] = greenhouse.fetch(client_returning(GREENHOUSE), "acme", "Acme Inc")
    assert job.source_id == "101"
    assert job.title == "Backend Engineer"
    assert job.remote is True
    assert job.description == "Python and Postgres"
    assert job.posted_at.year == 2026


def test_lever_joins_lists_into_description():
    [job] = lever.fetch(client_returning(LEVER), "acme", "Acme")
    assert job.location == "Pune / Mumbai"
    assert job.remote is False
    assert "What you'll do" in job.description
    assert "- SQL dashboards" in job.description
    assert job.posted_at.year == 2026


def test_ashby_skips_unlisted():
    jobs = ashby.fetch(client_returning(ASHBY), "acme", "Acme")
    assert [j.source_id for j in jobs] == ["u-1"]
    assert jobs[0].location == "Bengaluru / Delhi"
