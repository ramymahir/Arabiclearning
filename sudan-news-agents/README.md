# Sudan Daily Digest Agents

Two scheduled agents:

| Agent | Command | Output |
|---|---|---|
| **News**: today's Sudan headlines ranked by credibility | `python -m sna news` | `output/<date>/news/headlines.{json,md}` and `clusters_audit.json` |
| **Football**: short analysis for a daily motion-graphic digest | `python -m sna sports` | `output/<date>/sports/digest.{json,csv,md}` and `clusters_audit.json` |

## Pipeline

```
collect (RSS / Google News / HTML, 24h window)
  → exact dedupe (canonical URL, same outlet + same headline)
  → near-duplicate clustering (Arabic-normalized word + char-4gram similarity)
  → cross-language linking: English Reuters/AP/BBC ↔ Arabic clusters      [Claude]
  → credibility score + verification label (deterministic, auditable)
  → rank → headline/summary writing, contradiction flags                   [Claude]
        └─ sports: relevance-weighted ranking → motion-graphic script        [Claude]
```

Claude never sets or changes a score. It only links stories, writes copy from the supplied snippets, and flags discrepancies. If Claude is unavailable, every step falls back to deterministic output, so the run never fails because of the LLM.

## Credibility score (the fact-check calculation)

```
score = 100 × (0.30·S_corr + 0.25·S_intl + 0.15·S_orig + 0.15·S_rel + 0.15·S_div) − 100 × penalty
```

| Factor | Formula | What it rewards |
|---|---|---|
| S_corr: corroboration | `min(1, ln(1+n_eff) / ln(1+6))`, where a re-published copy counts as 0.5 | More independent outlets. Returns diminish: 6 outlets is the maximum |
| S_intl: international pickup | Reuters/AP/AFP = 1.0 · Al Jazeera/BBC/Sky/Asharq/UN = 0.8 · local outlet citing them = 0.5 | Confirmation by wire services and major media |
| S_orig: originality | reliability of the first reporter × 0.7 if that first report is itself a copy | Original reporting by a credible outlet |
| S_rel: reliability | mean reliability prior of the outlets | Quality of the outlets carrying the story |
| S_div: camp diversity | 1.0 if opposing camps or neutral outlets confirm it · 0.3 if only one partisan camp reports it | Penalises one-sided propaganda echo |
| Penalty | 0.04 per hedging marker (max 0.12), plus 0.05 if every item is a copy | "غير مؤكد", "شائعات", "reportedly"… |

**Labels.** Each label needs both a minimum score and a minimum number of outlets:

| Label | Score | Outlets |
|---|---|---|
| 🟢 verified | ≥ 75 | ≥ 3 |
| 🔵 corroborated | ≥ 55 | ≥ 2 |
| 🟡 developing | ≥ 40 | any |
| ⚪ unverified | < 40 | any |

Unverified stories go to the watchlist and never become headlines. Ranking sorts by label first, then by score. A single Reuters exclusive therefore shows as "developing" until other outlets confirm it.

Every weight and threshold is in `config/scoring.yaml`. For any headline, the factor-by-factor breakdown is in `clusters_audit.json`.

## Football digest format (motion graphics)

`digest.json` contains ordered `segments`: intro → stories → outro. Each segment has:

- `type`: `match_result`, `transfer`, `preview`, `story` or `stat`.
- `duration_sec`.
- On-screen text with length limits: `headline_ar` ≤ 45 chars, `kicker_ar` ≤ 25, 2 bullets ≤ 70, `analysis_ar` ≤ 200.
- `voiceover_ar` (≤ 35 words).
- `scorecard` (only when a final score appears in the sources).
- `stat_callouts`, `mood` (drives colour and music) and `visual_tags` (for the designer).
- `credibility` and `sources`.

`digest.csv` has the same data flattened to one row per segment, for After Effects / Premiere data-driven templates (UTF-8 BOM, RTL text).

Sports ranking: `priority = 0.45·credibility + 0.40·Sudan relevance + 0.15·coverage`. Relevance keywords (national team, Al-Hilal, Al-Merrikh, CAF…) are weighted in `scoring.yaml`.

## Setup

```bash
cd sudan-news-agents
pip install -r requirements.txt
ant auth login            # or: export ANTHROPIC_API_KEY=...
python -m sna check-sources   # verify every feed URL works from your network
python -m sna all -v
python -m sna all --no-llm    # deterministic only, no API cost
python -m pytest -q tests     # offline tests on fictional fixture feeds
```

**Daily schedule:** `.github/workflows/daily-digest.yml` runs every day at 06:12 Khartoum time and uploads the output as a build artifact. Add the `ANTHROPIC_API_KEY` repository secret before the first run.

Model: `claude-opus-5-5` with structured JSON outputs and server-side refusal fallback. Override with the `SNA_MODEL` and `SNA_EFFORT` environment variables. A run makes about 3 Claude calls.

## Calibration

The outlet `reliability` and `alignment` values in `config/sources.yaml` are starting values, not established facts. To calibrate them:

1. Log each week's headlines that later proved false or wrong.
2. Each month, lower the reliability of outlets that first reported false stories and raise it for outlets that broke stories that held up.
3. Tag outlets aligned with the army (SAF) or the RSF (`gov` / `rsf`). Until you do, the camp-diversity factor treats them as `unknown`.

## Known limitations

- Feed URLs were written without network verification. Run `check-sources` and fix or disable any that fail. SUNA uses an HTML selector that may need adjusting.
- Reuters and AP have no public RSS feeds, so they are collected through Google News `site:` queries.
- Lexical clustering only compares stories in the same language. Matching across Arabic and English needs Claude.
