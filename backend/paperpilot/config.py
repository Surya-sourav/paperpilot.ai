"""Runtime configuration, read from environment variables (or a .env file).

Every model choice is a plain `provider:model` string handed to LangChain's
`init_chat_model`, so switching providers is a one-line change in `.env`.
Leave PAPERPILOT_MODEL unset (or set it to "offline") to run the whole app
without any API key: every agent then falls back to deterministic,
extractive heuristics. That mode is what the test-suite uses.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PAPERPILOT_", env_file=".env", extra="ignore"
    )

    # --- Models -----------------------------------------------------------
    # Main model: answers, explanations, scripts. Examples:
    #   anthropic:claude-sonnet-4-5   openai:gpt-4.1   google_genai:gemini-2.5-pro
    #   groq:openai/gpt-oss-120b  ollama:qwen3:14b  cerebras:llama-3.3-70b
    model: str = "offline"
    # Fast model: routing, query rewriting, per-section map steps. Defaults to `model`.
    fast_model: str | None = None
    temperature: float = 0.2
    max_tokens: int = 4096
    # Optional embeddings for hybrid retrieval, e.g. "openai:text-embedding-3-small".
    # BM25 alone is used when unset.
    embeddings: str | None = None
    # Provider-side retries (with backoff) before a call falls back to offline heuristics.
    # Matters on rate-limited free tiers (e.g. Groq returns 429 with retry-after).
    max_retries: int = 3
    # Max parallel per-section LLM calls in the summarizer's map step (avoids 429 bursts).
    summary_concurrency: int = 3

    # --- Storage ----------------------------------------------------------
    data_dir: Path = Path("./data")
    checkpointer: str = "sqlite"  # "sqlite" | "memory"

    # --- External services --------------------------------------------------
    semantic_scholar_api_key: str | None = Field(
        default=None, validation_alias="SEMANTIC_SCHOLAR_API_KEY"
    )
    semantic_scholar_base_url: str = "https://api.semanticscholar.org"
    crossref_base_url: str = "https://api.crossref.org"
    arxiv_base_url: str = "https://export.arxiv.org"
    # Optional: Crossref routes requests that include a contact email to its faster "polite" pool.
    contact_email: str | None = None
    http_timeout_s: float = 20.0

    # --- Text-to-speech -----------------------------------------------------
    tts_provider: str = "gtts"  # "gtts" | "openai" | "none"
    openai_tts_model: str = "gpt-4o-mini-tts"

    # --- Server -----------------------------------------------------------
    cors_origins: list[str] = ["http://localhost:3000"]
    max_upload_mb: int = 50

    # --- Retrieval ----------------------------------------------------------
    chunk_chars: int = 1400
    chunk_overlap: int = 200
    top_k: int = 6

    @property
    def offline(self) -> bool:
        return self.model.strip().lower() in {"", "offline", "none", "fake"}

    @property
    def papers_dir(self) -> Path:
        path = self.data_dir / "papers"
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    # Provider SDKs read their keys (GROQ_API_KEY, ANTHROPIC_API_KEY, ...) from the process
    # environment, but pydantic-settings only reads PAPERPILOT_* fields from .env. Export the
    # rest of .env too, without overriding variables that are really set (Docker, Render).
    load_dotenv(".env", override=False)
    return Settings()
