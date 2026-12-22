from datetime import datetime

from pydantic import BaseModel, Field


class JobPosting(BaseModel):
    """A posting as it comes out of a source, before it's stored."""

    source: str
    board: str
    source_id: str
    company: str
    title: str
    location: str = ""
    remote: bool = False
    url: str
    description: str = ""
    posted_at: datetime | None = None


class MatchReason(BaseModel):
    job_id: int
    same_field: bool = True  # is it the kind of work the candidate does? asked before the score
    score: int = Field(ge=0, le=100)
    matched_skills: list[str] = []
    missing_skills: list[str] = []
    reason: str


class RerankResponse(BaseModel):
    results: list[MatchReason]
