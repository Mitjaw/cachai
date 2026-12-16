"""Self-hosted proof-of-work anti-bot check (ALTCHA protocol, SHA-256).

Chosen over Cloudflare Turnstile: no third-party script, no data leaves the
site, nothing is read from or stored on the device beyond what the page
computes itself, so no consent question under §25 TDDDG. The client finds n
with sha256(salt + n) == challenge; the server verifies with an HMAC, an
expiry baked into the salt, and a single-use record.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

import config
import db
from security import hmac_hex, limit

router = APIRouter()


@router.get("/api/pow/challenge")
async def challenge(request: Request):
    limit(request, "pow", config.RATE_POW_PER_HOUR_IP, 3600)
    expires = int(time.time()) + config.POW_TTL_S
    salt = f"{secrets.token_hex(12)}?expires={expires}"
    number = secrets.randbelow(config.POW_MAX_NUMBER)
    ch = hashlib.sha256(f"{salt}{number}".encode()).hexdigest()
    return {"algorithm": "SHA-256", "challenge": ch, "salt": salt, "maxnumber": config.POW_MAX_NUMBER,
            "signature": hmac_hex("pow", ch)}


class Solution(BaseModel):
    algorithm: str = Field(max_length=10)
    challenge: str = Field(min_length=64, max_length=64)
    salt: str = Field(max_length=80)
    number: int = Field(ge=0)
    signature: str = Field(max_length=64)


async def verify(sol: Solution | None) -> None:
    """Raises 403 unless the solution is genuine, unexpired and unused."""
    bad = HTTPException(403, "The anti-bot check failed. Reload the page and try again.")
    if sol is None or sol.algorithm != "SHA-256" or sol.number > config.POW_MAX_NUMBER:
        raise bad
    if not hmac.compare_digest(sol.signature, hmac_hex("pow", sol.challenge)):
        raise bad
    if hashlib.sha256(f"{sol.salt}{sol.number}".encode()).hexdigest() != sol.challenge:
        raise bad
    try:
        expires = int(sol.salt.split("?expires=", 1)[1])
    except (IndexError, ValueError):
        raise bad
    if expires < time.time():
        raise bad
    fresh = await db.pool.fetchval(
        "INSERT INTO pow_used (challenge, expires_at) VALUES ($1, to_timestamp($2)) ON CONFLICT DO NOTHING RETURNING 1",
        sol.challenge, expires)
    if not fresh:
        raise bad
