# Sudan News Agent

Collects Sudanese news every morning, merges duplicate reports into stories with source counts,
scores each story's credibility with stated reasons, and serves it in an Arabic-first PWA.

**Status: v1 vertical slice.**

| Area | Spec IDs | State |
|---|---|---|
| Contracts: DDL, OpenAPI, LLM schemas | §7, §9, §10 | ✅ committed |
| RSS + HTML collectors, extraction, exact dedup | FR-01 (seed only), 02–05 | ✅ |
| Embedding clustering, syndication, source counts | FR-06, FR-10 | ✅ (thresholds need the labelled set) |
| Claude enrichment + rubric, budget guard, cost log | FR-08, §9 | ✅ code + mocked tests; live calls not yet run |
| Credibility score (5 criteria), single-source cap, labels | FR-11, FR-13 cap | ✅ |
| Ranking + edition, refresh runs | FR-14, FR-15 | ✅ |
| Public API (editions, stories, detail) | §10 | ✅ |
| PWA: Today, story detail, score breakdown, RTL, installable, offline Today | §11, FR-20 | ✅ |
| Email OTP, like/save, admin sources + runs | FR-01 UI, 18, 19, 23 | ⏳ next |
| Run alerts, Sentry, backups, Lighthouse CI | FR-23, NFR-04/08 | ⏳ next |

## Quick start
```bash
cp .env.example .env            # add ANTHROPIC_API_KEY
docker compose up --build       # web :3000, api :8000
docker compose exec worker python -m pipeline.run seed-sources
docker compose exec worker python -m pipeline.run run
```

## How a story is scored (spec §8.4)
score = 100 × Σ(weight × sub-score) / Σ(active weights). In v1 the active weights are
corroboration 25, source reliability 20, time 10, attribution 10 and language 10 (75 in total).
A story with one independent source is capped at 59. Labels: ≥ 80 well corroborated,
60–79 likely reliable, 40–59 unverified, < 40 doubtful.

Ranking: rank = 0.4 × min(independent, 5)/5 + 0.4 × score/100 + 0.2 × e^(−hours/12).

See `CLAUDE.md` for commands, conventions and known contract gaps.
