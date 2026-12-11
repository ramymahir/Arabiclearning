"""Human-readable Markdown outputs."""
from __future__ import annotations

BADGE = {"verified": "🟢", "corroborated": "🔵", "developing": "🟡", "unverified": "⚪"}


def news_markdown(r: dict) -> str:
    L = [f"# عناوين السودان اليوم — {r['date']}", "",
         f"_Generated {r['generated_at']} · window {r['window_hours']}h · editor: {r['editor']}_", ""]
    st = r.get("stats", {})
    if st:
        L += [f"Articles collected: **{st.get('articles', 0)}** → unique stories: **{st.get('clusters_final', 0)}** "
              f"(duplicates merged: {st.get('duplicates_removed', 0)})", ""]
    for h in r["headlines"]:
        c = h["credibility"]
        L += [f"## {h['rank']}. {h['headline_ar']}",
              f"**{h['headline_en']}**" if h["headline_en"] else "",
              "",
              f"{BADGE[c['label']]} **{c['label_ar']} / {c['label']}** — score **{c['score']}** · "
              f"{c['n_outlets']} outlets · first: {c['first_reported_by']}"
              + (f" · intl: {', '.join(c['international'])}" if c["international"] else ""),
              "", h["summary_ar"], ""]
        if h["summary_en"]:
            L += [h["summary_en"], ""]
        if h["discrepancies"]:
            L += ["⚠️ **Discrepancies:** " + "; ".join(h["discrepancies"]), ""]
        L += ["Sources: " + " · ".join(f"[{s['outlet']}]({s['url']})" for s in h["sources"]), "", "---", ""]
    if r["watchlist_unverified"]:
        L += ["## Watchlist — unverified single-source claims", ""]
        L += [f"- {w['title']} — {w['outlet']} (score {w['score']})" for w in r["watchlist_unverified"]]
    return "\n".join(L) + "\n"


def sports_markdown(d: dict) -> str:
    L = [f"# Football Digest — {d['date']}", "",
         f"_Total runtime ≈ {d['total_duration_sec']}s · editor: {d['editor']}_", "",
         "| # | Type | Sec | On-screen (AR) | Score | Credibility |", "|---|---|---|---|---|---|"]
    for s in d["segments"]:
        sc = s.get("scorecard")
        score = f"{sc['home']} {sc['home_score']}–{sc['away_score']} {sc['away']}" if sc else ""
        cred = (s.get("credibility") or {}).get("label", "")
        L.append(f"| {s['order']} | {s['type']} | {s['duration_sec']} | {s.get('headline_ar', '')} | {score} | {cred} |")
    L.append("")
    for s in d["segments"]:
        if s["type"] in ("intro", "outro"):
            continue
        kicker = f"_{s['kicker_ar']}_ · " if s.get("kicker_ar") else ""
        L += [f"### {s['order']}. {s['headline_ar']}", f"{kicker}{s.get('headline_en', '')}", ""]
        L += [f"- {b}" for b in s.get("bullets_ar", [])]
        L += ["", f"**تحليل:** {s.get('analysis_ar', '')}", ""]
        if s.get("voiceover_ar"):
            L += [f"🎙️ {s['voiceover_ar']}", ""]
        L += ["Sources: " + ", ".join(s.get("sources", [])), ""]
    return "\n".join(L) + "\n"
