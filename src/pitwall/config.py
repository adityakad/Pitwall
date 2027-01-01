"""Runtime settings, read from environment variables (or a local .env file).

Every variable is documented in .env.example. No secret has a default value.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App
    log_level: str = "INFO"
    data_dir: Path = Path("data")

    # Retrieval (milestone 3)
    # QDRANT_URL set -> Qdrant server (docker compose / Qdrant Cloud). Unset -> inside the app.
    qdrant_url: str | None = None
    qdrant_api_key: SecretStr | None = None
    qdrant_path: Path = Path("data/qdrant")
    qdrant_collection: str = "f1_regulations"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: Path | None = Path(".cache/fastembed")
    # 0 = one per core. They keep spinning after each question, which on a small share of a
    # processor takes the time of everything else: the Docker image sets 1.
    model_threads: int = Field(default=0, ge=0)
    # hybrid is the deployed default: it matched hybrid_rerank on the full eval and fits in
    # 512 MB of RAM (Render's free plan); hybrid_rerank needs about 150 MB more.
    retrieval_setup: str = "hybrid"
    retrieval_candidates: int = 100  # taken from each search before they are merged
    rerank_candidates: int = 30  # merged results the cross-encoder re-scores
    # Everyday questions for each rule (`make asked`), which search compares a question with too.
    # Written by a free model that the app doesn't use, so that visitors keep their quota.
    asked_path: Path = Path("data/asked.json")
    asked_model: str = "gemma-4-31b-it"

    # Generation (milestone 4)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    # Answers while gemini_model is out of quota or overloaded; quotas are per model. Empty = off.
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    # How long both models think before they answer. By default they hardly do; with "medium" they
    # keep the exceptions straight, for about 3 seconds more. Empty = the model's own default.
    gemini_thinking_level: Literal["", "minimal", "low", "medium", "high"] = "medium"
    gemini_max_output_tokens: int = 8192  # includes thinking tokens
    answer_k: int = 6  # passages given to the LLM
    # hybrid_rerank only: refuse without an LLM call if the best cross-encoder score is lower.
    refusal_min_score: float | None = -8.0
    # LLM judge for evals: a different model, so it has its own free quota and does not
    # grade its own answers.
    judge_model: str = "gemini-3.1-flash-lite"
    # Rewrites follow-up questions into standalone ones before retrieval. A different model
    # from the answerer, so follow-ups draw on a separate free quota.
    condense_model: str = "gemini-3.1-flash-lite"

    # Tracing (milestone 7)
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_environment: str = "development"  # e.g. production on Render

    # Public demo limits (milestone 8), in memory per process. The daily cap keeps the
    # deployed app under the free Gemini quota of 500 calls: one for a question, and another for
    # those that would otherwise be refused. Cached answers don't count.
    rate_limit_per_minute: int = 5  # per client
    rate_limit_per_day: int = 50  # per client
    daily_request_cap: int = 300  # all clients together
    answer_cache_size: int = 256
    # Answers to the questions the web app suggests (`make answers`): served without a Gemini
    # call, and never pushed out of the cache.
    prepared_answers_path: Path = Path("web/data/answers.json")
    checked_answers_path: Path = Path("data/checked_answers.json")  # the eval's right answers
    # Verdicts on the web app's example incidents (`make verdicts`).
    prepared_verdicts_path: Path = Path("web/data/verdicts.json")

    # Browsers on these origins may call the API (the web app on Vercel). Comma-separated,
    # e.g. "https://pitwall.vercel.app,http://localhost:3000". The regex also allows preview
    # deploys, e.g. "https://pitwall-[a-z0-9-]+\.vercel\.app".
    cors_origins: str = ""
    cors_origin_regex: str | None = None
    # Where the web app runs. When set, the API's own simple page at / redirects there, so
    # old links to the API host land on the full app. Unset: / serves the simple page.
    web_app_url: str | None = None

    # Signs links to an answer (pitwall.share). Any long random text; changing it breaks links
    # already shared. Unset: answers can't be shared.
    share_secret: SecretStr | None = None

    # Cost estimate (USD per 1M tokens, input and output), merged over pitwall.pricing's
    # table. JSON in the env var: MODEL_PRICES='{"gemini-3.5-flash-lite": [0.30, 2.50]}'.
    model_prices: dict[str, tuple[float, float]] = {}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    def trusts_origin(self, origin: str) -> bool:
        """Whether a website's visitors may call the API from their browser."""
        pattern = self.cors_origin_regex
        return origin in self.cors_origin_list or bool(pattern and re.fullmatch(pattern, origin))

    @property
    def connect_page(self) -> str | None:
        """The web app's page on using PitWall from another assistant."""
        return f"{self.web_app_url.rstrip('/')}/connect" if self.web_app_url else None

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def chunks_path(self) -> Path:
        return self.processed_dir / "chunks.jsonl"

    @property
    def deleted_path(self) -> Path:
        return self.processed_dir / "deleted.json"

    @property
    def labels_path(self) -> Path:
        """The issue and page of every text before the last update of the regulations."""
        return self.processed_dir / "labels.json"

    @property
    def sources_path(self) -> Path:
        return self.data_dir / "sources.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
