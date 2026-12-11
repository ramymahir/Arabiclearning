"""End-to-end tests on fictional fixture feeds (no network, no API key needed)."""
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from sna.collect import Registry, collect
from sna.dedup import cluster_articles
from sna.llm import Editor
from sna.news import run_news
from sna.pipeline import RunContext, load_scoring
from sna.scoring import label_for
from sna.sports import run_sports, score_hint
from sna.textnorm import normalize, tokens

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "sources.test.yaml"
NOW = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)


def make_ctx(tmp_path, editor=None):
    return RunContext(registry=Registry(FIX), scoring=load_scoring(ROOT / "config" / "scoring.yaml"),
                      editor=editor or Editor(enabled=False), out_dir=tmp_path,
                      date=NOW.date().isoformat(), now=NOW)


def test_arabic_normalization():
    assert normalize("أَعْلَنَتْ الأمم المتحدة") == "اعلنت الامم المتحده"
    assert "فاشر" in tokens("وصول قافلة إلى الفاشر")


def test_collect_filters_window_language_and_topic():
    arts, status = collect(Registry(FIX), "news", now=NOW)
    titles = [a.title for a in arts]
    assert not any("فرنسا" in t for t in titles)            # intl item without Sudan keyword
    assert not any("خارج النافذة" in t for t in titles)      # older than 24h
    assert not any("الهلال" in t for t in titles)            # sports routed away from news
    # Google News item re-attributed to the real publisher, and exact duplicate dropped
    assert sum(1 for a in arts if a.source_id == "altaghyeer" and "قافلة" in a.title) == 1
    assert any(a.source_id == "web:sudanakhbar.com" for a in arts)
    assert status["reuters"].startswith("ok")


def test_clustering_merges_same_story_across_outlets():
    arts, _ = collect(Registry(FIX), "news", now=NOW)
    clusters = cluster_articles(arts, threshold=0.30)
    convoy = max(clusters, key=lambda c: len(c.outlets))
    assert {"sudantribune_ar", "altaghyeer", "alrakoba", "aljazeera_ar"} <= set(convoy.outlets)
    fuel = [c for c in clusters if any("الوقود" in a.title for a in c.articles)]
    assert len(fuel) == 1 and len(fuel[0].outlets) == 3


def test_news_ranking_and_labels(tmp_path):
    r = run_news(make_ctx(tmp_path))
    top = r["headlines"][0]
    assert "الفاشر" in top["headline_ar"]
    assert top["credibility"]["label"] == "verified"
    assert top["credibility"]["breakdown"]["S_intl"] == 0.8      # Al Jazeera, not yet linked to Reuters
    labels = [h["credibility"]["label"] for h in r["headlines"]]
    assert labels == sorted(labels, key=["unverified", "developing", "corroborated", "verified"].index, reverse=True)
    assert any("استقالة" in w["title"] for w in r["watchlist_unverified"])   # rumour never a headline
    assert (tmp_path / "2026-12-11" / "news" / "headlines.md").exists()


def test_single_outlet_never_corroborated():
    labels = {"verified": 75, "corroborated": 55, "developing": 40,
              "min_outlets": {"verified": 3, "corroborated": 2}}
    assert label_for(90, labels, n_outlets=1) == "developing"
    assert label_for(90, labels, n_outlets=3) == "verified"


class FakeEditor(Editor):
    """Simulates Claude responses to exercise the LLM code paths offline."""
    def __init__(self):
        super().__init__(enabled=False)
        self.enabled = True

    def link_crosslingual(self, clusters, candidates):
        convoy = next(c for c in clusters if "الفاشر" in c["title"])
        return [(candidates[0]["id"], convoy["id"])]

    def write_headlines(self, stories):
        return {s["id"]: {"id": s["id"], "headline_ar": "عنوان " + s["id"], "headline_en": "Headline",
                          "summary_ar": "ملخص", "summary_en": "Summary", "discrepancies": ["38 vs 40 trucks"],
                          "category": "humanitarian"} for s in stories}

    def write_sports_digest(self, stories, date):
        return {"title_ar": "حصاد اليوم", "title_en": "Today", "intro_voiceover_ar": "مرحبا",
                "outro_voiceover_ar": "الى اللقاء", "segments": [{
                    "story_id": stories[0]["id"], "type": "match_result", "headline_ar": "الهلال يكسب القمة",
                    "headline_en": "Hilal win derby", "kicker_ar": "الدوري السوداني",
                    "bullets_ar": ["هدفان مقابل هدف"], "analysis_ar": "فوز يمنح الهلال الصدارة",
                    "analysis_en": "Win puts Hilal top", "voiceover_ar": "فاز الهلال",
                    "scorecard": {"home": "الهلال", "away": "المريخ", "home_score": 2, "away_score": 1,
                                  "competition": "الدوري السوداني"},
                    "stat_callouts": [], "mood": "celebration", "visual_tags": ["club:al-hilal"]}]}


def test_llm_path_links_reuters_and_uses_editorial_text(tmp_path):
    r = run_news(make_ctx(tmp_path, FakeEditor()))
    top = r["headlines"][0]
    assert r["editor"] == "claude"
    assert "Reuters" in top["credibility"]["international"]
    assert top["credibility"]["breakdown"]["S_intl"] == 1.0
    assert top["discrepancies"] == ["38 vs 40 trucks"]


def test_sports_digest_outputs(tmp_path):
    d = run_sports(make_ctx(tmp_path, FakeEditor()))
    types = [s["type"] for s in d["segments"]]
    assert types[0] == "intro" and types[-1] == "outro"
    seg = d["segments"][1]
    assert seg["scorecard"]["home_score"] == 2 and seg["score_hint"] == "2-1"
    assert len(seg["headline_ar"]) <= 45
    assert not any("السلة" in s.get("headline_ar", "") for s in d["segments"])   # football only
    assert d["stats"]["sources"]["alnilin"].startswith("error")                    # failure isolated
    rows = list(csv.DictReader(open(tmp_path / "2026-12-11" / "sports" / "digest.csv", encoding="utf-8-sig")))
    assert rows[1]["home"] == "الهلال" and rows[1]["mood"] == "celebration"
    json.loads((tmp_path / "2026-12-11" / "sports" / "digest.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text,expected", [("الهلال يفوز 2-1", "2-1"), ("نتيجة ٣ - ٠", "3-0"),
                                           ("زيادة 20%", None), ("بتاريخ 11/12", None)])
def test_score_hint(text, expected):
    class A: title, summary = text, ""
    class C: articles = [A]
    assert score_hint(C) == expected
