# Sudan News Agent — agent instructions

Spec: "Sudan News Agent — Technical Specification v1.0" (Claude Doc). Requirement IDs (FR-xx, NFR-xx)
in tickets, PRs, tests and commit messages come from it.

## Stack
- `pipeline/` Python 3.12 worker: collect → extract → dedup/cluster → enrich (LLM) → score → publish.
- `api/` FastAPI + SQLAlchemy 2 (raw SQL against the contract, no ORM models).
- `web/` SvelteKit 2 / Svelte 5, adapter-node, Arabic-first RTL PWA.
- PostgreSQL 16 + pgvector, Redis 7. `football/` is a separate daily agent (not part of the website).

## Contracts (frozen — change only via a contract PR approved by the tech lead)
- `db/schema.sql` — database (spec §7)
- `api/openapi.yaml` — REST API (spec §10); `x-implemented: true` marks what is served today
- `pipeline/schemas/*.json` — LLM output schemas (spec §9)
- `pipeline/scoring/weights.yaml`, `labels.yaml` — scoring config (spec §8.4–8.5)

## Commands
```
pip install -r requirements-dev.txt          # + requirements-ml.txt for real embeddings
TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/postgres pytest -q
ruff check pipeline api tests && mypy pipeline/scoring
python -m pipeline.run init-db | seed-sources | run [--type refresh] [--no-llm] [--no-fetch] [--now ISO]
uvicorn api.app.main:app --reload
cd web && npm ci && npm run dev               # API_URL=http://localhost:8000
docker compose up --build
```

## Conventions
- Tests first. Gates: coverage ≥ 70% on pipeline/ and api/, ≥ 90% on pipeline/scoring; mypy strict on scoring.
- Times stored in UTC; displayed in Africa/Khartoum. Edition date = Khartoum date.
- Arabic text matching always goes through `pipeline/steps/normalize.py`.
- Web: CSS logical properties only (`margin-inline-start`, never `left`); chips always show text.
- LLM prompts are code: `pipeline/prompts/<task>.<version>.md`; bump the version when changing one.
  Scraped text goes inside `<article>`/`<story>` delimiters and is treated as data.
- A source failing never blocks the edition; every run and LLM call writes `pipeline_runs`.

## Never
- Never change a contract file in a feature PR.
- Never put secrets, API keys or user data in code, fixtures, prompts or agent context.
- Never send sampling parameters (`temperature`) to Claude — current models reject them.
- Never show article body text to readers (NFR-07): headline + our summary + link only.
- Never let the LLM set or change a credibility score; it only supplies rubric sub-scores.

## Known contract gaps (raise in the next contract PR)
1. `articles` has no `time_missing` column → stored in `articles.raw.time_missing`.
2. `sources` has no keyword filter → international feeds use `selectors.keyword_filter: sudan`.
3. Single-source cap is recorded as a `story_scores` row with criterion `trust_cap` (weight 0).
4. "Re-enrich when source_count changes by ≥ 2" needs the last enriched count → kept in Redis/KV.
5. `weights.yaml` adds `no_entity_join`: the spec's entity rule cannot apply when an article has
   no recognised entity; a stricter similarity is required instead.
6. Spec §8.5 lost its minus sign in the doc; recency is implemented as e^(−h/12) (halves ≈ 8.3 h).
7. One worker process with 8 threads instead of one RQ job per source (enough for 15 sources).
