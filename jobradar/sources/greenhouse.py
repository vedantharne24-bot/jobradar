import httpx

from ..models import JobPosting
from ..text import html_to_text

API = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"


def fetch(client: httpx.Client, board: str, name: str) -> list[JobPosting]:
    resp = client.get(API.format(board=board), params={"content": "true"})
    resp.raise_for_status()

    postings = []
    for job in resp.json()["jobs"]:
        location = (job.get("location") or {}).get("name") or ""
        postings.append(
            JobPosting(
                source="greenhouse",
                board=board,
                source_id=str(job["id"]),
                # company_name is sometimes "Rubrik Job Board" etc, the configured name is cleaner
                company=name,
                title=job["title"].strip(),
                location=location,
                remote="remote" in location.lower(),
                url=job["absolute_url"],
                description=html_to_text(job.get("content") or ""),
                posted_at=job.get("first_published") or job.get("updated_at"),
            )
        )
    return postings
