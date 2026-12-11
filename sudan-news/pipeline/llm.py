"""LLM tasks (spec §9): versioned prompts in prompts/, strict JSON schemas in schemas/, outputs
validated with Pydantic, one retry, then a rule-based fallback. Budget guard (DAILY_LLM_BUDGET_USD)
is checked before every call; tokens and cost are logged to pipeline_runs.

Note: the spec's "temperature 0-0.2" cannot be applied: current Claude models reject sampling
parameters. Determinism comes from the strict schema, the prompt rules and the response cache.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Engine, text

from .cache import KV
from .config import settings

log = logging.getLogger(__name__)
DIR = Path(__file__).resolve().parent

# USD per million tokens (input, output). Update with provider pricing.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
FALLBACK_CAPABLE = {"claude-opus-5-5", "claude-sonnet-5-5"}
TASKS = {
    "enrich_story": {"version": "v1", "tier": "fast", "max_tokens": 4000},
    "rubric_score": {"version": "v1", "tier": "strong", "max_tokens": 2000},
}

Category = Literal["politics", "security", "humanitarian", "economy", "health", "regions", "international", "other"]


class Entity(BaseModel):
    name: str
    type: Literal["place", "actor", "person", "organization", "other"]


class EnrichOut(BaseModel):
    headline_ar: str = Field(min_length=3)
    summary_ar: str = Field(min_length=10)
    headline_en: str = ""
    summary_en: str = ""
    category: Category
    entities: list[Entity]
    is_high_impact: bool
    claims: list[str]


class RubricItem(BaseModel):
    score: Literal[0, 0.5, 1]
    reason_ar: str


class RubricOut(BaseModel):
    attribution: RubricItem
    language: RubricItem


MODELS: dict[str, type[BaseModel]] = {"enrich_story": EnrichOut, "rubric_score": RubricOut}


class BudgetExceeded(Exception):
    pass


def _schema(task: str) -> dict[str, Any]:
    s = json.loads((DIR / "schemas" / f"{task}.{TASKS[task]['version']}.json").read_text(encoding="utf-8"))
    return {k: v for k, v in s.items() if k not in ("$id", "description")}


def _prompt(task: str) -> str:
    return (DIR / "prompts" / f"{task}.{TASKS[task]['version']}.md").read_text(encoding="utf-8")


class LLM:
    def __init__(self, engine: Engine | None = None, enabled: bool | None = None, run_type: str = "daily"):
        s = settings()
        self.enabled = s.llm_enabled if enabled is None else enabled
        self.engine = engine
        self.run_type = run_type
        self.client = anthropic.Anthropic() if self.enabled else None
        self.cache = KV("llm")
        self.spent_usd = 0.0
        self.calls = 0

    # -------------------------------------------------------------- budget
    def spent_today(self) -> float:
        if self.engine is None:
            return self.spent_usd
        with self.engine.connect() as c:
            v = c.execute(text("SELECT COALESCE(SUM(cost_usd),0) FROM pipeline_runs "
                               "WHERE step LIKE 'llm:%' AND started_at >= date_trunc('day', now())")).scalar()
        return float(v or 0)

    def _log(self, task: str, model: str, tokens: int, cost: float, status: str, error: str | None, started: datetime) -> None:
        self.spent_usd += cost
        if self.engine is None:
            return
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO pipeline_runs (run_type, step, started_at, finished_at, status, items, error, llm_tokens, cost_usd) "
                           "VALUES (:rt, :step, :st, now(), :status, 1, :err, :tok, :cost)"),
                      {"rt": self.run_type, "step": f"llm:{task}:{model}", "st": started, "status": status,
                       "err": error, "tok": tokens, "cost": cost})

    # -------------------------------------------------------------- call
    def run(self, task: str, user_content: str) -> BaseModel | None:
        """Returns a validated model, or None -> caller uses the rule-based fallback."""
        if not self.enabled or self.client is None:
            return None
        meta = TASKS[task]
        key = hashlib.sha256(f"{task}|{meta['version']}|{user_content}".encode()).hexdigest()
        cached = self.cache.get(key)
        if cached:
            return MODELS[task].model_validate(cached)
        if self.spent_today() >= settings().daily_llm_budget_usd:
            log.warning("LLM daily budget reached; publishing with rule-only scores")
            raise BudgetExceeded()
        model = settings().llm_model_fast if meta["tier"] == "fast" else settings().llm_model_strong
        for attempt in (1, 2):
            started = datetime.now(timezone.utc)
            try:
                resp = self._create(model, task, user_content, meta["max_tokens"])
            except anthropic.AuthenticationError:
                log.warning("LLM: invalid credentials, disabling for this run")
                self.enabled = False
                return None
            except anthropic.RateLimitError:
                log.warning("LLM: rate limited after SDK retries")
                return None
            except anthropic.APIStatusError as e:
                log.warning("LLM API error %s: %s", e.status_code, e.message)
                self._log(task, model, 0, 0.0, "error", f"{e.status_code}", started)
                return None
            except anthropic.APIConnectionError as e:
                log.warning("LLM connection error: %s", e)
                return None
            except TypeError as e:   # no credential source resolved
                log.warning("LLM: %s", e)
                self.enabled = False
                return None
            pin, pout = PRICES.get(model, (4.0, 20.0))
            tokens = resp.usage.input_tokens + resp.usage.output_tokens
            cost = (resp.usage.input_tokens * pin + resp.usage.output_tokens * pout) / 1e6
            self.calls += 1
            if resp.stop_reason == "refusal":
                self._log(task, model, tokens, cost, "refusal", None, started)
                return None
            text_out = next((b.text for b in resp.content if b.type == "text"), "")
            try:
                out = MODELS[task].model_validate_json(text_out)
            except ValidationError as e:
                self._log(task, model, tokens, cost, "invalid", str(e)[:300], started)
                continue          # spec: retry once, then fall back
            self._log(task, model, tokens, cost, "ok", None, started)
            self.cache.set(key, out.model_dump(), ttl=7 * 24 * 3600)
            return out
        return None

    def _create(self, model: str, task: str, user_content: str, max_tokens: int):  # type: ignore[no-untyped-def]
        assert self.client is not None
        kwargs: dict[str, Any] = dict(
            model=model, max_tokens=max_tokens, system=_prompt(task),
            messages=[{"role": "user", "content": user_content}],
            output_config={"effort": "low" if TASKS[task]["tier"] == "fast" else "medium",
                           "format": {"type": "json_schema", "schema": _schema(task)}},
        )
        if model in FALLBACK_CAPABLE:
            # server-side refusal fallback: re-runs on a fallback model if a safety classifier declines
            return self.client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        return self.client.messages.create(**kwargs)


# ---------------------------------------------------------------- input builders (≈3k token cap)
def article_block(title: str, body: str, outlet: str, published: str | None) -> str:
    safe = (body[:800]).replace("</article>", "")
    return f'<article outlet="{outlet}" published="{published or "unknown"}">\n{title}\n\n{safe}\n</article>'


def enrich_input(articles: list[dict]) -> str:
    return "\n\n".join(article_block(a["title"], a.get("body_text") or "", a["source_name"], a.get("published_at"))
                       for a in articles[:5])


def rubric_input(headline: str, summary: str, outlets: list[tuple[str, str]], claims: list[str]) -> str:
    lines = "\n".join(f"- {o}: {t}" for o, t in outlets[:8])
    cl = "\n".join(f"- {c}" for c in claims[:4])
    return f"<story>\nHeadline: {headline}\nSummary: {summary}\nOutlets:\n{lines}\n</story>\n\nClaims:\n{cl}"
