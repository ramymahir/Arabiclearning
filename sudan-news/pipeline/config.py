"""Runtime settings from environment variables (spec §5). Secrets never live in the repo."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/sudan_news"))
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL"))
    llm_model_fast: str = field(default_factory=lambda: _env("LLM_MODEL_FAST", "claude-haiku-5-5"))
    llm_model_strong: str = field(default_factory=lambda: _env("LLM_MODEL_STRONG", "claude-opus-5-5"))
    llm_enabled: bool = field(default_factory=lambda: _env("LLM_ENABLED", "1") == "1")
    embedding_provider: str = field(default_factory=lambda: _env("EMBEDDING_PROVIDER", "e5"))
    daily_llm_budget_usd: float = field(default_factory=lambda: float(_env("DAILY_LLM_BUDGET_USD", "5")))
    tz_display: str = field(default_factory=lambda: _env("TZ_DISPLAY", "Africa/Khartoum"))
    fetch_article_pages: bool = field(default_factory=lambda: _env("FETCH_ARTICLE_PAGES", "1") == "1")
    user_agent: str = field(default_factory=lambda: _env("PIPELINE_USER_AGENT", "SudanNewsBot/1.0 (+https://example.org/contact)"))
    cache_dir: Path = field(default_factory=lambda: Path(_env("PIPELINE_CACHE_DIR", str(ROOT.parent / ".cache"))))


def settings() -> Settings:
    return Settings()
