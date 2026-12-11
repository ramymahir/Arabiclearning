"""Agent 2 - Daily football digest, structured as input for a motion-graphic template."""
from __future__ import annotations

import csv
import logging
import re

from .models import Cluster
from .pipeline import RunContext, build_clusters, snippets, write_json
from .render import sports_markdown
from .textnorm import normalize

log = logging.getLogger(__name__)

SCORE_RE = re.compile(r"(?<![\d/.])(\d{1,2})\s*[-–:]\s*(\d{1,2})(?![\d/.%])")
AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
DURATIONS = {"intro": 4, "match_result": 9, "transfer": 7, "preview": 7, "story": 7, "stat": 6, "outro": 4}
TEXT_LIMITS = {"headline_ar": 45, "kicker_ar": 25, "analysis_ar": 200}


def relevance(c: Cluster, keywords: dict[str, float]) -> float:
    text = f" {normalize(' '.join(a.title + ' ' + a.summary for a in c.articles))} "
    return max((w for k, w in keywords.items() if f" {normalize(k)} " in text), default=0.0)


def score_hint(c: Cluster) -> str | None:
    for a in c.articles:
        m = SCORE_RE.search((a.title + " " + a.summary).translate(AR_DIGITS))
        if m and int(m.group(1)) <= 15 and int(m.group(2)) <= 15:
            return f"{m.group(1)}-{m.group(2)}"
    return None


def run_sports(ctx: RunContext) -> dict:
    ranked, _ = build_clusters(ctx, "sports")
    scfg = ctx.scoring["sports"]
    pw = scfg["priority_weights"]
    max_outlets = max((len(c.outlets) for c in ranked), default=1)
    for c in ranked:
        rel = relevance(c, scfg["relevance_keywords"])
        cov = len(c.outlets) / max_outlets
        c.extra.update(relevance=round(rel, 2), coverage=round(cov, 2), score_hint=score_hint(c),
                       priority=round(100 * (pw["credibility"] * c.score / 100 + pw["relevance"] * rel
                                             + pw["coverage"] * cov), 1))
    ranked.sort(key=lambda c: c.extra["priority"], reverse=True)
    top = [c for c in ranked if c.label != "unverified" or c.extra["relevance"] >= 0.9][: scfg["top_n"]]

    script = ctx.editor.write_sports_digest([
        {"id": c.id, "credibility_label": c.label, "relevance": c.extra["relevance"],
         "score_in_text": c.extra["score_hint"], "sources": snippets(c, 4)} for c in top
    ], ctx.date) if top else None

    digest = assemble_digest(ctx, top, script)
    out = ctx.out_dir / ctx.date / "sports"
    write_json(out / "digest.json", digest)
    write_csv(out / "digest.csv", digest)
    write_json(out / "clusters_audit.json", [c.to_dict() for c in ranked])
    (out / "digest.md").write_text(sports_markdown(digest), encoding="utf-8")
    log.info("sports: %d segments -> %s", len(digest["segments"]), out)
    return digest


