from types import SimpleNamespace

import numpy as np

from jobradar.embed import embed_pending, job_text
from jobradar.ingest import upsert_postings

from .test_ingest import job


class FakeEmbedder:
    def __init__(self, model="model-a"):
        self.s = SimpleNamespace(embed_model=model)

    def embed_documents(self, texts):
        return [np.ones(768, dtype=np.float32) for _ in texts]


def test_only_new_changed_or_other_model_jobs_are_embedded(conn):
    upsert_postings(conn, [job("1"), job("2", title="Data Intern")])
    assert embed_pending(conn, FakeEmbedder()) == 2
    assert embed_pending(conn, FakeEmbedder()) == 0
    upsert_postings(conn, [job("2", title="Data Science Intern")])
    assert embed_pending(conn, FakeEmbedder()) == 1
    # vectors of two models can't be compared, so a new model means new vectors
    assert embed_pending(conn, FakeEmbedder("model-b")) == 2


def test_job_text_skips_the_company_intro():
    text = job_text({"title": "Accountant", "company": "Acme", "location": "", "skills": [],
                     "description": "Acme is an AI platform. " * 100 + "\nAbout the role\nClose the books."})
    assert text.endswith("Close the books.") and "AI platform" not in text
