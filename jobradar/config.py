from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# what changes when the models run on Cloudflare Workers AI instead of a local Ollama
CLOUDFLARE = {
    "embed_model": "@cf/google/embeddinggemma-2",
    "embed_doc_prefix": "title: none | text: ",
    "embed_query_prefix": "task: search result | query: ",
    "llm_model": "@cf/google/gemma-4-26b-a4b-it",
    "llm_reasoning_effort": "",
    "llm_extra": {"chat_template_kwargs": {"enable_thinking": False}},
    "ai_name": "Cloudflare",
    # the free plan has 10,000 "neurons" a day. one scored match takes about 70
    "scores_per_visitor": 10,
    "scores_per_day": 120,
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://jobradar:jobradar@127.0.0.1:5442/jobradar"

    # Embeddings and chat both go through the OpenAI-compatible API, so the same code
    # talks to Ollama locally and to a hosted provider when deployed.
    embed_base_url: str = "http://localhost:11434/v1"
    embed_api_key: str = "ollama"
    embed_path: str = "/embeddings"
    embed_model: str = "nomic-embed-text"
    embed_dim: int = 768
    # some models (gemini-embedding-001) default to more dims than an hnsw index allows
    embed_send_dim: bool = False
    # nomic-embed-text was trained with these task prefixes, other models ignore them
    embed_doc_prefix: str = "search_document: "
    embed_query_prefix: str = "search_query: "

    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen3:8b"
    llm_timeout: float = 180
    # "none" turns off thinking on qwen3 / gemini 2.5 flash, set empty to not send it
    llm_reasoning_effort: str = "none"
    llm_extra: dict = {}  # anything else a provider wants in the request

    # set these two and both models run on Cloudflare
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""

    ai_name: str = ""  # shown on the page: who gets to see the resume text
    # AI scores per day, 0 = no limit
    scores_per_visitor: int = 0
    scores_per_day: int = 0

    rerank_top: int = 10
    rerank_batch: int = 5

    boards_file: str = "boards.toml"

    @model_validator(mode="after")
    def use_cloudflare(self):
        if self.cloudflare_account_id and self.cloudflare_api_token:
            url = f"https://api.cloudflare.com/client/v4/accounts/{self.cloudflare_account_id}/ai"
            # /v1/embeddings renames "input" to "text", which this model rejects. its own address works
            values = {**CLOUDFLARE, "llm_base_url": f"{url}/v1", "embed_base_url": f"{url}/run",
                      "embed_path": f"/{CLOUDFLARE['embed_model']}",
                      "embed_api_key": self.cloudflare_api_token, "llm_api_key": self.cloudflare_api_token}
            for name, value in values.items():
                if name not in self.model_fields_set:  # settings given by hand win
                    setattr(self, name, value)
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
