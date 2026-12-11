"""Transparent credibility score for each story cluster.

    score = 100 * ( w_corr*S_corr + w_intl*S_intl + w_orig*S_orig + w_rel*S_rel + w_div*S_div )
            - 100 * penalty                                   (clamped to 0..100)

    S_corr = min(1, ln(1+n_eff) / ln(1+saturation))      n_eff = independent outlets (copies count 0.5)
    S_intl = 1.0 wire (Reuters/AP/AFP) | 0.8 major intl (Al Jazeera, BBC...) | 0.5 local cites intl | 0
    S_orig = reliability(first reporter) * (0.7 if first report is a re-publication else 1.0)
    S_rel  = mean reliability of distinct outlets
    S_div  = 1.0 opposing camps both report it, or >=2 outlets incl. neutral/intl
             0.6 >=2 outlets, all 'unknown' alignment
             0.5 single neutral/intl outlet
             0.3 only one partisan camp (echo chamber)
    penalty = min(hedge_max, hedge_term * hedging markers) + copy_only (if every item is a copy)

Labels: verified >= 75 and >= 3 outlets; corroborated >= 55 and >= 2 outlets; developing >= 40.
"""
from __future__ import annotations

import math

from .models import Cluster

NEUTRAL = {"independent", "intl"}
CAMPS = {"gov", "rsf"}


def score_cluster(c: Cluster, cfg: dict) -> Cluster:
    w = cfg["weights"]
    outlets = c.outlets
    arts = list(outlets.values())

    n_eff = sum(0.5 if a.is_copy else 1.0 for a in arts)
    s_corr = min(1.0, math.log1p(n_eff) / math.log1p(cfg["corroboration_saturation"]))

    iv = cfg["international_values"]
    s_intl = 0.0
    for a in c.articles:
        if a.tier == "intl_wire":
            s_intl = max(s_intl, iv["intl_wire"])
        elif a.tier == "intl_major":
            s_intl = max(s_intl, iv["intl_major"])
        elif a.cites_intl:
            s_intl = max(s_intl, iv["cites_intl"])

    first = c.first
    s_orig = first.reliability * (0.7 if first.is_copy else 1.0)
    s_rel = sum(a.reliability for a in arts) / len(arts)

    aligns = {a.alignment for a in arts}
    if CAMPS <= aligns or (len(arts) >= 2 and aligns & NEUTRAL):
        s_div = 1.0
    elif len(arts) >= 2 and aligns == {"unknown"}:
        s_div = 0.6
    elif len(arts) == 1 and aligns & NEUTRAL:
        s_div = 0.5
    elif aligns & CAMPS and not aligns & NEUTRAL:
        s_div = 0.3
    else:
        s_div = 0.4

    p = cfg["penalties"]
    hedges = sum(a.hedges for a in arts)
    penalty = min(p["hedge_max"], p["hedge_term"] * hedges)
    if all(a.is_copy for a in arts):
        penalty += p["copy_only"]

    raw = (w["corroboration"] * s_corr + w["international"] * s_intl + w["originality"] * s_orig
           + w["reliability"] * s_rel + w["diversity"] * s_div)
    c.score = max(0.0, min(100.0, 100 * (raw - penalty)))
    c.breakdown = {"S_corr": s_corr, "S_intl": s_intl, "S_orig": s_orig, "S_rel": s_rel,
                   "S_div": s_div, "penalty": penalty, "n_eff": n_eff}
    c.label = label_for(c.score, cfg["labels"], n_outlets=len(arts))
    return c


def label_for(score: float, labels: dict, n_outlets: int = 99) -> str:
    need = labels.get("min_outlets", {})
    if score >= labels["verified"] and n_outlets >= need.get("verified", 1):
        return "verified"
    if score >= labels["corroborated"] and n_outlets >= need.get("corroborated", 1):
        return "corroborated"
    if score >= labels["developing"]:
        return "developing"
    return "unverified"


LABEL_ORDER = ["unverified", "developing", "corroborated", "verified"]
LABEL_AR = {"verified": "موثّق", "corroborated": "مؤكَّد من عدة مصادر",
            "developing": "قيد التطور", "unverified": "غير مؤكد"}


def rank_clusters(clusters: list[Cluster]) -> list[Cluster]:
    """Verification label first (multi-source beats a lone report), then score, coverage, recency."""
    return sorted(clusters, key=lambda c: (LABEL_ORDER.index(c.label), round(c.score, 1),
                                           len(c.outlets), c.latest), reverse=True)
