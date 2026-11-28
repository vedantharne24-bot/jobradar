from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://jobradar:jobradar@127.0.0.1:5442/jobradar"

    # Embeddings and chat both go through the OpenAI-compatible API, so the same code
    # talks to Ollama locally and to a hosted provider when deployed.
    embed_base_url: str = "http://localhost:11434/v1"
    embed_api_key: str = "ollama"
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

    rerank_top: int = 10
    rerank_batch: int = 5

    boards_file: str = "boards.toml"


@lru_cache
def get_settings() -> Settings:
    return Settings()
