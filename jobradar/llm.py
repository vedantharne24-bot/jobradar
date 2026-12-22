import httpx

from .config import Settings, get_settings

MAX_TOKENS = 2000  # a batch of 5 scored jobs is about 600. stops a reply that never ends


def raise_for_status(resp: httpx.Response) -> None:
    """Like resp.raise_for_status(), but with the reason the provider gave."""
    if resp.is_error:
        reason = " ".join(resp.text[:300].split())
        raise httpx.HTTPStatusError(f"{resp.status_code} from {resp.url.host}: {reason}",
                                    request=resp.request, response=resp)


class LLM:
    """Minimal client for any OpenAI-compatible /chat/completions endpoint."""

    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.client = httpx.Client(
            base_url=self.s.llm_base_url,
            headers={"Authorization": f"Bearer {self.s.llm_api_key}"},
            timeout=self.s.llm_timeout,
        )

    def chat(self, messages: list[dict], json_mode: bool = True, temperature: float = 0.0) -> str:
        body = {"model": self.s.llm_model, "messages": messages, "temperature": temperature,
                "max_tokens": MAX_TOKENS, **self.s.llm_extra}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.s.llm_reasoning_effort:
            body["reasoning_effort"] = self.s.llm_reasoning_effort
        resp = self.client.post("/chat/completions", json=body)
        raise_for_status(resp)
        return resp.json()["choices"][0]["message"].get("content") or ""
