-- CachAI schema. Applied by migrate.py with the owner role (cachai_owner);
-- the app connects as cachai_app, which only gets DML (see db/init).
-- Idempotent: safe to run on every deploy.

-- Every piece of learning data belongs to a principal: a guest (anonymous,
-- identified by a signed token kept in the browser) or an account (email
-- and/or GitHub id). Deleting the principal deletes everything it owns.
CREATE TABLE IF NOT EXISTS principals (
  id           bigserial PRIMARY KEY,
  kind         text NOT NULL CHECK (kind IN ('guest', 'user')),
  email        text UNIQUE,
  github_id    bigint UNIQUE,
  legacy       boolean NOT NULL DEFAULT false,
  created_at   timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  CHECK (kind = 'user' OR (email IS NULL AND github_id IS NULL))
);
CREATE INDEX IF NOT EXISTS principals_guest_seen_idx ON principals (last_seen_at) WHERE kind = 'guest';

-- Server-side login sessions. Only a SHA-256 of the cookie value is stored.
CREATE TABLE IF NOT EXISTS auth_sessions (
  id_hash      bytea PRIMARY KEY,
  principal_id bigint NOT NULL REFERENCES principals(id) ON DELETE CASCADE,
  csrf_token   text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  expires_at   timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_sessions_principal_idx ON auth_sessions (principal_id);

-- Magic-link tokens: hashed, single use, short-lived.
CREATE TABLE IF NOT EXISTS magic_tokens (
  token_hash bytea PRIMARY KEY,
  email      text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  used_at    timestamptz
);
CREATE INDEX IF NOT EXISTS magic_tokens_email_idx ON magic_tokens (email);

-- GitHub OAuth state + PKCE verifier, single use, bound to a browser cookie.
CREATE TABLE IF NOT EXISTS oauth_states (
  state_hash bytea PRIMARY KEY,
  verifier   text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Spent proof-of-work challenges (replay protection) until they expire.
CREATE TABLE IF NOT EXISTS pow_used (
  challenge  text PRIMARY KEY,
  expires_at timestamptz NOT NULL
);

-- ── content ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS topic_cards (
  id        serial PRIMARY KEY,
  prompt    text NOT NULL UNIQUE,
  title     text,
  type      text NOT NULL,
  title_en  text,
  prompt_en text
);

-- Seed cards have owner_id NULL and are shared read-only; everything a user
-- creates (session words, AI lists) is owned.
CREATE TABLE IF NOT EXISTS cards (
  id            serial PRIMARY KEY,
  owner_id      bigint REFERENCES principals(id) ON DELETE CASCADE,
  es            text NOT NULL,
  en            text NOT NULL,
  de            text,
  word_type     text,
  example_es    text,
  example_en    text,
  example_de    text,
  is_chilenismo boolean NOT NULL DEFAULT false,
  seed_key      text UNIQUE,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK ((owner_id IS NULL) = (seed_key IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS cards_owner_idx ON cards (owner_id);

-- FSRS state per (owner, card). No row = never reviewed ("new").
CREATE TABLE IF NOT EXISTS card_state (
  owner_id    bigint NOT NULL REFERENCES principals(id) ON DELETE CASCADE,
  card_id     integer NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  state       smallint NOT NULL DEFAULT 0,
  step        smallint,
  stability   double precision,
  difficulty  double precision,
  due         timestamptz NOT NULL DEFAULT now(),
  last_review timestamptz,
  reps        integer NOT NULL DEFAULT 0,
  lapses      integer NOT NULL DEFAULT 0,
  PRIMARY KEY (owner_id, card_id)
);
CREATE INDEX IF NOT EXISTS card_state_due_idx ON card_state (owner_id, state, due);
CREATE INDEX IF NOT EXISTS card_state_card_idx ON card_state (card_id);

-- Topic groups are seed data (owner NULL); session and list groups are owned.
CREATE TABLE IF NOT EXISTS groups (
  id          serial PRIMARY KEY,
  owner_id    bigint REFERENCES principals(id) ON DELETE CASCADE,
  name        text NOT NULL,
  section     text NOT NULL CHECK (section IN ('topics', 'sessions', 'lists')),
  order_index integer NOT NULL DEFAULT 0,
  seed_key    text UNIQUE,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CHECK ((section = 'topics') = (owner_id IS NULL))
);
CREATE INDEX IF NOT EXISTS groups_owner_idx ON groups (owner_id);

CREATE TABLE IF NOT EXISTS group_cards (
  group_id integer NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
  card_id  integer NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  position integer NOT NULL DEFAULT 0,
  PRIMARY KEY (group_id, card_id)
);
CREATE INDEX IF NOT EXISTS group_cards_card_idx ON group_cards (card_id);

-- Speaking sessions. Audio is never stored: it lives in a tmpfs only until
-- it has been transcribed.
CREATE TABLE IF NOT EXISTS sessions (
  id              serial PRIMARY KEY,
  owner_id        bigint NOT NULL REFERENCES principals(id) ON DELETE CASCADE,
  topic_card_id   integer REFERENCES topic_cards(id) ON DELETE SET NULL,
  mode            text NOT NULL,
  status          text NOT NULL DEFAULT 'recording',
  started_at      timestamptz NOT NULL DEFAULT now(),
  ended_at        timestamptz,
  duration_s      double precision,
  audio_mime      text,
  transcript      text,
  live_transcript text,
  feedback_json   jsonb,
  error           text,
  retries         smallint NOT NULL DEFAULT 0,
  group_id        integer REFERENCES groups(id) ON DELETE SET NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sessions_owner_idx ON sessions (owner_id, started_at DESC);

CREATE TABLE IF NOT EXISTS review_log (
  id           bigserial PRIMARY KEY,
  owner_id     bigint NOT NULL REFERENCES principals(id) ON DELETE CASCADE,
  card_id      integer NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  rating       smallint NOT NULL,
  state_before smallint NOT NULL,
  was_new      boolean NOT NULL,
  reviewed_at  timestamptz NOT NULL DEFAULT now(),
  due_after    timestamptz NOT NULL,
  duration_ms  integer
);
CREATE INDEX IF NOT EXISTS review_log_owner_time_idx ON review_log (owner_id, reviewed_at);
CREATE INDEX IF NOT EXISTS review_log_card_idx ON review_log (card_id);

CREATE TABLE IF NOT EXISTS user_settings (
  owner_id bigint NOT NULL REFERENCES principals(id) ON DELETE CASCADE,
  key      text NOT NULL,
  value    jsonb NOT NULL,
  PRIMARY KEY (owner_id, key)
);

-- App-wide values (seed hash).
CREATE TABLE IF NOT EXISTS app_meta (
  key   text PRIMARY KEY,
  value jsonb NOT NULL
);

-- ── AI cost control ─────────────────────────────────────────────────────
-- Global spend per UTC day: the circuit breaker reads this.
CREATE TABLE IF NOT EXISTS ai_usage_daily (
  day           date PRIMARY KEY,
  input_tokens  bigint NOT NULL DEFAULT 0,
  output_tokens bigint NOT NULL DEFAULT 0,
  audio_seconds double precision NOT NULL DEFAULT 0,
  calls         integer NOT NULL DEFAULT 0,
  cost_usd      double precision NOT NULL DEFAULT 0
);

-- Daily quota counters. subject = 'p:<principal id>' or 'ip:<daily HMAC of IP>'.
CREATE TABLE IF NOT EXISTS ai_quota (
  day     date NOT NULL,
  subject text NOT NULL,
  used    integer NOT NULL DEFAULT 0,
  PRIMARY KEY (day, subject)
);

-- Per-call usage log (no content, only counts). Kept 30 days.
CREATE TABLE IF NOT EXISTS ai_usage_log (
  id            bigserial PRIMARY KEY,
  at            timestamptz NOT NULL DEFAULT now(),
  principal_id  bigint REFERENCES principals(id) ON DELETE CASCADE,
  ip_hash       text,
  kind          text NOT NULL,
  input_tokens  integer NOT NULL DEFAULT 0,
  output_tokens integer NOT NULL DEFAULT 0,
  audio_seconds double precision NOT NULL DEFAULT 0,
  ok            boolean NOT NULL
);
CREATE INDEX IF NOT EXISTS ai_usage_log_at_idx ON ai_usage_log (at);
CREATE INDEX IF NOT EXISTS ai_usage_log_principal_idx ON ai_usage_log (principal_id);

CREATE TABLE IF NOT EXISTS budget_alerts (
  day   date NOT NULL,
  level integer NOT NULL,
  PRIMARY KEY (day, level)
);
