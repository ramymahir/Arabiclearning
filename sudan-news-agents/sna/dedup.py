"""Near-duplicate clustering: groups articles from different outlets that report the same story."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from .models import Article, Cluster
from .textnorm import char_ngrams, containment, jaccard, tokens


def similarity(a: Article, b: Article) -> float:
    """Blend of headline word overlap and character 4-gram overlap (robust to Arabic morphology)."""
    ta, tb = tokens(a.title), tokens(b.title)
    word = max(jaccard(ta, tb), 0.85 * containment(ta, tb) if min(len(ta), len(tb)) >= 3 else 0.0)
    char = jaccard(char_ngrams(a.title), char_ngrams(b.title))
    # Lead of the summary helps when headlines are phrased differently.
    lead = 0.0
    if a.summary and b.summary:
        lead = jaccard(tokens(a.summary[:300]), tokens(b.summary[:300]))
    return max(0.55 * word + 0.45 * char, 0.6 * word + 0.4 * lead)


def cluster_articles(articles: list[Article], threshold: float = 0.30,
                     max_gap_hours: float = 36) -> list[Cluster]:
    """Greedy average-link clustering in publication order. Same-language comparison only:
    cross-language matching (e.g. a Reuters English story vs. Arabic local reports) is done
    by the LLM linker in `llm.Editor.link_crosslingual`."""
    gap = timedelta(hours=max_gap_hours)
    groups: list[list[Article]] = []
    for art in sorted(articles, key=lambda a: a.published):
        best, best_sim = None, 0.0
        for g in groups:
            if g[0].lang != art.lang and not any(m.lang == art.lang for m in g):
                continue
            if art.published - max(m.published for m in g) > gap:
                continue
            same_lang = [m for m in g if m.lang == art.lang]
            sims = sorted((similarity(art, m) for m in same_lang), reverse=True)
            # average of the top-2 links: tolerant to wording drift, resistant to chaining
            s = sum(sims[:2]) / min(2, len(sims))
            if s > best_sim:
                best, best_sim = g, s
        if best is not None and best_sim >= threshold:
            best.append(art)
        else:
            groups.append([art])
    return [Cluster(id=_cid(g), articles=g) for g in groups]


def merge_clusters(clusters: list[Cluster], pairs: list[tuple[str, str]]) -> list[Cluster]:
    """Merge cluster pairs (child_id -> parent_id), e.g. from cross-lingual linking."""
    by_id = {c.id: c for c in clusters}
    removed = set()
    for child, parent in pairs:
        if child in by_id and parent in by_id and child != parent and child not in removed and parent not in removed:
            by_id[parent].articles.extend(by_id[child].articles)
            removed.add(child)
    return [c for c in clusters if c.id not in removed]


def _cid(group: list[Article]) -> str:
    first = min(group, key=lambda a: a.published)
    return "c_" + hashlib.sha1(f"{first.url}|{first.title}".encode()).hexdigest()[:10]
