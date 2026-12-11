from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import Engine, create_engine


@lru_cache(maxsize=2)
def engine(url: str | None = None) -> Engine:
    return create_engine(url or os.environ.get("DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/sudan_news"),
                         pool_pre_ping=True, pool_size=10, max_overflow=10)
