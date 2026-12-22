import pytest
from fastapi.testclient import TestClient

from jobradar.api import app
from jobradar.resume import MAX_BYTES, MAX_CHARS, ResumeError, hide_contacts, resume_text

LINES = ["Asha Rao", "Skills: Python, FastAPI, PostgreSQL, Docker", "Project: URL shortener with rate limits"]


def make_pdf(lines: list[str]) -> bytes:
    """Smallest PDF that shows some lines of text."""
    shown = " ".join(f"({line}) Tj T*" for line in lines)
    stream = f"BT /F1 12 Tf 14 TL 72 720 Td {shown} ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)


def test_reads_pdf_lines():
    assert resume_text(make_pdf(LINES), "My CV.PDF").splitlines() == LINES


def test_txt_is_cleaned_and_cut():
    text = resume_text(("﻿Python   dev\r\n\r\n\r\n\r\n" + "x" * 30_000).encode(), "cv.txt")
    assert text.startswith("Python dev\n\nxxx")
    assert len(text) == MAX_CHARS


@pytest.mark.parametrize("data, name, message", [
    (b"definitely not a pdf" * 10, "cv.pdf", "Couldn't open"),
    (make_pdf(["scan"]), "cv.pdf", "enough text"),
    (b"x" * 100, "cv.docx", "PDF or TXT"),
    (b"x" * (MAX_BYTES + 1), "cv.txt", "4 MB"),
])
def test_bad_files_get_a_clear_message(data, name, message):
    with pytest.raises(ResumeError, match=message):
        resume_text(data, name)


def test_upload_endpoint():
    client = TestClient(app)  # no "with": this route needs neither the database nor a model
    ok = client.post("/api/resume", files={"file": ("cv.pdf", make_pdf(LINES))})
    assert ok.status_code == 200 and "FastAPI" in ok.json()["text"]
    bad = client.post("/api/resume", files={"file": ("cv.docx", b"x" * 100)})
    assert bad.status_code == 422 and bad.json()["detail"] == "Please upload a PDF or TXT file."


def test_hide_contacts_keeps_everything_else():
    text = ("Asha Rao, Pune | +91 98765 43210 | asha@mail.test | linkedin.com/in/asha | asha.github.io/cv\n"
            "B.Tech 2021 - 2025, CGPA 8.9. Cut load time by 40%. Python, github actions, Node.js")
    hidden = hide_contacts(text)
    for secret in ("98765", "43210", "asha@", "linkedin.com", "github.io"):
        assert secret not in hidden
    for kept in ("Asha Rao, Pune", "2021 - 2025", "8.9", "40%", "github actions", "Node.js"):
        assert kept in hidden
