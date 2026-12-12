"""Connection pool + idempotent schema. Run on every startup."""
import os
import asyncpg

pool: asyncpg.Pool | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
  id            serial PRIMARY KEY,
  es            text NOT NULL,
  en            text NOT NULL,
  word_type     text,
  example_es    text,
  example_en    text,
  de            text,
  example_de    text,
  is_chilenismo boolean NOT NULL DEFAULT false,
  -- FSRS state. state 0 = never reviewed ("new"); 1/2/3 = fsrs.State
  -- Learning/Review/Relearning. Learning state lives on the card, so a card
  -- learned in one group counts as learned everywhere.
  state         smallint NOT NULL DEFAULT 0,
  step          smallint,
  stability     double precision,
  difficulty    double precision,
  due           timestamptz NOT NULL DEFAULT now(),
  last_review   timestamptz,
  reps          integer NOT NULL DEFAULT 0,
  lapses        integer NOT NULL DEFAULT 0,
  seed_key      text UNIQUE,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cards_es_idx ON cards (lower(es));
CREATE INDEX IF NOT EXISTS cards_due_idx ON cards (state, due);

CREATE TABLE IF NOT EXISTS groups (
  id          serial PRIMARY KEY,
  name        text NOT NULL,
  section     text NOT NULL,
  order_index integer NOT NULL DEFAULT 0,
  seed_key    text UNIQUE,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS group_cards (
  group_id integer NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
  card_id  integer NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  position integer NOT NULL DEFAULT 0,
  PRIMARY KEY (group_id, card_id)
);
CREATE INDEX IF NOT EXISTS group_cards_card_idx ON group_cards (card_id);

CREATE TABLE IF NOT EXISTS topic_cards (
  id     serial PRIMARY KEY,
  prompt text NOT NULL UNIQUE,
  title  text,
  type   text NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id              serial PRIMARY KEY,
  topic_card_id   integer REFERENCES topic_cards(id),
  mode            text NOT NULL,
  status          text NOT NULL DEFAULT 'recording',
  started_at      timestamptz NOT NULL DEFAULT now(),
  ended_at        timestamptz,
  duration_s      double precision,
  audio_path      text,
  audio_mime      text,
  transcript      text,
  live_transcript text,
  feedback_json   jsonb,
  error           text,
  group_id        integer REFERENCES groups(id) ON DELETE SET NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS review_log (
  id           serial PRIMARY KEY,
  card_id      integer NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  rating       smallint NOT NULL,
  state_before smallint NOT NULL,
  was_new      boolean NOT NULL,
  reviewed_at  timestamptz NOT NULL DEFAULT now(),
  due_after    timestamptz NOT NULL,
  duration_ms  integer
);
CREATE INDEX IF NOT EXISTS review_log_time_idx ON review_log (reviewed_at);

CREATE TABLE IF NOT EXISTS settings (
  key   text PRIMARY KEY,
  value jsonb NOT NULL
);
INSERT INTO settings (key, value) VALUES ('new_per_day', '20') ON CONFLICT DO NOTHING;

-- Migrations for databases created before these existed.
ALTER TABLE cards ADD COLUMN IF NOT EXISTS de text;
ALTER TABLE cards ADD COLUMN IF NOT EXISTS example_de text;
ALTER TABLE topic_cards ADD COLUMN IF NOT EXISTS title_en text;
ALTER TABLE topic_cards ADD COLUMN IF NOT EXISTS prompt_en text;
ALTER TABLE groups DROP CONSTRAINT IF EXISTS groups_section_check;
ALTER TABLE groups ADD CONSTRAINT groups_section_check CHECK (section IN ('topics','sessions','lists'));
"""


async def init():
    global pool
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=5)
    async with pool.acquire() as con:
        await con.execute(SCHEMA)
