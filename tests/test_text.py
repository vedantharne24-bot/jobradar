from jobradar.skills import extract_skills
from jobradar.text import detect_level, fingerprint, html_to_text


def test_html_to_text_handles_double_escaped_greenhouse_content():
    raw = "&lt;div&gt;&lt;strong&gt;About us&lt;/strong&gt;&lt;/div&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;li&gt;SQL &amp;amp; APIs&lt;/li&gt;&lt;/ul&gt;"  # noqa: E501
    text = html_to_text(raw)
    assert "About us" in text
    assert "- Python" in text
    assert "SQL & APIs" in text
    assert "<" not in text


def test_html_to_text_plain_html():
    assert html_to_text("<p>Hello&nbsp;world</p><p>Bye</p>") == "Hello world\n\nBye"
    assert html_to_text("") == ""


def test_fingerprint_ignores_punctuation_and_company_suffix():
    a = fingerprint("Acme Technologies Pvt Ltd", "Software Engineer (Backend)", "Bengaluru, India")
    b = fingerprint("acme", "Software Engineer - Backend", "Bengaluru")
    assert a == b


def test_fingerprint_differs_by_city():
    assert fingerprint("Acme", "SWE", "Pune") != fingerprint("Acme", "SWE", "Mumbai")


def test_detect_level():
    assert detect_level("Software Engineering Intern, Summer 2027") == "intern"
    assert detect_level("Senior Backend Engineer") == "senior"
    assert detect_level("Associate Director, Sales") == "senior"
    assert detect_level("Software Engineer I") == "entry"
    assert detect_level("Software Engineer II") == "unspecified"
    assert detect_level("New Grad Software Engineer") == "entry"


def test_skills_word_boundaries():
    skills = extract_skills("We use JavaScript, PostgreSQL and C++. Some Java is a plus.")
    assert "JavaScript" in skills
    assert "Java" in skills
    assert "PostgreSQL" in skills
    assert "C++" in skills
    # "sql" inside "postgresql" should not count as plain SQL
    assert "SQL" not in skills


def test_skills_avoid_common_english():
    skills = extract_skills("You will excel in a fast team. Spring 2027 start. The rest is fun.")
    assert skills == []


def test_skills_llm_terms():
    skills = extract_skills("Build RAG pipelines with LLMs, embeddings and pgvector")
    assert {"RAG", "LLMs", "Embeddings", "Vector Databases"} <= set(skills)
