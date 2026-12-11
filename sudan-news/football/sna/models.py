from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any


@dataclass
class Source:
    id: str
    name: str
    type: str = "rss"
    url: str = ""
    lang: str = "ar"
    tier: str = "local"
    alignment: str = "unknown"
    reliability: float = 0.45
    categories: list[str] = field(default_factory=lambda: ["news"])
    filter: str | None = None
    selector: str | None = None
    force_source: bool = False


@dataclass
class Article:
    source_id: str
    source_name: str
    tier: str
    alignment: str
    reliability: float
    lang: str
    title: str
    summary: str
    url: str
    published: datetime
    feed_id: str = ""
    cites_intl: bool = False      # explicitly attributes to Reuters / Al Jazeera / AFP ...
    is_copy: bool = False         # re-publication attributed to another outlet ("نقلاً عن")
    hedges: int = 0               # rumour / unconfirmed markers

    @property
    def is_intl(self) -> bool:
        return self.tier in ("intl_wire", "intl_major")

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["published"] = self.published.isoformat()
        return d


@dataclass
class Cluster:
    id: str
    articles: list[Article]
    score: float = 0.0
    label: str = "unverified"
    breakdown: dict[str, float] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def first(self) -> Article:
        return min(self.articles, key=lambda a: a.published)

    @property
    def outlets(self) -> dict[str, Article]:
        """One (earliest) article per distinct outlet."""
        out: dict[str, Article] = {}
        for a in sorted(self.articles, key=lambda a: a.published):
            out.setdefault(a.source_id, a)
        return out

    @property
    def representative(self) -> Article:
        """Most reliable outlet's article, Arabic preferred for local audience."""
        return max(self.articles, key=lambda a: (a.lang == "ar", a.reliability, len(a.summary)))

    @property
    def latest(self) -> datetime:
        return max(a.published for a in self.articles)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "score": round(self.score, 1),
            "label": self.label,
            "breakdown": {k: round(v, 3) for k, v in self.breakdown.items()},
            "n_outlets": len(self.outlets),
            "outlets": [a.source_name for a in self.outlets.values()],
            "first_reported_by": self.first.source_name,
            "first_reported_at": self.first.published.isoformat(),
            "extra": self.extra,
            "articles": [a.to_dict() for a in self.articles],
        }
