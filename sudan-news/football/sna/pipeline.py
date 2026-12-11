"""Shared steps: collect -> cluster -> cross-lingual link -> score -> rank."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from .collect import Registry, collect
from .dedup import cluster_articles, merge_clusters
from .llm import Editor
from .models import Article, Cluster
from .scoring import rank_clusters, score_cluster

log = logging.getLogger(__name__)


@dataclass
class RunContext:
    registry: Registry
    scoring: dict
    editor: Editor
    out_dir: Path
    date: str
    now: datetime
    hours: int = 24
    stats: dict = field(default_factory=dict)


def load_scoring(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def build_clusters(ctx: RunContext, category: str) -> tuple[list[Cluster], list[Article]]:
    articles, status = collect(ctx.registry, category, hours=ctx.hours, now=ctx.now)
    log.info("[%s] %d articles after exact dedupe", category, len(articles))
    ccfg = ctx.scoring["clustering"]
    clusters = cluster_articles(articles, ccfg["similarity_threshold"], ccfg["max_time_gap_hours"])
    n_lexical = len(clusters)

    # Cross-language: link English-only clusters into Arabic clusters (LLM, optional).
    ar = [c for c in clusters if any(a.lang == "ar" for a in c.articles)]
    en_only = [c for c in clusters if all(a.lang == "en" for a in c.articles)]
    if ctx.editor.enabled and ar and en_only:
        ar_sorted = sorted(ar, key=lambda c: len(c.outlets), reverse=True)[:150]
        pairs = ctx.editor.link_crosslingual(
            [{"id": c.id, "title": c.representative.title} for c in ar_sorted],
            [{"id": c.id, "title": c.representative.title, "summary": c.representative.summary[:200]}
             for c in en_only[:150]],
        )
        clusters = merge_clusters(clusters, [(child, parent) for child, parent in pairs])

    for c in clusters:
        score_cluster(c, ctx.scoring)
    ranked = rank_clusters(clusters)
    ctx.stats[category] = {
        "sources": status, "articles": len(articles), "clusters_lexical": n_lexical,
        "clusters_final": len(ranked), "duplicates_removed": len(articles) - len(ranked),
    }
    return ranked, articles


def snippets(c: Cluster, max_outlets: int = 6) -> list[dict]:
    """Compact per-outlet evidence for the LLM, most reliable first."""
    arts = sorted(c.outlets.values(), key=lambda a: a.reliability, reverse=True)[:max_outlets]
    return [{"outlet": a.source_name, "tier": a.tier, "lang": a.lang, "title": a.title,
             "snippet": a.summary[:400], "published": a.published.isoformat()} for a in arts]


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
