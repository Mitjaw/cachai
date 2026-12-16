"""Identity: guests, accounts, server-side sessions, magic links, GitHub OAuth.

No passwords are stored. An account is an email address (magic link) and/or
a GitHub id. Guests are anonymous principals identified by a signed token the
browser keeps in localStorage and sends as X-Guest-Token.
"""
from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import re
import secrets
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

import config
import db
import mailer
from security import hmac_hex, limit, sha256

log = logging.getLogger("auth")
router = APIRouter()

SESSION_COOKIE = "__Host-cachai_session"
OAUTH_COOKIE = "__Host-cachai_oauth"
EMAIL_RE = re.compile(r"^[^@\s<>()\[\],;:\"]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,63}$")


@dataclass
class Principal:
    id: int
    kind: str                 # 'guest' | 'user'
    email: str | None = None
    via_cookie: bool = False
    session_hash: bytes | None = None
    csrf: str | None = None

    @property
    def is_user(self) -> bool:
        return self.kind == "user"


def now() -> datetime:
    return datetime.now(timezone.utc)


# ── guest tokens ────────────────────────────────────────────────────────────
def make_guest_token(pid: int) -> str:
    nonce = secrets.token_urlsafe(12)
    return f"g1.{pid}.{nonce}.{hmac_hex('guest', str(pid), nonce)}"


def parse_guest_token(token: str | None) -> int | None:
    if not token or len(token) > 200:
        return None
    parts = token.split(".")
    if len(parts) != 4 or parts[0] != "g1" or not parts[1].isdigit():
        return None
    if not hmac.compare_digest(parts[3], hmac_hex("guest", parts[1], parts[2])):
        return None
    return int(parts[1])


async def guest_from_token(token: str | None) -> Principal | None:
    pid = parse_guest_token(token)
    if pid is None:
        return None
    row = await db.pool.fetchrow(
        """UPDATE principals SET last_seen_at = now() WHERE id=$1 AND kind='guest'
           RETURNING id""", pid)
    return Principal(id=row["id"], kind="guest") if row else None


# ── resolving the caller ────────────────────────────────────────────────────
async def resolve(request: Request) -> Principal | None:
    if hasattr(request.state, "principal"):
        return request.state.principal
    p: Principal | None = None
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie and len(cookie) < 200:
        h = sha256(cookie)
        row = await db.pool.fetchrow(
            """UPDATE auth_sessions s SET last_seen_at = now()
               FROM principals p
               WHERE s.id_hash=$1 AND p.id = s.principal_id AND s.expires_at > now()
                 AND s.last_seen_at > now() - make_interval(days => $2)
               RETURNING p.id, p.kind, p.email, s.csrf_token""", h, config.SESSION_IDLE_DAYS)
        if row:
            p = Principal(id=row["id"], kind=row["kind"], email=row["email"], via_cookie=True,
                          session_hash=h, csrf=row["csrf_token"])
            await db.pool.execute("UPDATE principals SET last_seen_at=now() WHERE id=$1", row["id"])
    if p is None:
        p = await guest_from_token(request.headers.get("x-guest-token"))
    request.state.principal = p
    return p


async def require(request: Request) -> Principal:
    """Every data route depends on this. Cookie-authenticated state changes
    must also carry the session's CSRF token (synchronizer token pattern);
    guest requests authenticate with a header, which a cross-site form or
    image can't send, so they are not CSRF-able."""
    p = await resolve(request)
    if p is None:
        raise HTTPException(401, "Not signed in.")
    if p.via_cookie and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.headers.get("x-csrf-token", "")
        if not p.csrf or not hmac.compare_digest(sent, p.csrf):
            raise HTTPException(403, "Missing or invalid CSRF token. Reload the page.")
    return p


async def require_user(request: Request) -> Principal:
    p = await require(request)
    if not p.is_user:
        raise HTTPException(403, "This needs an account.")
    return p


