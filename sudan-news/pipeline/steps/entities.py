"""Gazetteer entity tagging used by the clustering rule "shares >= 1 entity (place or actor)".
Deterministic and cheap; LLM entities from enrich_story are stored on the story for display.
Extend the lists in entities.yaml (editor-owned)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from .normalize import normalize

FILE = Path(__file__).resolve().parent.parent / "scoring" / "entities.yaml"


@lru_cache(maxsize=1)
def _gazetteer() -> list[tuple[str, str, str]]:
    data = yaml.safe_load(FILE.read_text(encoding="utf-8"))
    out = []
    for kind in ("place", "actor"):
        for canonical, aliases in data[kind].items():
            for alias in [canonical, *aliases]:
                out.append((f" {normalize(alias)} ", canonical, kind))
    return out


def _strip_proclitics(tok: str) -> str:
    """وبالفاشر -> الفاشر, للفاشر -> الفاشر, فالجيش -> الجيش (keeps at least 3 letters)."""
    if len(tok) > 4 and tok[0] in "وف":
        tok = tok[1:]
    if len(tok) > 4 and tok.startswith("لل"):
        return "ال" + tok[2:]
    if len(tok) > 4 and tok[0] in "بكل" and tok[1:3] == "ال":
        return tok[1:]
    return tok


def tag(text: str) -> set[str]:
    """Return canonical entity keys ("place:el_fasher") found in the text."""
    n = normalize(text)
    variants = (f" {n} ", " " + " ".join(_strip_proclitics(t) for t in n.split()) + " ")
    found = set()
    for alias, canonical, kind in _gazetteer():
        if any(alias in v for v in variants):
            found.add(f"{kind}:{canonical}")
    return found
