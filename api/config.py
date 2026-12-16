"""All runtime configuration, read once from the environment.

Every number that limits abuse or spend lives here so it can be tuned in
.env without touching code. See .env.example for documentation.
"""
from __future__ import annotations

import os


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    v = os.environ.get(name)
    return int(v) if v not in (None, "") else default


def _float(name: str, default: float) -> float:
    v = os.environ.get(name)
    return float(v) if v not in (None, "") else default


def _str(name: str, default: str = "") -> str:
    return os.environ.get(name, default) or default


APP_ENV = _str("APP_ENV", "production")
PRODUCTION = APP_ENV == "production"

# Canonical public origin (no trailing slash) and every origin allowed to make
# state-changing requests. Same-origin only: no CORS headers are ever sent.
PUBLIC_ORIGIN = _str("PUBLIC_ORIGIN", "https://cachai.wilmstech.com").rstrip("/")
ALLOWED_ORIGINS = {o.strip().rstrip("/") for o in _str("ALLOWED_ORIGINS", PUBLIC_ORIGIN).split(",") if o.strip()}
ALLOWED_ORIGINS.add(PUBLIC_ORIGIN)

# HMAC key for guest tokens, proof-of-work challenges and IP hashing.
SECRET_KEY = _str("SECRET_KEY")

# ── sessions (NIST SP 800-63B-4, AAL1) ─────────────────────────────────────
SESSION_IDLE_DAYS = _int("SESSION_IDLE_DAYS", 7)
SESSION_ABSOLUTE_DAYS = _int("SESSION_ABSOLUTE_DAYS", 30)
MAGIC_LINK_TTL_MIN = _int("MAGIC_LINK_TTL_MIN", 15)
GUEST_RETENTION_DAYS = _int("GUEST_RETENTION_DAYS", 30)

# ── email (magic links) ────────────────────────────────────────────────────
SMTP_HOST = _str("SMTP_HOST")
SMTP_PORT = _int("SMTP_PORT", 587)
SMTP_USER = _str("SMTP_USER")
SMTP_PASSWORD = _str("SMTP_PASSWORD")
SMTP_FROM = _str("SMTP_FROM")
# "starttls" (587), "ssl" (465) or "none" (only for a local test sink)
SMTP_SECURITY = _str("SMTP_SECURITY", "starttls").lower()
MAGIC_ENABLED = bool(SMTP_HOST and SMTP_FROM)

# ── GitHub OAuth ───────────────────────────────────────────────────────────
GITHUB_CLIENT_ID = _str("GITHUB_CLIENT_ID")
GITHUB_CLIENT_SECRET = _str("GITHUB_CLIENT_SECRET")
GITHUB_ENABLED = bool(GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET)

# ── AI: kill switch, quotas, budget ────────────────────────────────────────
AI_ENABLED = _bool("AI_ENABLED", True)
GUEST_AI_DAILY = _int("GUEST_AI_DAILY", 3)          # per guest token
GUEST_AI_DAILY_PER_IP = _int("GUEST_AI_DAILY_PER_IP", 6)  # all guests behind one IP
USER_AI_DAILY = _int("USER_AI_DAILY", 20)
GUEST_LIST_MAX_SIZE = _int("GUEST_LIST_MAX_SIZE", 20)
# Global daily circuit breaker (UTC day). Costs are estimates from token counts.
DAILY_BUDGET_USD = _float("DAILY_BUDGET_USD", 5.0)
PRICE_INPUT_PER_MTOK = _float("PRICE_INPUT_PER_MTOK", 2.0)    # claude-sonnet-5-5
PRICE_OUTPUT_PER_MTOK = _float("PRICE_OUTPUT_PER_MTOK", 10.0)
DAILY_AUDIO_SECONDS = _int("DAILY_AUDIO_SECONDS", 4 * 3600)
ALERT_WEBHOOK_URL = _str("ALERT_WEBHOOK_URL")
ALERT_TELEGRAM_CHAT_ID = _str("ALERT_TELEGRAM_CHAT_ID")

ANTHROPIC_MODEL = _str("ANTHROPIC_MODEL", "claude-sonnet-5-5")
FEEDBACK_EFFORT = _str("FEEDBACK_EFFORT", "medium")
LLM_TIMEOUT_S = _float("LLM_TIMEOUT_S", 90.0)
FEEDBACK_MAX_TOKENS = _int("FEEDBACK_MAX_TOKENS", 4000)
LIST_MAX_TOKENS = _int("LIST_MAX_TOKENS", 16000)
TRANSCRIPT_MAX_CHARS = _int("TRANSCRIPT_MAX_CHARS", 4000)

# ── audio ──────────────────────────────────────────────────────────────────
AUDIO_TMP_DIR = _str("AUDIO_TMP_DIR", "/tmp/audio")
MAX_AUDIO_SECONDS = _float("MAX_AUDIO_SECONDS", 75.0)
MAX_AUDIO_BYTES = _int("MAX_AUDIO_BYTES", 3 * 1024 * 1024)
MAX_CHUNK_BYTES = _int("MAX_CHUNK_BYTES", 1024 * 1024)
MAX_QUEUED_JOBS = _int("MAX_QUEUED_JOBS", 6)  # concurrent recordings server-wide

# ── storage caps (stop one owner from filling the DB) ──────────────────────
MAX_OWN_CARDS_GUEST = _int("MAX_OWN_CARDS_GUEST", 1000)
MAX_OWN_CARDS_USER = _int("MAX_OWN_CARDS_USER", 10000)

# ── rate limits (per client IP, in-process) ────────────────────────────────
RATE_GENERAL_PER_MIN = _int("RATE_GENERAL_PER_MIN", 240)
RATE_MAGIC_PER_HOUR_IP = _int("RATE_MAGIC_PER_HOUR_IP", 5)
RATE_MAGIC_PER_HOUR_EMAIL = _int("RATE_MAGIC_PER_HOUR_EMAIL", 3)
RATE_VERIFY_PER_HOUR_IP = _int("RATE_VERIFY_PER_HOUR_IP", 20)
RATE_GUEST_PER_HOUR_IP = _int("RATE_GUEST_PER_HOUR_IP", 10)
RATE_POW_PER_HOUR_IP = _int("RATE_POW_PER_HOUR_IP", 60)

# Proof of work (ALTCHA-style). maxnumber ≈ expected work x2.
POW_MAX_NUMBER = _int("POW_MAX_NUMBER", 60000)
POW_TTL_S = _int("POW_TTL_S", 600)

# Umami (served first-party under /u/ by Caddy). Empty = no analytics.
UMAMI_WEBSITE_ID = _str("UMAMI_WEBSITE_ID")

# Operator contact for Impressum / Datenschutz. Kept in .env (out of the public
# repo and out of static HTML); served only by /api/legal/contact.
CONTACT_NAME = _str("CONTACT_NAME")
CONTACT_STREET = _str("CONTACT_STREET")
CONTACT_CITY = _str("CONTACT_CITY")
CONTACT_COUNTRY = _str("CONTACT_COUNTRY", "Deutschland")
CONTACT_EMAIL = _str("CONTACT_EMAIL")

# The pre-accounts single-user data is attached to this account on startup.
LEGACY_OWNER_EMAIL = _str("LEGACY_OWNER_EMAIL").strip().lower()

TZ_NAME = _str("TZ_NAME", "America/Santiago")


def check() -> None:
    if len(SECRET_KEY) < 32:
        raise RuntimeError("SECRET_KEY must be set to at least 32 random characters")
