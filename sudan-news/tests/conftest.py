"""Test setup. Integration tests need PostgreSQL 16 + pgvector:
    TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/postgres   (admin URL)
A fresh database `sudan_news_test` is created per session. Without it, integration tests skip."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("LLM_ENABLED", "0")
os.environ.pop("REDIS_URL", None)


@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELINE_CACHE_DIR", str(tmp_path / "cache"))


@pytest.fixture(scope="session")
def db_url():
    admin = os.environ.get("TEST_DATABASE_URL")
    if not admin:
        pytest.skip("TEST_DATABASE_URL not set (integration tests need Postgres + pgvector)")
    from sqlalchemy import create_engine, text
    eng = create_engine(admin, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as c:
            c.execute(text("DROP DATABASE IF EXISTS sudan_news_test WITH (FORCE)"))
            c.execute(text("CREATE DATABASE sudan_news_test"))
    except Exception as e:
        pytest.skip(f"Postgres not reachable: {e}")
    from sqlalchemy.engine import make_url
    url = make_url(admin).set(database="sudan_news_test").render_as_string(hide_password=False)
    os.environ["DATABASE_URL"] = url
    from pipeline.db import init_db
    init_db(url)
    return url
