"""Embeddings (spec: 768-dim, multilingual-e5-base, self-hosted).

EMBEDDING_PROVIDER=e5   -> sentence-transformers intfloat/multilingual-e5-base (production; needs
                           `pip install -r requirements-ml.txt`). Cross-lingual: AR and EN of the
                           same event land close together.
EMBEDDING_PROVIDER=hash -> deterministic character-trigram hashing (dev/CI only; same-language
                           lexical similarity; NOT tuned to the 0.88/0.78 thresholds).
Thresholds in scoring/weights.yaml are per provider and must be tuned on the labelled pairs."""
from __future__ import annotations

import hashlib
import math
from functools import lru_cache

from ..config import settings
from .normalize import normalize

DIM = 768


def embedding_input(title: str, body: str) -> str:
    return f"{title}\n{body[:500]}"          # spec §8.3: title + first 500 chars of body


@lru_cache(maxsize=1)
def _e5():  # type: ignore[no-untyped-def]
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer("intfloat/multilingual-e5-base")


def _hash_vec(text: str) -> list[float]:
    v = [0.0] * DIM
    s = normalize(text).replace(" ", "_")
    for i in range(max(0, len(s) - 2)):
        h = int.from_bytes(hashlib.blake2b(s[i:i + 3].encode(), digest_size=8).digest(), "little")
        v[h % DIM] += 1.0 if (h >> 32) & 1 else -1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed(texts: list[str], provider: str | None = None) -> list[list[float]]:
    provider = provider or settings().embedding_provider
    if provider == "hash":
        return [_hash_vec(t) for t in texts]
    model = _e5()
    vecs = model.encode([f"query: {t}" for t in texts], normalize_embeddings=True)
    return [list(map(float, v)) for v in vecs]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
