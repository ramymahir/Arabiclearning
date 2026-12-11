-- Sudan News Agent — v1 database contract (spec §7). Frozen: changes only via a contract PR
-- approved by the tech lead. v2 tables are created now (empty) to avoid early migrations.
-- Requires PostgreSQL 16 with pgvector, pg_trgm, citext, pgcrypto.
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TYPE source_type   AS ENUM ('website','search','x','telegram');
CREATE TYPE source_tier   AS ENUM ('A','B','C');
CREATE TYPE review_status AS ENUM ('auto','pending','approved','overridden','hidden');
CREATE TYPE cred_label    AS ENUM ('well_corroborated','likely_reliable','unverified','doubtful','debunked');

CREATE TABLE sources (
  id            serial PRIMARY KEY,
  name          text NOT NULL,
  domain        text,
  type          source_type NOT NULL,
  method        text NOT NULL CHECK (method IN ('rss','html','playwright','api')),
  feed_url      text,
  selectors     jsonb DEFAULT '{}',      -- {title, body, time, image, list_item}
  handle        text,                    -- X handle / Telegram channel
  language      text NOT NULL DEFAULT 'ar',
  tier          source_tier NOT NULL DEFAULT 'B',
  is_official   boolean DEFAULT false,
  active        boolean DEFAULT true,
  created_at    timestamptz DEFAULT now()
);

CREATE TABLE keywords (
  id serial PRIMARY KEY, term text NOT NULL, language text NOT NULL,
  topic text, channels text[] DEFAULT '{search}', active boolean DEFAULT true
);

CREATE TABLE stories (
  id                       bigserial PRIMARY KEY,
  headline_ar              text, summary_ar text,
  headline_en              text, summary_en text,           -- v2
  category                 text,
  entities                 jsonb DEFAULT '[]',
  first_seen_at            timestamptz NOT NULL,
  first_source_id          int REFERENCES sources(id),
  last_updated_at          timestamptz NOT NULL,
  source_count             int DEFAULT 1,
  independent_source_count int DEFAULT 1,
  lead_image_url           text,
  centroid                 vector(768),
  credibility_score        numeric(5,2),
  credibility_label        cred_label,
  score_updated_at         timestamptz,
  is_high_impact           boolean DEFAULT false,
  review_status            review_status DEFAULT 'auto',
  published                boolean DEFAULT false
);

CREATE TABLE articles (
  id               bigserial PRIMARY KEY,
  source_id        int NOT NULL REFERENCES sources(id),
  story_id         bigint REFERENCES stories(id),
  url              text NOT NULL,
  canonical_url    text NOT NULL UNIQUE,
  title            text NOT NULL,
  body_text        text,                -- purged after 90 days
  norm_text        text,                -- normalized Arabic for matching
  author           text,
  published_at     timestamptz,
  fetched_at       timestamptz DEFAULT now(),
  language         text,
  image_url        text,
  content_hash     char(64) NOT NULL,
  simhash          bigint,              -- v2
  independent_group text,               -- same value = syndicated copy
  embedding        vector(768),
  raw              jsonb                -- original feed/API payload
);

CREATE TABLE story_scores (
  story_id   bigint REFERENCES stories(id) ON DELETE CASCADE,
  criterion  text NOT NULL,            -- corroboration|source_reliability|media|time|attribution|language|factcheck
  sub_score  numeric(4,3) NOT NULL CHECK (sub_score BETWEEN 0 AND 1),
  weight     numeric(5,2) NOT NULL,
  rationale  text,
  computed_at timestamptz DEFAULT now(),
  PRIMARY KEY (story_id, criterion)
);

CREATE TABLE media (                    -- v2
  id bigserial PRIMARY KEY, article_id bigint REFERENCES articles(id),
  url text NOT NULL, phash bigint, earliest_seen_at timestamptz, recycled boolean DEFAULT false
);

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email citext UNIQUE, role text DEFAULT 'reader' CHECK (role IN ('reader','editor','admin')),
  language text DEFAULT 'ar', notify_at time, created_at timestamptz DEFAULT now(), deleted_at timestamptz
);

CREATE TABLE user_actions (
  user_id uuid REFERENCES users(id) ON DELETE CASCADE,
  story_id bigint REFERENCES stories(id) ON DELETE CASCADE,
  action text CHECK (action IN ('like','save')),
  created_at timestamptz DEFAULT now(),
  PRIMARY KEY (user_id, story_id, action)
);

CREATE TABLE editions (
  edition_date date PRIMARY KEY, published_at timestamptz, story_ids bigint[] NOT NULL
);

CREATE TABLE editor_actions (           -- v2 audit log
  id bigserial PRIMARY KEY, story_id bigint REFERENCES stories(id), user_id uuid REFERENCES users(id),
  action text, before jsonb, after jsonb, reason text, created_at timestamptz DEFAULT now()
);

CREATE TABLE push_subscriptions (       -- v2
  id bigserial PRIMARY KEY, user_id uuid REFERENCES users(id) ON DELETE CASCADE,
  endpoint text UNIQUE, p256dh text, auth text, created_at timestamptz DEFAULT now()
);

CREATE TABLE pipeline_runs (
  id bigserial PRIMARY KEY, run_type text, step text, source_id int REFERENCES sources(id),
  started_at timestamptz, finished_at timestamptz, status text, items int,
  error text, llm_tokens int, cost_usd numeric(8,4)
);

CREATE INDEX ON articles USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON articles (published_at DESC);
CREATE INDEX ON articles (story_id);
CREATE INDEX ON stories (first_seen_at DESC) WHERE published;
CREATE INDEX ON stories (credibility_score);
CREATE INDEX ON stories USING gin (headline_ar gin_trgm_ops);
