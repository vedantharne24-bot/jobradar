import io
import re

from pypdf import PdfReader

MAX_BYTES = 4_000_000  # vercel doesn't accept requests over 4.5 MB
MAX_PAGES = 5
MAX_CHARS = 20_000  # same limit as /api/match
MIN_CHARS = 50


class ResumeError(ValueError):
    """The message is shown to the user as is."""


_EMAIL = re.compile(r"\S+@\S+\.\w+")
_LINK = re.compile(r"(?:https?://|www\.)\S+|\b(?:github|gitlab|linkedin|leetcode)\.com/\S+|\S+\.github\.io\S*",
                   re.I)
_PHONE = re.compile(r"\+?\(?\d[\d ()-]{8,16}\d")


def hide_contacts(resume: str) -> str:
    """Take out emails, links and phone numbers. The models don't need them to compare jobs."""
    text = _LINK.sub("", _EMAIL.sub("", resume))
    # 10 digits or more, so "2021 - 2025" stays
    return _PHONE.sub(lambda m: "" if len(re.sub(r"\D", "", m[0])) >= 10 else m[0], text)


def resume_text(data: bytes, filename: str) -> str:
    """Plain text of an uploaded resume (.pdf or .txt)."""
    if len(data) > MAX_BYTES:
        raise ResumeError(f"That file is over {MAX_BYTES // 1_000_000} MB. Please upload a smaller one.")

    name = filename.lower()
    if name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join(page.extract_text() for page in reader.pages[:MAX_PAGES])
        except Exception as e:  # pypdf raises many different things on broken or locked files
            raise ResumeError("Couldn't open that PDF. Is it damaged or password protected?") from e
    elif name.endswith(".txt"):
        text = data.decode("utf-8-sig", errors="ignore")
    else:
        raise ResumeError("Please upload a PDF or TXT file.")

    text = re.sub(r"[ \t\x00]+", " ", text.replace("\r\n", "\n"))
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < MIN_CHARS:
        raise ResumeError("Couldn't find enough text in that file. If it's a scan or a photo, "
                          "paste the text instead.")
    return text[:MAX_CHARS]
