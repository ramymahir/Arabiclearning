"""Claude-powered editorial steps. Every step has a deterministic fallback, so the pipeline
still produces output when no API credentials are configured (or with --no-llm).

The model never changes the credibility score: it only (1) links cross-language duplicates,
(2) writes headlines/summaries strictly from the supplied snippets and flags contradictions,
(3) writes the football motion-graphic script.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import anthropic

log = logging.getLogger(__name__)

MODEL = os.environ.get("SNA_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("SNA_EFFORT", "medium")


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props,
            "required": required or list(props), "additionalProperties": False}


STR = {"type": "string"}
STR_LIST = {"type": "array", "items": {"type": "string"}}


class Editor:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.client = anthropic.Anthropic() if enabled else None
        self.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0}

    # ------------------------------------------------------------ core call
    def _structured(self, system: str, user: str, schema: dict, max_tokens: int = 16000) -> Any | None:
        if not self.enabled:
            return None
        try:
            resp = self.client.beta.messages.create(
                model=MODEL,
                max_tokens=max_tokens,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",            # re-run on a fallback model if a safety classifier declines
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": schema}},
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.AuthenticationError:
            log.warning("Claude: no valid credentials - using deterministic fallback")
            self.enabled = False
            return None
        except anthropic.RateLimitError:
            log.warning("Claude: rate limited after retries - using fallback")
            return None
        except anthropic.APIStatusError as e:
            log.warning("Claude API error %s (request %s): %s", e.status_code, getattr(e, "request_id", "?"), e.message)
            return None
        except anthropic.APIConnectionError as e:
            log.warning("Claude: connection error %s - using fallback", e)
            return None
        except TypeError as e:  # raised by the SDK when no credential source resolves at all
            log.warning("Claude: %s - using fallback", e)
            self.enabled = False
            return None

        self.usage["calls"] += 1
        self.usage["input_tokens"] += resp.usage.input_tokens
        self.usage["output_tokens"] += resp.usage.output_tokens
        if resp.stop_reason == "refusal":
            log.warning("Claude declined (%s) - using fallback", getattr(resp.stop_details, "category", None))
            return None
        if resp.stop_reason == "max_tokens":
            log.warning("Claude output truncated - using fallback")
            return None
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            log.warning("Claude returned invalid JSON - using fallback")
            return None

    # ------------------------------------------------------------ 1. cross-lingual linking
    def link_crosslingual(self, clusters: list[dict], candidates: list[dict]) -> list[tuple[str, str]]:
        """candidates: clusters in another language. Returns (candidate_id, cluster_id) merges."""
        if not clusters or not candidates:
            return []
        schema = _obj({"matches": {"type": "array", "items": _obj({"candidate_id": STR, "cluster_id": STR})}})
        system = ("You match news reports across Arabic and English. Two items match only if they report "
                  "the SAME specific event (same place, actors and incident), not merely the same topic. "
                  "When unsure, do not match.")
        user = ("Arabic story clusters:\n" + json.dumps(clusters, ensure_ascii=False) +
                "\n\nCandidate reports (other language):\n" + json.dumps(candidates, ensure_ascii=False) +
                "\n\nReturn every candidate that matches one cluster.")
        out = self._structured(system, user, schema, max_tokens=8000)
        if not out:
            return []
        valid_c = {c["id"] for c in clusters}
        valid_k = {c["id"] for c in candidates}
        return [(m["candidate_id"], m["cluster_id"]) for m in out["matches"]
                if m["candidate_id"] in valid_k and m["cluster_id"] in valid_c]

    # ------------------------------------------------------------ 2. news headlines
    def write_headlines(self, stories: list[dict]) -> dict[str, dict] | None:
        schema = _obj({"stories": {"type": "array", "items": _obj({
            "id": STR, "headline_ar": STR, "headline_en": STR, "summary_ar": STR, "summary_en": STR,
            "discrepancies": STR_LIST, "category": {"type": "string", "enum": [
                "security", "politics", "humanitarian", "economy", "diplomacy", "society", "other"]},
        })}})
        system = (
            "You are the night editor of a Sudanese daily news digest. For each story you receive "
            "snippets from several outlets plus a computed credibility label. Rules:\n"
            "- Use ONLY facts present in the snippets. Never add numbers, names or context from memory.\n"
            "- Where outlets disagree (casualty figures, who controls a town, attribution), state the "
            "range neutrally in the summary and list each conflict in `discrepancies`.\n"
            "- Attribute claims by warring parties (army, RSF, government) to them explicitly.\n"
            "- Headlines: factual, no sensationalism, Arabic <= 12 words, English <= 14 words.\n"
            "- Summaries: max 2 sentences each, Modern Standard Arabic and English.\n"
            "- If the label is 'developing', make the uncertainty visible in wording (e.g. 'تقارير عن')."
        )
        user = json.dumps({"stories": stories}, ensure_ascii=False)
        out = self._structured(system, user, schema)
        if not out:
            return None
        return {s["id"]: s for s in out["stories"]}

    # ------------------------------------------------------------ 3. football motion-graphic digest
    def write_sports_digest(self, stories: list[dict], date: str) -> dict | None:
        scorecard = {"anyOf": [{"type": "null"}, _obj({
            "home": STR, "away": STR, "home_score": {"type": "integer"},
            "away_score": {"type": "integer"}, "competition": STR})]}
        segment = _obj({
            "story_id": STR,
            "type": {"type": "string", "enum": ["match_result", "transfer", "preview", "story", "stat"]},
            "headline_ar": STR, "headline_en": STR, "kicker_ar": STR,
            "bullets_ar": STR_LIST, "analysis_ar": STR, "analysis_en": STR, "voiceover_ar": STR,
            "scorecard": scorecard,
            "stat_callouts": {"type": "array", "items": _obj({"label_ar": STR, "value": STR})},
            "mood": {"type": "string", "enum": ["celebration", "disappointment", "tension", "neutral"]},
            "visual_tags": STR_LIST,
        })
        schema = _obj({"title_ar": STR, "title_en": STR, "intro_voiceover_ar": STR,
                       "outro_voiceover_ar": STR, "segments": {"type": "array", "items": segment}})
        system = (
            "You write the script for a 60-90 second daily football motion-graphic digest focused on "
            "Sudanese football (national team, Al-Hilal, Al-Merrikh, league, Sudanese players abroad) "
            "plus the biggest African/international football headline. Rules:\n"
            "- Facts, scores and numbers ONLY from the snippets. scorecard = null unless the final "
            "score is explicitly stated. stat_callouts only for numbers present in the snippets.\n"
            "- analysis: 1-2 sharp sentences on why it matters (form, table, qualification stakes) "
            "derived from the snippets; no invented history.\n"
            "- On-screen text limits: headline_ar <= 45 chars, kicker_ar <= 25 chars, max 2 bullets "
            "of <= 70 chars, analysis_ar <= 200 chars. voiceover_ar <= 35 words, spoken MSA.\n"
            "- visual_tags: 2-4 English tags for the motion designer (e.g. 'club:al-hilal', "
            "'trophy', 'stadium-night', 'player-portrait').\n"
            "- Keep the story order given (already ranked)."
        )
        user = json.dumps({"date": date, "stories": stories}, ensure_ascii=False)
        return self._structured(system, user, schema)