# ── sessions ────────────────────────────────────────────────────────────────
async def start_session(request: Request, response: Response, principal_id: int) -> None:
    """Always a fresh session id on login (no fixation). The session the
    browser had before, if any, is destroyed on the server."""
    old = request.cookies.get(SESSION_COOKIE)
    if old and len(old) < 200:
        await db.pool.execute("DELETE FROM auth_sessions WHERE id_hash=$1", sha256(old))
    sid = secrets.token_urlsafe(32)
    await db.pool.execute(
        """INSERT INTO auth_sessions (id_hash, principal_id, csrf_token, expires_at)
           VALUES ($1,$2,$3, now() + make_interval(days => $4))""",
        sha256(sid), principal_id, secrets.token_urlsafe(32), config.SESSION_ABSOLUTE_DAYS)
    response.set_cookie(SESSION_COOKIE, sid, max_age=config.SESSION_ABSOLUTE_DAYS * 86400,
                        path="/", secure=True, httponly=True, samesite="lax")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


async def upsert_user_by_email(email: str) -> int:
    return await db.pool.fetchval(
        """INSERT INTO principals (kind, email) VALUES ('user', $1)
           ON CONFLICT (email) DO UPDATE SET last_seen_at = now() RETURNING id""", email)


# ── routes: guests and "who am I" ───────────────────────────────────────────
@router.post("/api/guest")
async def create_guest(request: Request):
    limit(request, "guest", config.RATE_GUEST_PER_HOUR_IP, 3600)
    pid = await db.pool.fetchval("INSERT INTO principals (kind) VALUES ('guest') RETURNING id")
    return {"guest_token": make_guest_token(pid)}


@router.get("/api/me")
async def me(request: Request):
    import budget  # local import: budget imports auth for types
    p = await resolve(request)
    if p is None:
        return {"kind": None}
    q = await budget.quota_status(p, request)
    return {"kind": p.kind, "email": p.email, "csrf": p.csrf if p.via_cookie else None, "quota": q}


# ── magic links ─────────────────────────────────────────────────────────────
class MagicIn(BaseModel):
    email: str = Field(max_length=254)


GENERIC_SENT = {"ok": True, "message": "If that address can receive email, a sign-in link is on its way. "
                                      "It works once and expires in 15 minutes."}


@router.post("/api/auth/magic", status_code=202)
async def magic_request(body: MagicIn, request: Request, tasks: BackgroundTasks):
    if not config.MAGIC_ENABLED:
        raise HTTPException(503, "Email sign-in isn't set up on this server.")
    limit(request, "magic-ip", config.RATE_MAGIC_PER_HOUR_IP, 3600)
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "That doesn't look like an email address.")
    # Same answer whether or not an account exists, and whether or not the
    # per-address limit was hit, so the response reveals nothing.
    from security import limiter
    if not limiter.hit(f"magic-email:{hmac_hex('em', email, n=24)}", config.RATE_MAGIC_PER_HOUR_EMAIL, 3600):
        return GENERIC_SENT
    token = secrets.token_urlsafe(32)
    await db.pool.execute(
        "INSERT INTO magic_tokens (token_hash, email, expires_at) VALUES ($1,$2, now() + make_interval(mins => $3))",
        sha256(token), email, config.MAGIC_LINK_TTL_MIN)
    # The token rides in the URL fragment: never sent to any server, so it
    # can't end up in access logs or Referer headers. The page asks for a
    # click before redeeming it, so link scanners can't burn it.
    link = f"{config.PUBLIC_ORIGIN}/auth/verify#token={token}"
    tasks.add_task(mailer.send_magic_link, email, link)
    return GENERIC_SENT


class VerifyIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)


@router.post("/api/auth/verify")
async def magic_verify(body: VerifyIn, request: Request, response: Response):
    limit(request, "verify", config.RATE_VERIFY_PER_HOUR_IP, 3600)
    email = await db.pool.fetchval(
        """UPDATE magic_tokens SET used_at = now()
           WHERE token_hash=$1 AND used_at IS NULL AND expires_at > now() RETURNING email""",
        sha256(body.token))
    if email is None:
        raise HTTPException(400, "This sign-in link is invalid, already used or expired. Request a new one.")
    await db.pool.execute("DELETE FROM magic_tokens WHERE email=$1 AND used_at IS NULL", email)
    pid = await upsert_user_by_email(email)
    await start_session(request, response, pid)
    return {"ok": True}


# ── logout ──────────────────────────────────────────────────────────────────
@router.post("/api/auth/logout")
async def logout(request: Request, response: Response):
    p = await require(request)
    if p.session_hash:
        await db.pool.execute("DELETE FROM auth_sessions WHERE id_hash=$1", p.session_hash)
    clear_session_cookie(response)
    return {"ok": True}


