from datetime import datetime, timedelta, timezone

import pytest

from pipeline.scoring import criteria as C
from pipeline.scoring import rules

T0 = datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)


def all_parts(indep=3, tiers=("A",), attr=1.0, lang=1.0, times=None):
    times = times if times is not None else [T0, T0 + timedelta(hours=1)]
    return [C.corroboration(indep), C.source_reliability(list(tiers)),
            C.time_consistency([C.ReportTime(t) for t in times]),
            C.rubric("attribution", attr, "x"), C.rubric("language", lang, "y")]


@pytest.mark.parametrize("n,expected", [(0, 0.25), (1, 0.25), (2, 0.5), (3, 0.75), (4, 1.0), (9, 1.0)])
def test_corroboration_map(n, expected):
    assert C.corroboration(n).sub_score == expected
    assert C.corroboration(n).weight == 25


def test_source_reliability_best_tier_and_unknown():
    assert C.source_reliability(["C", "B"]).sub_score == 0.7
    assert C.source_reliability(["C", "A"]).sub_score == 1.0
    assert C.source_reliability([None]).sub_score == 0.2
    assert C.source_reliability(["B"]).reason == "أفضل مصدر من الفئة ب"


def test_time_consistency():
    assert C.time_consistency([C.ReportTime(T0), C.ReportTime(T0 + timedelta(hours=3))]).sub_score == 1.0
    assert C.time_consistency([C.ReportTime(T0), C.ReportTime(None)]).sub_score == 0.5
    assert C.time_consistency([]).sub_score == 0.5
    assert C.time_consistency([C.ReportTime(T0), C.ReportTime(T0 + timedelta(hours=25))]).sub_score == 0.0


def test_rubric_validation():
    with pytest.raises(ValueError):
        C.rubric("media", 1, "x")
    with pytest.raises(ValueError):
        C.rubric("language", 0.7, "x")
    assert len(C.rubric("language", 0.5, "ر" * 300).reason) == 200


def test_renormalized_over_active_weights():
    r = C.aggregate(all_parts(indep=4), independent=4)
    assert r.score == 100.0 and r.label == "well_corroborated"
    assert sum(p.weight for p in r.breakdown) == 75          # v1 active weights


def test_formula_exact_value():
    # (25*0.75 + 20*0.7 + 10*1 + 10*0.5 + 10*1) / 75 * 100 = 57.75 / 75 * 100 = 77.0
    r = C.aggregate(all_parts(indep=3, tiers=("B",), attr=0.5), independent=3)
    assert r.score == pytest.approx(77.0, abs=0.01)
    assert r.label == "likely_reliable"


def test_single_source_cap_59():
    r = C.aggregate(all_parts(indep=1), independent=1)
    assert r.score == 59 and r.capped and r.label == "unverified"
    low = C.aggregate(all_parts(indep=1, tiers=("C",), attr=0, lang=0, times=[None]), independent=1)
    assert not low.capped and low.label == "doubtful"


def test_missing_active_criterion_raises():
    with pytest.raises(ValueError):
        C.aggregate(all_parts()[:3], independent=3)


def test_high_impact_review_only_when_queue_enabled():
    parts = all_parts(indep=4)
    assert not C.aggregate(parts, 4, is_high_impact=True).needs_review
    assert C.aggregate(parts, 4, is_high_impact=True, review_queue_enabled=True).needs_review


@pytest.mark.parametrize("score,label", [(80, "well_corroborated"), (79.99, "likely_reliable"), (60, "likely_reliable"),
                                         (59, "unverified"), (40, "unverified"), (39.9, "doubtful")])
def test_label_thresholds(score, label):
    assert C.label_for(score) == label
    assert C.label_for(score, debunked=True) == "debunked"


def test_rank_formula():
    assert C.rank_value(5, 100, 0) == pytest.approx(1.0)
    assert C.rank_value(10, 100, 0) == pytest.approx(1.0)              # breadth saturates at 5
    assert C.rank_value(1, 50, 12) == pytest.approx(0.08 + 0.2 + 0.2 * 0.367879, abs=1e-4)
    half = C.rank_value(0, 0, 8.32) / C.rank_value(0, 0, 0)
    assert half == pytest.approx(0.5, abs=0.01)                         # recency halves ~every 8.3 h


def test_rule_fallbacks():
    assert rules.attribution_score(["قال المتحدث باسم الجيش في بيان"])[0] == 1.0
    assert rules.attribution_score(["أفادت مصادر مطلعة"])[0] == 0.5
    assert rules.attribution_score(["وصول قافلة"])[0] == 0.0
    assert rules.language_score(["عاجل: صادم"])[0] == 0.5
    assert rules.language_score(["هؤلاء خونة وعملاء"])[0] == 0.0
    assert rules.language_score(["وصلت القافلة"])[0] == 1.0
