"""Small key-value store: Redis when REDIS_URL is set, else a JSON file (local dev / tests).
Holds collector state (ETags), enrichment bookkeeping and the LLM response cache."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from .config import settings

_lock = threading.Lock()


class KV:
    def __init__(self, namespace: str = "sn") -> None:
        self.ns = namespace
        s = settings()
        self._redis = None
        if s.redis_url:
            import redis
            self._redis = redis.Redis.from_url(s.redis_url, decode_responses=True)
        self._path = Path(s.cache_dir) / f"{namespace}.json"

    def _load(self) -> dict[str, Any]:
        if self._path.exists():
            return json.loads(self._path.read_text(encoding="utf-8"))
        return {}

    def get(self, key: str) -> Any:
        if self._redis is not None:
            v = self._redis.get(f"{self.ns}:{key}")
            return json.loads(v) if v else None
        with _lock:
            return self._load().get(key)

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        if self._redis is not None:
            self._redis.set(f"{self.ns}:{key}", json.dumps(value, ensure_ascii=False), ex=ttl)
            return
        with _lock:
            data = self._load()
            data[key] = value
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
