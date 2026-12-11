"""Credibility scoring engine (spec §8.4, FR-11, FR-13) and ranking (spec §8.5).

    score = 100 * sum(w_i * s_i) / sum(w_i over active criteria)
    then trust rules: independent_source_count == 1 -> min(score, 59)

    rank  = 0.4 * min(independent, 5)/5 + 0.4 * score/100 + 0.2 * exp(-hours_since_first_seen / 12)

Pure functions only (no I/O besides loading YAML) so the module can be unit-tested to >= 90%.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

DIR = Path(__file__).resolve().parent
LABEL_ORDER = ["debunked", "doubtful", "unverified", "likely_reliable", "well_corroborated"]


@lru_cache(maxsize=1)
def weights() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((DIR / "weights.yaml").read_text(encoding="utf-8"))
    return data


@lru_cache(maxsize=1)
def labels() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((DIR / "labels.yaml").read_text(encoding="utf-8"))
    return data


@dataclass(frozen=True)
class SubScore:
    criterion: str
    weight: float
    sub_score: float
    reason: str


@dataclass(frozen=True)
class ReportTime:
    """Earliest report of one independent group."""
    published_at: datetime | None


@dataclass
class ScoreResult:
    score: float
    label: str
    breakdown: list[SubScore] = field(default_factory=list)
    capped: bool = False
    needs_review: bool = False


# ---------------------------------------------------------------- criteria
def corroboration(independent: int) -> SubScore:
    cmap = {int(k): float(v) for k, v in weights()["corroboration_map"].items()}
    top = max(cmap)
    s = cmap[min(max(independent, 1), top)]
    return SubScore("corroboration", _w("corroboration"), s, f"{independent} مصدر مستقل")


def source_reliability(tiers: list[str | None]) -> SubScore:
    tmap: dict[str, float] = weights()["tier_map"]
    vals = [tmap[t] for t in tiers if t in tmap]
    s = max(vals) if vals else float(weights()["unknown_social"])
    best = next((t for t in ("A", "B", "C") if t in tiers), None)
    tier_ar = {"A": "أ", "B": "ب", "C": "ج"}
    reason = f"أفضل مصدر من الفئة {tier_ar[best]}" if best else "مصادر غير معروفة"
    return SubScore("source_reliability", _w("source_reliability"), s, reason)


def time_consistency(first_reports: list[ReportTime]) -> SubScore:
    known = [r.published_at for r in first_reports if r.published_at is not None]
    if not first_reports or len(known) < len(first_reports):
        return SubScore("time", _w("time"), 0.5, "توقيت النشر غير متوفر لبعض المصادر")
    spread_h = (max(known) - min(known)).total_seconds() / 3600
    if spread_h > float(weights()["time_conflict_hours"]):
        return SubScore("time", _w("time"), 0.0, f"فارق {spread_h:.0f} ساعة بين أوائل التقارير")
    return SubScore("time", _w("time"), 1.0, "توقيت التقارير متسق")


def rubric(criterion: str, score: float, reason: str) -> SubScore:
    """attribution / language from the LLM rubric (or rule fallback); scores in {0, 0.5, 1}."""
    if criterion not in ("attribution", "language"):
        raise ValueError(criterion)
    if score not in (0, 0.5, 1):
        raise ValueError(f"rubric score must be 0, 0.5 or 1, got {score}")
    return SubScore(criterion, _w(criterion), float(score), reason[:200])


def _w(criterion: str) -> float:
    return float(weights()["criteria"][criterion]["weight"])


def active_criteria() -> list[str]:
    return [k for k, v in weights()["criteria"].items() if v["active"]]


# ---------------------------------------------------------------- aggregate
def label_for(score: float, debunked: bool = False) -> str:
    if debunked:
        return "debunked"
    for name, minimum in sorted(labels()["thresholds"].items(), key=lambda kv: -kv[1]):
        if score >= minimum:
            return str(name)
    return "doubtful"


def aggregate(parts: list[SubScore], independent: int, is_high_impact: bool = False,
              review_queue_enabled: bool = False) -> ScoreResult:
    active = set(active_criteria())
    used = [p for p in parts if p.criterion in active]
    missing = active - {p.criterion for p in used}
    if missing:
        raise ValueError(f"missing active criteria: {sorted(missing)}")
    total_w = sum(p.weight for p in used)
    score = 100.0 * sum(p.weight * p.sub_score for p in used) / total_w
    trust = weights()["trust"]
    capped = False
    if independent <= 1 and score > trust["single_source_cap"]:
        score, capped = float(trust["single_source_cap"]), True
    needs_review = review_queue_enabled and is_high_impact and score >= trust["high_impact_review_min"]
    score = round(score, 2)
    return ScoreResult(score=score, label=label_for(score), breakdown=used, capped=capped,
                       needs_review=needs_review)


def rank_value(independent: int, score: float, hours_since_first_seen: float) -> float:
    r = weights()["ranking"]
    breadth = min(independent, r["sources_saturation"]) / r["sources_saturation"]
    recency = math.exp(-max(hours_since_first_seen, 0.0) / r["recency_tau_hours"])
    return float(r["w_sources"] * breadth + r["w_score"] * score / 100 + r["w_recency"] * recency)
