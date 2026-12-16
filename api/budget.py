"""AI cost control: kill switch, per-user quotas, a global daily budget
circuit breaker, usage logging and spend alerts."""
from __future__ import annotations

import asyncio
import json
import logging
import urllib.request
from datetime import datetime, timezone

from fastapi import HTTPException, Request

import config
import db
from security import client_ip, ip_hash

log = logging.getLogger("budget")

AI_OFF_MSG = {
    "disabled": "AI feedback is switched off right now. Everything else (studying, your lists) works as usual.",
    "budget": "AI feedback is resting for today: we've reached our daily budget. "
              "Your cards and lists work as usual, and AI is back tomorrow.",
}


def today():
    return datetime.now(timezone.utc).date()


async def ai_state() -> tuple[bool, str | None]:
    if not config.AI_ENABLED:
        return False, "disabled"
    row = await db.pool.fetchrow("SELECT cost_usd, audio_seconds FROM ai_usage_daily WHERE day=$1", today())
    if row and (row["cost_usd"] >= config.DAILY_BUDGET_USD or row["audio_seconds"] >= config.DAILY_AUDIO_SECONDS):
        return False, "budget"
    return True, None


async def require_ai() -> None:
    ok, reason = await ai_state()
    if not ok:
        raise HTTPException(503, {"code": "ai_unavailable", "reason": reason, "message": AI_OFF_MSG[reason]})


def _limits(p, request: Request) -> list[tuple[str, int]]:
    if p.is_user:
        return [(f"p:{p.id}", config.USER_AI_DAILY)]
    return [(f"p:{p.id}", config.GUEST_AI_DAILY), (f"ip:{ip_hash(client_ip(request))}", config.GUEST_AI_DAILY_PER_IP)]


async def quota_status(p, request: Request) -> dict:
    subj, lim = _limits(p, request)[0]
    used = await db.pool.fetchval("SELECT used FROM ai_quota WHERE day=$1 AND subject=$2", today(), subj) or 0
    ok, reason = await ai_state()
    return {"used": used, "limit": lim, "remaining": max(0, lim - used), "ai_available": ok, "ai_reason": reason}


async def charge(p, request: Request) -> None:
    """Take one AI use from every quota that applies, atomically; 429 if any
    is exhausted. Called before any audio is accepted or any model call."""
    d = today()
    async with db.pool.acquire() as con, con.transaction():
        for subj, lim in _limits(p, request):
            used = await con.fetchval(
                """INSERT INTO ai_quota (day, subject, used) VALUES ($1,$2,1)
                   ON CONFLICT (day, subject) DO UPDATE SET used = ai_quota.used + 1
                   WHERE ai_quota.used < $3 RETURNING used""", d, subj, lim)
            if used is None or used > lim:
                more = "" if p.is_user else " Sign in for more."
                raise HTTPException(429, {"code": "quota", "message":
                                          f"That's all {lim} AI feedbacks for today.{more} Come back tomorrow."})


async def refund(p, request_ip_hash: str | None) -> None:
    """Give a use back when the failure was ours and nothing was spent."""
    subjects = [f"p:{p.id}"] + ([f"ip:{request_ip_hash}"] if request_ip_hash and not p.is_user else [])
    await db.pool.execute(
        "UPDATE ai_quota SET used = greatest(used - 1, 0) WHERE day=$1 AND subject = ANY($2::text[])",
        today(), subjects)


async def record(kind: str, principal_id: int | None, iph: str | None, *, input_tokens: int = 0,
                 output_tokens: int = 0, audio_seconds: float = 0.0, ok: bool = True) -> None:
    cost = (input_tokens * config.PRICE_INPUT_PER_MTOK + output_tokens * config.PRICE_OUTPUT_PER_MTOK) / 1e6
    d = today()
    row = await db.pool.fetchrow(
        """INSERT INTO ai_usage_daily (day, input_tokens, output_tokens, audio_seconds, calls, cost_usd)
           VALUES ($1,$2,$3,$4,1,$5)
           ON CONFLICT (day) DO UPDATE SET input_tokens = ai_usage_daily.input_tokens + EXCLUDED.input_tokens,
             output_tokens = ai_usage_daily.output_tokens + EXCLUDED.output_tokens,
             audio_seconds = ai_usage_daily.audio_seconds + EXCLUDED.audio_seconds,
             calls = ai_usage_daily.calls + 1, cost_usd = ai_usage_daily.cost_usd + EXCLUDED.cost_usd
           RETURNING cost_usd, audio_seconds""", d, input_tokens, output_tokens, audio_seconds, cost)
    await db.pool.execute(
        """INSERT INTO ai_usage_log (principal_id, ip_hash, kind, input_tokens, output_tokens, audio_seconds, ok)
           VALUES ($1,$2,$3,$4,$5,$6,$7)""",
        principal_id, iph, kind, input_tokens, output_tokens, audio_seconds, ok)
    frac = max(row["cost_usd"] / config.DAILY_BUDGET_USD if config.DAILY_BUDGET_USD > 0 else 1.0,
               row["audio_seconds"] / config.DAILY_AUDIO_SECONDS if config.DAILY_AUDIO_SECONDS > 0 else 1.0)
    for level in (50, 90, 100):
        if frac * 100 >= level:
            new = await db.pool.fetchval(
                "INSERT INTO budget_alerts (day, level) VALUES ($1,$2) ON CONFLICT DO NOTHING RETURNING 1", d, level)
            if new:
                msg = (f"CachAI: {level}% of today's AI budget used "
                       f"(${row['cost_usd']:.2f} of ${config.DAILY_BUDGET_USD:.2f}, "
                       f"{row['audio_seconds'] / 60:.0f} of {config.DAILY_AUDIO_SECONDS / 60:.0f} audio minutes)."
                       + (" AI is now off until 00:00 UTC." if level >= 100 else ""))
                log.warning(msg)
                asyncio.create_task(alert(msg))


def _post(url: str, payload: dict) -> None:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "cachai-alert"})
    with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - operator-configured URL
        r.read(1000)


async def alert(text: str) -> None:
    """POST {"text": ...} to ALERT_WEBHOOK_URL. For Telegram use
    https://api.telegram.org/bot<TOKEN>/sendMessage and set
    ALERT_TELEGRAM_CHAT_ID; chat_id is then added to the body."""
    if not config.ALERT_WEBHOOK_URL:
        return
    payload = {"text": text}
    if config.ALERT_TELEGRAM_CHAT_ID:
        payload["chat_id"] = config.ALERT_TELEGRAM_CHAT_ID
    try:
        await asyncio.to_thread(_post, config.ALERT_WEBHOOK_URL, payload)
    except Exception as e:
        log.error("budget alert webhook failed: %s", type(e).__name__)
