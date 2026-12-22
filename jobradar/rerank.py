import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
from pydantic import ValidationError

from .config import Settings, get_settings
from .llm import LLM
from .models import MatchReason, RerankResponse
from .skills import extract_skills
from .text import about_role, norm

log = logging.getLogger(__name__)

SYSTEM = """You compare one candidate's resume with a few job postings and judge the fit.
Rules:
- same_field: is it the same broad profession, going by the job's title and duties? Every engineering job
  (backend, frontend, data, AI, security, IT) is the same field for a software student, whatever the product
  is about. Recruiting, sales, operations, accounting, legal and art jobs are not, even at a tech company.
- score is 0-100. 80+ means a strong fit, 50-79 partial, under 50 weak. Under 30 if same_field is false.
  Consider skills, seniority (a student should not get senior roles scored high) and location.
- matched_skills: only skills that are in the resume AND asked for by the job.
- missing_skills: up to 5 of the most important things the job asks for that the resume does not show.
- reason: one or two plain sentences. No hype, no guarantees.
- Use only the job_id values you are given. Return one result per job.
Reply with JSON only."""

FORMAT = (
    '{"results": [{"job_id": <int>, "same_field": <true|false>, "score": <0-100>, "matched_skills": [<str>], '
    '"missing_skills": [<str>], "reason": <str>}]}'
)

RESUME_CHARS = 3000
JOB_CHARS = 600
MAX_MISSING = 5  # a list of 15 "missing" skills isn't useful to anyone
OTHER_FIELD_MAX = 30  # highest score for a job in another profession


def build_prompt(resume: str, jobs: list[dict]) -> str:
    cards = []
    for j in jobs:
        cards.append(
            f"job_id: {j['id']}\n"
            f"title: {j['title']} ({j['level']})\n"
            f"company: {j['company']}\n"
            f"location: {j['location'] or 'n/a'}{' (remote)' if j['remote'] else ''}\n"
            f"skills: {', '.join(j['skills']) or 'n/a'}\n"
            f"description: {about_role(j['description'])[:JOB_CHARS]}"
        )
    jobs_block = "\n\n---\n\n".join(cards)
    return f"RESUME:\n{resume[:RESUME_CHARS]}\n\nJOBS:\n{jobs_block}\n\nFormat: {FORMAT}"


def _extract_json(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # reasoning models
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    return text[start : end + 1]


def _in_resume(skill: str, resume_skills: set[str], resume_norm: str) -> bool:
    found = extract_skills(skill)
    if found:
        return all(s in resume_skills for s in found)
    return norm(skill) in resume_norm


def parse_response(text: str, allowed_ids: set[int], resume: str) -> list[MatchReason]:
    data = RerankResponse.model_validate_json(_extract_json(text))
    resume_skills = set(extract_skills(resume))
    resume_norm = norm(resume)

    results, seen = [], set()
    for r in data.results:
        if r.job_id not in allowed_ids or r.job_id in seen:
            log.info("dropping result for unknown/duplicate job_id %s", r.job_id)
            continue
        seen.add(r.job_id)
        if not r.same_field:
            r.score = min(r.score, OTHER_FIELD_MAX)
        # the model sometimes "matches" a skill the candidate never mentioned, or calls a skill
        # missing when it's right there in the resume - check both against the actual text
        r.matched_skills = [s for s in r.matched_skills if _in_resume(s, resume_skills, resume_norm)]
        r.missing_skills = [s for s in r.missing_skills
                            if not _in_resume(s, resume_skills, resume_norm)][:MAX_MISSING]
        results.append(r)
    return results


class Reranker:
    def __init__(self, settings: Settings | None = None, llm: LLM | None = None):
        self.s = settings or get_settings()
        self.llm = llm or LLM(self.s)

    def _score_batch(self, resume: str, jobs: list[dict]) -> list[MatchReason]:
        messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": build_prompt(resume, jobs)},
        ]
        allowed = {j["id"] for j in jobs}
        for attempt in range(2):
            try:
                reply = self.llm.chat(messages)
            except httpx.HTTPError as e:  # down, too slow, or the daily quota is used up
                log.warning("no reply from the LLM: %s", str(e)[:200])
                return []
            try:
                return parse_response(reply, allowed, resume)
            except (ValidationError, ValueError, json.JSONDecodeError) as e:
                log.warning("bad rerank reply (attempt %d): %s", attempt + 1, str(e)[:200])
                messages += [
                    {"role": "assistant", "content": reply},
                    {"role": "user", "content": f"That was not valid: {str(e)[:300]}\n"
                                                f"Reply again with JSON only in this format: {FORMAT}"},
                ]
        return []  # caller falls back to the retrieval order for these jobs

    def rerank(self, resume: str, jobs: list[dict]) -> dict[int, MatchReason]:
        size = self.s.rerank_batch
        batches = [jobs[i : i + size] for i in range(0, len(jobs), size)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            outputs = pool.map(lambda b: self._score_batch(resume, b), batches)
        return {r.job_id: r for batch in outputs for r in batch}


def order_by_rerank(jobs: list[dict], reasons: dict[int, MatchReason]) -> list[dict]:
    """Scored jobs first (highest score, ties keep retrieval order), then any the LLM skipped."""
    scored = [j for j in jobs if j["id"] in reasons]
    unscored = [j for j in jobs if j["id"] not in reasons]
    scored.sort(key=lambda j: -reasons[j["id"]].score)  # sort is stable
    return scored + unscored
