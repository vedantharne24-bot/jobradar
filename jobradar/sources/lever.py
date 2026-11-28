from datetime import UTC, datetime

import httpx

from ..models import JobPosting
from ..text import html_to_text

API = "https://api.lever.co/v0/postings/{board}"


def fetch(client: httpx.Client, board: str, name: str) -> list[JobPosting]:
    resp = client.get(API.format(board=board), params={"mode": "json"})
    resp.raise_for_status()

    postings = []
    for job in resp.json():
        cats = job.get("categories") or {}
        locations = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
        location = " / ".join(locations)

        # lever splits the description into an intro, a few titled lists and a closing part
        parts = [job.get("descriptionPlain") or ""]
        for section in job.get("lists") or []:
            parts.append(section.get("text") or "")
            parts.append(html_to_text(section.get("content") or ""))
        parts.append(job.get("additionalPlain") or "")
        description = "\n\n".join(p.strip() for p in parts if p and p.strip())

        created = job.get("createdAt")
        postings.append(
            JobPosting(
                source="lever",
                board=board,
                source_id=job["id"],
                company=name,
                title=job["text"].strip(),
                location=location,
                remote=job.get("workplaceType") == "remote" or "remote" in location.lower(),
                url=job["hostedUrl"],
                description=description,
                posted_at=datetime.fromtimestamp(created / 1000, tz=UTC) if created else None,
            )
        )
    return postings