@router.post("/api/auth/logout-all")
async def logout_all(request: Request, response: Response):
    p = await require_user(request)
    n = await db.pool.execute("DELETE FROM auth_sessions WHERE principal_id=$1", p.id)
    clear_session_cookie(response)
    return {"ok": True, "ended": int(n.split()[-1])}


# ── GitHub OAuth (authorization code + PKCE + state bound to a cookie) ──────
def _redirect_uri() -> str:
    return f"{config.PUBLIC_ORIGIN}/api/auth/github/callback"


@router.get("/api/auth/github/start")
async def github_start(request: Request):
    if not config.GITHUB_ENABLED:
        raise HTTPException(404)
    limit(request, "gh-start", 20, 3600)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(sha256(verifier)).rstrip(b"=").decode()
    await db.pool.execute("INSERT INTO oauth_states (state_hash, verifier) VALUES ($1,$2)", sha256(state), verifier)
    q = urllib.parse.urlencode({
        "client_id": config.GITHUB_CLIENT_ID, "redirect_uri": _redirect_uri(),
        "scope": "read:user user:email", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "allow_signup": "true",
    })
    resp = RedirectResponse(f"https://github.com/login/oauth/authorize?{q}", status_code=302)
    resp.set_cookie(OAUTH_COOKIE, state, max_age=600, path="/", secure=True, httponly=True, samesite="lax")
    return resp


def _http_json(url: str, data: dict | None = None, token: str | None = None) -> dict | list:
    headers = {"Accept": "application/json", "User-Agent": "cachai-oauth"}
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - fixed https URLs
        return json.loads(r.read(1_000_000))


@router.get("/api/auth/github/callback")
async def github_callback(request: Request, code: str = "", state: str = ""):
    fail = RedirectResponse("/?signin_error=1", status_code=302)
    fail.delete_cookie(OAUTH_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    if not config.GITHUB_ENABLED:
        raise HTTPException(404)
    limit(request, "gh-cb", 30, 3600)
    cookie = request.cookies.get(OAUTH_COOKIE, "")
    if not code or not state or len(code) > 200 or len(state) > 100 or not hmac.compare_digest(cookie, state):
        return fail
    verifier = await db.pool.fetchval(
        "DELETE FROM oauth_states WHERE state_hash=$1 AND created_at > now() - interval '10 minutes' RETURNING verifier",
        sha256(state))
    if verifier is None:
        return fail
    try:
        tok = await asyncio.to_thread(_http_json, "https://github.com/login/oauth/access_token", {
            "client_id": config.GITHUB_CLIENT_ID, "client_secret": config.GITHUB_CLIENT_SECRET,
            "code": code, "redirect_uri": _redirect_uri(), "code_verifier": verifier})
        access = tok.get("access_token") if isinstance(tok, dict) else None
        if not access:
            return fail
        user = await asyncio.to_thread(_http_json, "https://api.github.com/user", None, access)
        emails = await asyncio.to_thread(_http_json, "https://api.github.com/user/emails", None, access)
    except Exception as e:  # network, HTTP error, bad JSON
        log.warning("github oauth exchange failed: %s", type(e).__name__)
        return fail
    gh_id = user.get("id") if isinstance(user, dict) else None
    email = next((e["email"].lower() for e in emails if isinstance(e, dict)
                  and e.get("primary") and e.get("verified") and e.get("email")), None) if isinstance(emails, list) else None
    if not isinstance(gh_id, int):
        return fail
    async with db.pool.acquire() as con, con.transaction():
        pid = await con.fetchval("SELECT id FROM principals WHERE github_id=$1", gh_id)
        if pid is None and email:
            # A verified GitHub email that matches an existing account links to it.
            pid = await con.fetchval(
                "UPDATE principals SET github_id=$2 WHERE email=$1 AND kind='user' AND github_id IS NULL RETURNING id",
                email, gh_id)
        if pid is None:
            taken = email and await con.fetchval("SELECT 1 FROM principals WHERE email=$1", email)
            pid = await con.fetchval(
                "INSERT INTO principals (kind, email, github_id) VALUES ('user', $1, $2) RETURNING id",
                None if taken else email, gh_id)
    ok = RedirectResponse("/?signedin=1", status_code=302)
    ok.delete_cookie(OAUTH_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    await start_session(request, ok, pid)
    return ok
