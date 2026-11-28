import hashlib
import html
import re
from html.parser import HTMLParser

_BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "tr", "section", "h1", "h2", "h3", "h4", "h5"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(raw: str) -> str:
    if not raw:
        return ""
    # greenhouse escapes the html one extra time (&lt;div&gt;...)
    if "&lt;" in raw and "<" not in raw:
        raw = html.unescape(raw)
    parser = _TextExtractor()
    parser.feed(raw)
    text = "".join(parser.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def norm(s: str) -> str:
    """lowercase, keep letters/digits and + # (c++, c#), collapse spaces"""
    s = re.sub(r"[^a-z0-9+#]+", " ", s.lower())
    return " ".join(s.split())


_COMPANY_NOISE = re.compile(
    r"\b(inc|llc|ltd|limited|pvt|private|corp|corporation|technologies|labs|the)\b"
)


def fingerprint(company: str, title: str, location: str) -> str:
    """Same role posted on two boards should get the same fingerprint.

    Only the first part of the location is used ("Bengaluru, Karnataka, India" -> "bengaluru")
    because boards format the rest differently.
    """
    company_key = " ".join(_COMPANY_NOISE.sub(" ", norm(company)).split())
    first_loc = re.split(r"[,/;|]", location)[0] if location else ""
    key = f"{company_key}|{norm(title)}|{norm(first_loc)}"
    return hashlib.sha1(key.encode()).hexdigest()


def content_hash(*parts: str) -> str:
    return hashlib.sha1("\x1f".join(parts).encode()).hexdigest()


# order matters: an "Associate Director" is senior, not entry level
_LEVEL_PATTERNS = [
    ("intern", r"\b(intern|internship|apprentice|trainee)\b"),
    ("senior", r"\b(senior|sr|staff|principal|lead|head|director|manager|vp|architect)\b"),
    ("entry", r"\b(new grad|graduate|entry level|junior|jr|associate)\b|\b(engineer|developer) i\b"),
]


def detect_level(title: str) -> str:
    t = norm(title)
    for level, pattern in _LEVEL_PATTERNS:
        if re.search(pattern, t):
            return level
    return "unspecified"
