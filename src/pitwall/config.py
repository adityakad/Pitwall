"""Runtime settings, read from environment variables (or a local .env file).

Every variable is documented in .env.example. No secret has a default value.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App
    log_level: str = "INFO"
    data_dir: Path = Path("data")

    # Retrieval (milestone 3)
    # QDRANT_URL set -> Qdrant server (docker compose / Qdrant Cloud). Unset -> embedded on disk.
    qdrant_url: str | None = None
    qdrant_api_key: SecretStr | None = None
    qdrant_path: Path = Path("data/qdrant")
    qdrant_collection: str = "f1_regulations"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: Path | None = Path(".cache/fastembed")
    retrieval_setup: str = "hybrid_rerank"
    retrieval_candidates: int = 30  # per first-stage retriever, before fusion / rerank

    # Generation (milestone 4)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_thinking_budget: int | None = None  # e.g. 0 to turn thinking off on Flash models
    gemini_max_output_tokens: int = 4096  # includes thinking tokens
    answer_k: int = 6  # passages given to the LLM
    # hybrid_rerank only: refuse without an LLM call if the best cross-encoder score is lower.
    refusal_min_score: float | None = -8.0
    # LLM judge for evals: a different model, so it has its own free quota and does not
    # grade its own answers.
    judge_model: str = "gemini-3.1-flash-lite"

    # Tracing (milestone 7)
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_environment: str = "development"  # e.g. production on Render

    # Cost estimate (USD per 1M tokens, input and output), merged over pitwall.pricing's
    # table. JSON in the env var: MODEL_PRICES='{"gemini-3.5-flash-lite": [0.30, 2.50]}'.
    model_prices: dict[str, tuple[float, float]] = {}

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def chunks_path(self) -> Path:
        return self.processed_dir / "chunks.jsonl"


@lru_cache
def get_settings() -> Settings:
    return Settings()
