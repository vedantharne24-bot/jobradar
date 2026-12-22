import logging
import time

import httpx
import numpy as np
import psycopg

from .config import Settings, get_settings
from .llm import raise_for_status
from .text import about_role

log = logging.getLogger(__name__)

# enough for the role and the requirements. the tail is benefits and legal text that just
# adds noise to the vector
DESCRIPTION_CHARS = 1500
TEXT_VERSION = 2  # raise this when job_text() changes, then every job gets a new vector


class Embedder:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.client = httpx.Client(
            base_url=self.s.embed_base_url,
            headers={"Authorization": f"Bearer {self.s.embed_api_key}"},
            timeout=120,
        )

    def _embed(self, texts: list[str]) -> list[np.ndarray]:
        body = {"input": texts}
        if self.s.embed_path == "/embeddings":  # any other path already names the model
            body["model"] = self.s.embed_model
        if self.s.embed_send_dim:
            body["dimensions"] = self.s.embed_dim
        resp = self.client.post(self.s.embed_path, json=body)
        raise_for_status(resp)
        reply = resp.json()
        reply = reply.get("result") or reply  # cloudflare puts the answer in "result"
        data = sorted(reply["data"], key=lambda d: d["index"])
        vectors = [np.asarray(d["embedding"], dtype=np.float32) for d in data]
        if vectors and len(vectors[0]) != self.s.embed_dim:
            raise ValueError(
                f"model returned {len(vectors[0])} dims but EMBED_DIM is {self.s.embed_dim}"
            )
        return vectors

    def embed_documents(self, texts: list[str], tries: int = 4) -> list[np.ndarray]:
        for attempt in range(1, tries + 1):
            try:
                return self._embed([self.s.embed_doc_prefix + t for t in texts])
            except httpx.HTTPError as e:  # one hiccup shouldn't end a run of 400 requests
                if attempt == tries:
                    raise
                log.warning("embedding failed, trying again: %s", str(e)[:150])
                time.sleep(3 * attempt)

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([self.s.embed_query_prefix + text])[0]


def job_text(job: dict) -> str:
    skills = ", ".join(job["skills"])
    return (
        f"{job['title']}\n{job['company']} - {job['location']}\n"
        f"Skills: {skills}\n\n{about_role(job['description'])[:DESCRIPTION_CHARS]}"
    )


def embed_pending(
    conn: psycopg.Connection, embedder: Embedder, batch_size: int = 32, limit: int | None = None
) -> int:
    """Embed open jobs that are new, or whose text or model changed since they were last embedded."""
    made_with = f"{embedder.s.embed_model}/{TEXT_VERSION}/"
    done = 0
    while limit is None or done < limit:
        rows = conn.execute(
            """select id, title, company, location, skills, description, content_hash
               from jobs
               where closed_at is null
                 and (embedding is null or embedded_hash is distinct from %s || content_hash)
               order by id limit %s""",
            (made_with, batch_size),
        ).fetchall()
        if not rows:
            break
        vectors = embedder.embed_documents([job_text(r) for r in rows])
        with conn.cursor() as cur:
            cur.executemany(
                "update jobs set embedding = %s, embedded_hash = %s where id = %s",
                [(v, made_with + r["content_hash"], r["id"]) for r, v in zip(rows, vectors, strict=True)],
            )
        conn.commit()
        done += len(rows)
        if done % 1024 < batch_size:
            log.info("embedded %d", done)
    return done