def _clip(s: str, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def assemble_digest(ctx: RunContext, top: list[Cluster], script: dict | None) -> dict:
    by_id = {s["story_id"]: s for s in (script or {}).get("segments", [])}
    segments = [{"order": 0, "type": "intro", "duration_sec": DURATIONS["intro"],
                 "headline_ar": (script or {}).get("title_ar") or "حصاد الكرة السودانية",
                 "headline_en": (script or {}).get("title_en") or "Sudan Football Daily",
                 "voiceover_ar": (script or {}).get("intro_voiceover_ar", ""), "date": ctx.date}]
    for i, c in enumerate(top, 1):
        s = by_id.get(c.id, {})
        rep = c.representative
        seg_type = s.get("type") or ("match_result" if c.extra["score_hint"] else "story")
        seg = {
            "order": i,
            "story_id": c.id,
            "type": seg_type,
            "duration_sec": DURATIONS.get(seg_type, 7),
            "headline_ar": _clip(s.get("headline_ar") or rep.title, TEXT_LIMITS["headline_ar"]),
            "headline_en": s.get("headline_en", ""),
            "kicker_ar": _clip(s.get("kicker_ar", ""), TEXT_LIMITS["kicker_ar"]),
            "bullets_ar": [_clip(b, 70) for b in s.get("bullets_ar", [])[:2]],
            "analysis_ar": _clip(s.get("analysis_ar") or rep.summary, TEXT_LIMITS["analysis_ar"]),
            "analysis_en": s.get("analysis_en", ""),
            "voiceover_ar": s.get("voiceover_ar", ""),
            "scorecard": s.get("scorecard"),
            "score_hint": c.extra["score_hint"],
            "stat_callouts": s.get("stat_callouts", [])[:3],
            "mood": s.get("mood", "neutral"),
            "visual_tags": s.get("visual_tags", []),
            "credibility": {"score": round(c.score, 1), "label": c.label, "n_outlets": len(c.outlets)},
            "priority": c.extra["priority"],
            "sources": [a.source_name for a in c.outlets.values()],
            "source_urls": [a.url for a in c.outlets.values()],
        }
        segments.append(seg)
    segments.append({"order": len(segments), "type": "outro", "duration_sec": DURATIONS["outro"],
                     "headline_ar": "تابعونا غداً", "headline_en": "See you tomorrow",
                     "voiceover_ar": (script or {}).get("outro_voiceover_ar", "")})
    return {
        "date": ctx.date,
        "generated_at": ctx.now.isoformat(),
        "editor": "claude" if script else "deterministic",
        "total_duration_sec": sum(s["duration_sec"] for s in segments),
        "format": {"aspect": ["16:9", "9:16"], "rtl": True, "fps": 30},
        "segments": segments,
        "stats": ctx.stats.get("sports", {}),
        "llm_usage": ctx.editor.usage,
    }


CSV_FIELDS = ["order", "type", "duration_sec", "headline_ar", "headline_en", "kicker_ar", "bullet1_ar",
              "bullet2_ar", "analysis_ar", "voiceover_ar", "home", "away", "home_score", "away_score",
              "competition", "stat1_label", "stat1_value", "stat2_label", "stat2_value", "mood",
              "visual_tags", "credibility_label", "sources"]


def write_csv(path, digest: dict) -> None:
    """Flat one-row-per-segment table for After Effects / Premiere data-driven templates."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for s in digest["segments"]:
            sc = s.get("scorecard") or {}
            stats = s.get("stat_callouts") or []
            bullets = s.get("bullets_ar") or []
            w.writerow({
                "order": s["order"], "type": s["type"], "duration_sec": s["duration_sec"],
                "headline_ar": s.get("headline_ar", ""), "headline_en": s.get("headline_en", ""),
                "kicker_ar": s.get("kicker_ar", ""),
                "bullet1_ar": bullets[0] if bullets else "", "bullet2_ar": bullets[1] if len(bullets) > 1 else "",
                "analysis_ar": s.get("analysis_ar", ""), "voiceover_ar": s.get("voiceover_ar", ""),
                "home": sc.get("home", ""), "away": sc.get("away", ""),
                "home_score": sc.get("home_score", ""), "away_score": sc.get("away_score", ""),
                "competition": sc.get("competition", ""),
                "stat1_label": stats[0]["label_ar"] if stats else "", "stat1_value": stats[0]["value"] if stats else "",
                "stat2_label": stats[1]["label_ar"] if len(stats) > 1 else "",
                "stat2_value": stats[1]["value"] if len(stats) > 1 else "",
                "mood": s.get("mood", ""), "visual_tags": "|".join(s.get("visual_tags") or []),
                "credibility_label": (s.get("credibility") or {}).get("label", ""),
                "sources": "|".join(s.get("sources") or []),
            })
