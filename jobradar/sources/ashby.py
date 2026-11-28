import httpx

from ..models import JobPosting
from ..text import html_to_text

API = "https://api.ashbyhq.com/posting-api/job-board/{board}"


def fetch(client: httpx.Client, board: str, name: str) -> list[JobPosting]:
    resp = client.get(API.format(board=board))
    resp.raise_for_status()

    postings = []
    for job in resp.json()["jobs"]:
        if not job.get("isListed", True):
            continue
        locations = [job.get("location") or ""]
        for extra in job.get("secondaryLocations") or []:
            locations.append(extra.get("location", "") if isinstance(extra, dict) else str(extra))
        location = " / ".join(loc for loc in locations if loc)

        postings.append(
            JobPosting(
                source="ashby",
                board=board,
                source_id=job["id"],
                company=name,
                title=job["title"].strip(),
                location=location,
                remote=bool(job.get("isRemote")) or job.get("workplaceType") == "Remote",
                url=job["jobUrl"],
                description=job.get("descriptionPlain")
                or html_to_text(job.get("descriptionHtml") or ""),
                posted_at=job.get("publishedAt"),
            )
        )
    return postings
