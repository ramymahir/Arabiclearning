"""Agent 1 - Sudan daily headlines ranked by credibility."""
from __future__ import annotations

import logging

from .pipeline import RunContext, build_clusters, snippets, write_json
from .render import news_markdown
from .scoring import LABEL_AR, LABEL_ORDER

log = logging.getLogger(__name__)


def run_news(ctx: RunContext) -> dict:
    ranked, _ = build_clusters(ctx, "news")
    hcfg = ctx.scoring["headlines"]
    min_idx = LABEL_ORDER.index(hcfg["min_label"])
    eligible = [c for c in ranked if LABEL_ORDER.index(c.label) >= min_idx]
    top = eligible[: hcfg["top_n"]]
    watch = [c for c in ranked if c not in top and c.label == "unverified" and len(c.articles) >= 1][:10]

    edited = ctx.editor.write_headlines([
        {"id": c.id, "credibility_label": c.label, "score": round(c.score), "sources": snippets(c)}
        for c in top
    ]) if top else None

    headlines = []
    for rank, c in enumerate(top, 1):
        e = (edited or {}).get(c.id, {})
        rep = c.representative
        headlines.append({
            "rank": rank,
            "id": c.id,
            "headline_ar": e.get("headline_ar") or rep.title,
            "headline_en": e.get("headline_en") or next((a.title for a in c.articles if a.lang == "en"), ""),
            "summary_ar": e.get("summary_ar") or rep.summary[:300],
            "summary_en": e.get("summary_en", ""),
            "category": e.get("category", "other"),
            "discrepancies": e.get("discrepancies", []),
            "credibility": {
                "score": round(c.score, 1), "label": c.label, "label_ar": LABEL_AR[c.label],
                "n_outlets": len(c.outlets),
                "international": sorted({a.source_name for a in c.articles if a.is_intl}),
                "first_reported_by": c.first.source_name,
                "first_reported_at": c.first.published.isoformat(),
                "breakdown": {k: round(v, 2) for k, v in c.breakdown.items()},
            },
            "sources": [{"outlet": a.source_name, "url": a.url, "title": a.title}
                        for a in c.outlets.values()],
        })

    result = {
        "date": ctx.date,
        "generated_at": ctx.now.isoformat(),
        "window_hours": ctx.hours,
        "editor": "claude" if edited else "deterministic",
        "headlines": headlines,
        "watchlist_unverified": [
            {"title": c.representative.title, "outlet": c.first.source_name, "url": c.first.url,
             "score": round(c.score, 1)} for c in watch],
        "stats": ctx.stats.get("news", {}),
        "llm_usage": ctx.editor.usage,
    }
    out = ctx.out_dir / ctx.date / "news"
    write_json(out / "headlines.json", result)
    write_json(out / "clusters_audit.json", [c.to_dict() for c in ranked])
    (out / "headlines.md").write_text(news_markdown(result), encoding="utf-8")
    log.info("news: %d headlines -> %s", len(headlines), out)
    return result
