import json

import httpx
import pytest

from jobradar.config import Settings
from jobradar.embed import Embedder
from jobradar.llm import LLM


def make(**kw):
    return Settings(_env_file=None, **kw)


def test_local_by_default():
    s = make()
    assert "localhost" in s.llm_base_url and s.scores_per_day == 0


def test_two_cloudflare_settings_switch_both_models():
    s = make(cloudflare_account_id="acc", cloudflare_api_token="secret", scores_per_visitor=3)
    assert s.embed_base_url == s.llm_base_url and "/accounts/acc/ai/v1" in s.llm_base_url
    assert s.embed_api_key == s.llm_api_key == "secret"
    assert s.embed_model.startswith("@cf/") and s.llm_model.startswith("@cf/")
    assert s.scores_per_visitor == 3 and s.scores_per_day > 0  # what's set by hand wins


def test_requests_that_cloudflare_gets():
    sent = []

    def answer(request):
        body = json.loads(request.content)
        sent.append((request.url.path, request.headers["authorization"], body))
        if "input" in body:
            return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.5] * 768}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    s = make(cloudflare_account_id="acc", cloudflare_api_token="secret")
    llm, embedder = LLM(s), Embedder(s)
    for part in (llm, embedder):
        part.client = httpx.Client(base_url=part.client.base_url, headers=part.client.headers,
                                   transport=httpx.MockTransport(answer))
    assert llm.chat([{"role": "user", "content": "hi"}]) == "{}"
    assert embedder.embed_query("python").shape == (768,)

    (chat_path, auth, chat), (embed_path, _, embed) = sent
    assert chat_path == "/client/v4/accounts/acc/ai/v1/chat/completions" and auth == "Bearer secret"
    assert chat["chat_template_kwargs"] == {"enable_thinking": False} and "reasoning_effort" not in chat
    assert embed_path == "/client/v4/accounts/acc/ai/v1/embeddings"
    assert embed["input"] == ["task: search result | query: python"]


def test_errors_say_why():
    answer = httpx.Response(401, json={"errors": [{"message": "Invalid API Token"}]})
    llm = LLM(make())
    llm.client = httpx.Client(base_url="https://ai.test", transport=httpx.MockTransport(lambda r: answer))
    with pytest.raises(httpx.HTTPStatusError, match="401 from ai.test: .*Invalid API Token"):
        llm.chat([])
