"""Database access. SQL is written against the frozen contract in db/schema.sql (no ORM models
to keep in sync with it)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pgvector.psycopg import register_vector
from sqlalchemy import Engine, create_engine, event, text

from .config import settings

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


@lru_cache(maxsize=4)
def engine(url: str | None = None) -> Engine:
    eng = create_engine(url or settings().database_url, pool_pre_ping=True, future=True)

    @event.listens_for(eng, "connect")
    def _on_connect(dbapi_conn, _):  # type: ignore[no-untyped-def]
        try:
            register_vector(dbapi_conn)
        except Exception:  # extension not created yet (first init-db)
            pass

    return eng


def init_db(url: str | None = None) -> None:
    """Apply db/schema.sql to an empty database (idempotent check on the sources table)."""
    eng = engine(url)
    with eng.begin() as conn:
        exists = conn.execute(text("SELECT to_regclass('public.sources')")).scalar()
        if exists:
            return
        conn.exec_driver_sql(SCHEMA.read_text(encoding="utf-8"))
    engine.cache_clear()   # reconnect so the vector type gets registered
