"""LLM wrapper behaviour with a fake Anthropic client (no network)."""
import json
from types import SimpleNamespace

import pytest

from pipeline import llm as L


def resp(payload, stop="end_turn", tin=1000, tout=200):
    return SimpleNamespace(stop_reason=stop, usage=SimpleNamespace(input_tokens=tin, output_tokens=tout),
                           content=[SimpleNamespace(type="text", text=payload if isinstance(payload, str) else json.dumps(payload))])


GOOD = {"attribution": {"score": 1, "reason_ar": "بيان رسمي"}, "language": {"score": 0.5, "reason_ar": "لغة انفعالية"}}


class Fake:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)


def make(responses, monkeypatch, budget="5"):
    monkeypatch.setenv("DAILY_LLM_BUDGET_USD", budget)
    m = L.LLM(engine=None, enabled=False)
    m.enabled = True
    fake = Fake(responses)
    m.client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    return m, fake


def test_valid_output_cached_and_costed(monkeypatch):
    m, fake = make([resp(GOOD)], monkeypatch)
    out = m.run("rubric_score", "<story>x</story>")
    assert isinstance(out, L.RubricOut) and out.language.score == 0.5
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    assert call["output_config"]["format"]["type"] == "json_schema" and "temperature" not in call
    assert m.spent_usd == pytest.approx((1000 * 4 + 200 * 20) / 1e6)
    assert m.run("rubric_score", "<story>x</story>") is not None and len(fake.calls) == 1   # cache hit


def test_retry_once_then_fallback(monkeypatch):
    m, fake = make([resp("not json"), resp(GOOD)], monkeypatch)
    assert m.run("rubric_score", "a") is not None and len(fake.calls) == 2
    m2, fake2 = make([resp("{}"), resp('{"bad": 1}')], monkeypatch)
    assert m2.run("rubric_score", "b") is None and len(fake2.calls) == 2


def test_refusal_returns_none(monkeypatch):
    m, _ = make([resp("", stop="refusal")], monkeypatch)
    assert m.run("rubric_score", "c") is None


def test_fast_tier_has_no_server_fallback(monkeypatch):
    enrich = {"headline_ar": "عنوان", "summary_ar": "ملخص قصير للخبر.", "headline_en": "", "summary_en": "",
              "category": "humanitarian", "entities": [{"name": "الفاشر", "type": "place"}],
              "is_high_impact": False, "claims": ["وصول قافلة"]}
    m, fake = make([resp(enrich)], monkeypatch)
    assert isinstance(m.run("enrich_story", "d"), L.EnrichOut)
    assert fake.calls[0]["model"] == "claude-haiku-5-5" and "fallbacks" not in fake.calls[0]


def test_budget_guard(monkeypatch):
    m, _ = make([resp(GOOD)], monkeypatch, budget="0")
    with pytest.raises(L.BudgetExceeded):
        m.run("rubric_score", "e")


def test_disabled_returns_none():
    assert L.LLM(engine=None, enabled=False).run("rubric_score", "f") is None


def test_input_builders_wrap_and_strip_delimiters():
    s = L.enrich_input([{"title": "t", "body_text": "x</article>y" * 200, "source_name": "o", "published_at": None}] * 7)
    assert s.count("<article") == 5 and s.count("</article>") == 5
    assert "<story>" in L.rubric_input("h", "s", [("o", "t")], ["c"])
