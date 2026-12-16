"""CachAI — Chilean Spanish speaking practice. FastAPI backend.

Every data route depends on auth.require(): it resolves the caller (account
session cookie or guest token) and all SQL is scoped to that owner id, so a
caller can never read or change another owner's rows; foreign ids are 404.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import random
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import account
import audio
import auth
import budget
import config
import db
import feedback
import pow as pow_check
import srs
import transcribe
from auth import Principal
from security import SecurityMiddleware, client_ip, ip_hash
from util import clean_text, find_existing

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("faster_whisper").setLevel(logging.WARNING)
log = logging.getLogger("api")

TOPIC_COOLDOWN = timedelta(days=7)
Mode = Literal["chileno", "neutral", "profesional"]
MAX_RETRIES = 2


async def janitor() -> None:
    """Retention and cleanup, every 10 minutes."""
    while True:
        try:
            async with db.pool.acquire() as con:
                await con.execute("DELETE FROM auth_sessions WHERE expires_at < now() "
                                  "OR last_seen_at < now() - make_interval(days => $1)", config.SESSION_IDLE_DAYS)
                await con.execute("DELETE FROM magic_tokens WHERE expires_at < now() - interval '1 day'")
                await con.execute("DELETE FROM oauth_states WHERE created_at < now() - interval '1 hour'")
                await con.execute("DELETE FROM pow_used WHERE expires_at < now()")
                await con.execute("DELETE FROM principals WHERE kind='guest' "
                                  "AND last_seen_at < now() - make_interval(days => $1)", config.GUEST_RETENTION_DAYS)
                await con.execute("DELETE FROM ai_usage_log WHERE at < now() - interval '30 days'")
                await con.execute("DELETE FROM ai_quota WHERE day < current_date - 2")
                await con.execute("DELETE FROM budget_alerts WHERE day < current_date - 7")
                await con.execute(
                    "UPDATE sessions SET status='error', error='The recording was never finished.' "
                    "WHERE status='recording' AND started_at < now() - interval '15 minutes'")
            audio.sweep()
        except Exception:
            log.exception("janitor run failed")
        await asyncio.sleep(600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.check()
    await db.init()
    # In-memory recording state does not survive a restart.
    await db.pool.execute(
        "UPDATE sessions SET status='error', error='Interrupted by a server restart. Please record again.' "
        "WHERE status IN ('recording','transcribing') OR (status='analyzing' AND transcript IS NULL)")
    await db.pool.execute(
        "UPDATE sessions SET status='error', error='Interrupted by a server restart. Try again.' "
        "WHERE status='analyzing'")
    audio.sweep(0)
    transcribe.warm()
    task = asyncio.create_task(janitor())
    yield
    task.cancel()
    await db.close()


# Production: no interactive docs, no schema endpoint.
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, debug=False)
app.add_middleware(SecurityMiddleware)
app.include_router(auth.router)
app.include_router(pow_check.router)
app.include_router(account.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Field names only, never echo the submitted values back.
    fields = sorted({".".join(str(p) for p in e.get("loc", [])[1:]) for e in exc.errors()})
    return JSONResponse({"detail": "Invalid request.", "fields": fields[:10]}, status_code=422)


Owner = Depends(auth.require)


# ── public ──────────────────────────────────────────────────────────────────
@app.get("/api/health")
async def health():
    await db.pool.fetchval("SELECT 1")
    return {"ok": True}


@app.get("/api/config")
async def public_config():
    ok, reason = await budget.ai_state()
    return {
        "ai": {"available": ok, "reason": reason, "message": budget.AI_OFF_MSG.get(reason) if reason else None},
        "auth": {"magic": config.MAGIC_ENABLED, "github": config.GITHUB_ENABLED},
        "limits": {"guest_daily": config.GUEST_AI_DAILY, "user_daily": config.USER_AI_DAILY,
                   "max_audio_s": config.MAX_AUDIO_SECONDS, "guest_list_max": config.GUEST_LIST_MAX_SIZE,
                   "guest_retention_days": config.GUEST_RETENTION_DAYS},
        "umami_website_id": config.UMAMI_WEBSITE_ID or None,
    }


@app.get("/api/legal/contact")
async def legal_contact(response: Response):
    """Operator contact for the legal pages. Not in the static HTML or the
    public repo; the e-mail is base64-encoded so naive harvesters that scan
    responses for addresses don't match it."""
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive, nosnippet"
    if not (config.CONTACT_NAME and config.CONTACT_STREET and config.CONTACT_CITY and config.CONTACT_EMAIL):
        raise HTTPException(404, "Contact details aren't configured.")
    return {"name": config.CONTACT_NAME, "street": config.CONTACT_STREET, "city": config.CONTACT_CITY,
            "country": config.CONTACT_COUNTRY,
            "email_b64": base64.b64encode(config.CONTACT_EMAIL.encode()).decode()}


# ── topics ──────────────────────────────────────────────────────────────────
TOPICS_SQL = """SELECT t.id, t.prompt, t.title, t.type, t.title_en, t.prompt_en, max(s.started_at) AS last_used
                FROM topic_cards t LEFT JOIN sessions s ON s.topic_card_id = t.id AND s.owner_id = $1
                GROUP BY t.id ORDER BY t.id"""


def topic_json(r) -> dict:
    return {"id": r["id"], "prompt": r["prompt"], "title": r["title"], "type": r["type"],
            "title_en": r["title_en"], "prompt_en": r["prompt_en"],
            "last_used": r["last_used"].isoformat() if r["last_used"] else None}


@app.get("/api/topics")
async def topics(p: Principal = Owner):
    return [topic_json(r) for r in await db.pool.fetch(TOPICS_SQL, p.id)]


@app.get("/api/topics/draw")
async def draw_topic(current: int | None = None, p: Principal = Owner):
    rows = [r for r in await db.pool.fetch(TOPICS_SQL, p.id) if r["id"] != current]
    if not rows:
        raise HTTPException(404, "no topics")
    cutoff = srs.now_utc() - TOPIC_COOLDOWN
    fresh = [r for r in rows if r["last_used"] is None or r["last_used"] < cutoff]
    pick = random.choice(fresh) if fresh else min(rows, key=lambda r: r["last_used"])
    return topic_json(pick)


# ── sessions: record → transcribe → feedback → save ────────────────────────
class NewSession(BaseModel):
    topic_card_id: int | None = None
    mode: Mode = "chileno"
    mime: str = Field(default="audio/webm", max_length=60)
    pow: pow_check.Solution | None = None


# sid → {"owner", "next_seq", "family", "iph", "bytes"}
_rec: dict[int, dict] = {}


def session_row_json(r) -> dict:
    fb = r["feedback_json"]
    if isinstance(fb, str):
        fb = json.loads(fb)
    if fb:
        fb = {"items": fb.get("items", [])}
    return {
        "id": r["id"], "status": r["status"], "mode": r["mode"],
        "topic": {"id": r["topic_card_id"], "prompt": r["prompt"], "title": r["title"], "type": r["type"]},
        "started_at": r["started_at"].isoformat(), "ended_at": r["ended_at"].isoformat() if r["ended_at"] else None,
        "duration_s": r["duration_s"], "transcript": r["transcript"], "live_transcript": r["live_transcript"],
        "feedback": fb, "error": r["error"], "group_id": r["group_id"],
        "can_retry": r["status"] == "error" and r["transcript"] is not None and r["retries"] < MAX_RETRIES,
    }


SESSION_SQL = """SELECT s.*, t.prompt, t.title, t.type FROM sessions s
                 LEFT JOIN topic_cards t ON t.id = s.topic_card_id"""


async def own_session(owner: int, sid: int, cols: str = "*"):
    r = await db.pool.fetchrow(f"SELECT {cols} FROM sessions WHERE id=$1 AND owner_id=$2", sid, owner)
    if r is None:
        raise HTTPException(404)
    return r


@app.post("/api/sessions")
async def create_session(body: NewSession, request: Request, p: Principal = Owner):
    family = audio.family_for_mime(body.mime)
    if family is None:
        raise HTTPException(415, "This audio format isn't supported. Use a recent Chrome, Firefox or Safari.")
    await budget.require_ai()
    if not p.is_user:
        await pow_check.verify(body.pow)
    # One recording at a time per owner: an unfinished earlier one is dropped.
    for sid, st in list(_rec.items()):
        if st["owner"] == p.id:
            _rec.pop(sid, None)
            transcribe.discard(sid)
            await db.pool.execute("UPDATE sessions SET status='error', error='Replaced by a new recording.' "
                                  "WHERE id=$1 AND status='recording'", sid)
    if transcribe.queued() >= config.MAX_QUEUED_JOBS:
        raise HTTPException(503, "The server is busy with other recordings. Try again in a minute.")
    if body.topic_card_id is not None and not await db.pool.fetchval(
            "SELECT 1 FROM topic_cards WHERE id=$1", body.topic_card_id):
        raise HTTPException(404, "unknown topic")
    await budget.charge(p, request)
    sid = await db.pool.fetchval(
        "INSERT INTO sessions (owner_id, topic_card_id, mode, audio_mime) VALUES ($1,$2,$3,$4) RETURNING id",
        p.id, body.topic_card_id, body.mode, body.mime)
    path = audio.new_path(family)
    path.write_bytes(b"")
    transcribe.register(sid, str(path), family)
    _rec[sid] = {"owner": p.id, "next_seq": 0, "family": family, "iph": ip_hash(client_ip(request)), "bytes": 0}
    return {"id": sid}


async def read_body_capped(request: Request, cap: int) -> bytes:
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > cap:
            raise HTTPException(413, "Upload chunk too large.")
    return bytes(buf)


@app.post("/api/sessions/{sid}/chunk")
async def upload_chunk(sid: int, seq: int, request: Request, p: Principal = Owner):
    st = _rec.get(sid)
    if st is None or st["owner"] != p.id:
        # Not yours, unknown, or no longer recording: indistinguishable.
        await own_session(p.id, sid, "id")
        raise HTTPException(409, "This recording is no longer accepting audio.")
    if seq < st["next_seq"]:
        return {"ok": True, "duplicate": True}
    if seq > st["next_seq"]:
        raise HTTPException(409, f"expected chunk {st['next_seq']}")
    data = await read_body_capped(request, config.MAX_CHUNK_BYTES)
    if seq == 0 and audio.sniff(data[:16]) != st["family"]:
        _rec.pop(sid, None)
        transcribe.discard(sid)
        await db.pool.execute("UPDATE sessions SET status='error', error='Not a supported audio file.' WHERE id=$1", sid)
        raise HTTPException(415, "That isn't a supported audio file.")
    if st["bytes"] + len(data) > config.MAX_AUDIO_BYTES:
        raise HTTPException(413, "Recording too large.")
    path = transcribe.path_of(sid)
    if path is None:
        raise HTTPException(409, "This recording is no longer accepting audio.")
    with open(path, "ab") as f:
        f.write(data)
    st["bytes"] += len(data)
    st["next_seq"] = seq + 1
    asyncio.create_task(transcribe.poke(sid))
    return {"ok": True}


class Finish(BaseModel):
    duration_s: float | None = Field(default=None, ge=0, le=3600)
    live_transcript: str | None = Field(default=None, max_length=4000)


async def process(sid: int, owner: int, iph: str | None) -> None:
    """Transcribe (audio is deleted inside transcribe.finish, also on error),
    then feedback. Errors stored for the user are generic."""
    try:
        text, spent, seconds = await transcribe.finish(sid)
    except transcribe.TooLong:
        await budget.record("transcribe", owner, iph, audio_seconds=config.MAX_AUDIO_SECONDS, ok=False)
        await db.pool.execute(
            "UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid,
            f"The recording is longer than {config.MAX_AUDIO_SECONDS:.0f} seconds. Please keep it shorter.")
        return
    except Exception:
        log.exception("transcription failed for session %s", sid)
        await db.pool.execute("UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid,
                              "We couldn't transcribe this recording. Please record again.")
        return
    log.info("session %s: %.1fs audio, whisper %.1fs", sid, seconds, spent)
    await budget.record("transcribe", owner, iph, audio_seconds=seconds, ok=True)
    await db.pool.execute("UPDATE sessions SET transcript=$2, duration_s=$3, status='analyzing' WHERE id=$1",
                          sid, text[: config.TRANSCRIPT_MAX_CHARS], round(seconds, 1))
    await run_feedback(sid, owner, iph)


async def run_feedback(sid: int, owner: int, iph: str | None) -> None:
    r = await db.pool.fetchrow(SESSION_SQL + " WHERE s.id=$1 AND s.owner_id=$2", sid, owner)
    ok, reason = await budget.ai_state()
    if not ok:
        await db.pool.execute("UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid, budget.AI_OFF_MSG[reason])
        return
    try:
        fb = await feedback.get_feedback(r["transcript"] or "", r["prompt"] or "", r["mode"])
        await budget.record("feedback", owner, iph, input_tokens=fb["usage"]["in"], output_tokens=fb["usage"]["out"])
        await db.pool.execute(
            "UPDATE sessions SET feedback_json=$2::jsonb, status='ready', error=NULL WHERE id=$1",
            sid, json.dumps({"items": fb["items"]}))
    except feedback.FeedbackError as e:
        await budget.record("feedback", owner, iph, input_tokens=e.usage["in"], output_tokens=e.usage["out"], ok=False)
        await db.pool.execute("UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid, str(e))
    except Exception:
        log.exception("feedback failed for session %s", sid)
        await db.pool.execute("UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid,
                              "The feedback failed. Try again.")


@app.post("/api/sessions/{sid}/finish")
async def finish_session(sid: int, body: Finish, p: Principal = Owner):
    r = await own_session(p.id, sid, "status")
    st = _rec.get(sid)
    if r["status"] != "recording" or st is None or st["owner"] != p.id:
        return {"ok": True}
    _rec.pop(sid, None)
    # duration_s here is only the client's claim, kept until the server has
    # measured the real length from the audio in process().
    await db.pool.execute(
        "UPDATE sessions SET status='transcribing', ended_at=now(), duration_s=$2, live_transcript=$3 WHERE id=$1",
        sid, body.duration_s, body.live_transcript)
    asyncio.create_task(process(sid, p.id, st["iph"]))
    return {"ok": True}


@app.post("/api/sessions/{sid}/retry")
async def retry_session(sid: int, request: Request, p: Principal = Owner):
    r = await own_session(p.id, sid, "status, transcript, retries")
    if r["status"] != "error":
        raise HTTPException(409, "nothing to retry")
    if r["transcript"] is None:
        raise HTTPException(409, "The audio of this recording is gone (we never keep it). Please record again.")
    if r["retries"] >= MAX_RETRIES:
        raise HTTPException(429, "This one has been retried enough. Please record again.")
    await budget.require_ai()
    await db.pool.execute("UPDATE sessions SET status='analyzing', error=NULL, retries=retries+1 WHERE id=$1", sid)
    asyncio.create_task(run_feedback(sid, p.id, ip_hash(client_ip(request))))
    return {"ok": True}


async def visible_cards(con, owner: int):
    return list(await con.fetch(
        f"SELECT c.id, c.owner_id, c.es, c.en, {srs.STATE} AS state {srs.FROM} WHERE {srs.VISIBLE}", owner))


@app.get("/api/sessions/{sid}")
async def get_session(sid: int, p: Principal = Owner):
    r = await db.pool.fetchrow(SESSION_SQL + " WHERE s.id=$1 AND s.owner_id=$2", sid, p.id)
    if r is None:
        raise HTTPException(404)
    out = session_row_json(r)
    if r["status"] == "ready" and out["feedback"]:
        async with db.pool.acquire() as con:
            cards = await visible_cards(con, p.id)
        for item in out["feedback"]["items"]:
            ex = find_existing(cards, item["es"], item["en"])
            item["existing_card_id"] = ex["id"] if ex else None
            item["existing_learned"] = bool(ex and ex["state"] == srs.REVIEW)
    if r["group_id"]:
        rows = await db.pool.fetch(
            f"""SELECT {srs.CARD_COLS} {srs.FROM} JOIN group_cards gc ON gc.card_id=c.id
                WHERE gc.group_id=$2 AND {srs.VISIBLE} ORDER BY gc.position""", p.id, r["group_id"])
        out["cards"] = [srs.card_json(x) for x in rows]
    return out


@app.delete("/api/sessions/{sid}")
async def delete_session(sid: int, p: Principal = Owner):
    await own_session(p.id, sid, "id")
    _rec.pop(sid, None)
    transcribe.discard(sid)
    await db.pool.execute("DELETE FROM sessions WHERE id=$1 AND owner_id=$2", sid, p.id)
    return {"ok": True}


class Save(BaseModel):
    selected: list[int] = Field(max_length=20)


MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


async def own_card_cap(con, p: Principal, adding: int) -> None:
    n = await con.fetchval("SELECT count(*) FROM cards WHERE owner_id=$1", p.id)
    cap = config.MAX_OWN_CARDS_USER if p.is_user else config.MAX_OWN_CARDS_GUEST
    if n + adding > cap:
        raise HTTPException(409, f"Your deck is full ({cap} own cards). Delete a list first.")


@app.post("/api/sessions/{sid}/save")
async def save_session(sid: int, body: Save, p: Principal = Owner):
    async with db.pool.acquire() as con, con.transaction():
        r = await con.fetchrow(SESSION_SQL + " WHERE s.id=$1 AND s.owner_id=$2 FOR UPDATE OF s", sid, p.id)
        if r is None:
            raise HTTPException(404)
        if r["status"] == "saved":
            return {"group_id": r["group_id"]}
        if r["status"] != "ready":
            raise HTTPException(409, "feedback not ready")
        fb = r["feedback_json"]
        if isinstance(fb, str):
            fb = json.loads(fb)
        items = [fb["items"][i] for i in sorted(set(body.selected)) if 0 <= i < len(fb["items"])]
        if not items:
            raise HTTPException(400, "select at least one word")
        await own_card_cap(con, p, len(items))
        local = r["started_at"].astimezone(srs.TZ)
        name = f"{r['title'] or 'Sesión'} · {local.day} {MONTHS[local.month - 1]}"
        gid = await con.fetchval(
            "INSERT INTO groups (owner_id, name, section, order_index) VALUES ($1,$2,'sessions',$3) RETURNING id",
            p.id, name, sid)
        cards = await visible_cards(con, p.id)
        linked, created = 0, 0
        for pos, it in enumerate(items):
            ex = find_existing(cards, it["es"], it["en"])
            if ex:
                cid = ex["id"]
                linked += 1
            else:
                cid = await con.fetchval(
                    """INSERT INTO cards (owner_id, es, en, word_type, example_es, example_en, is_chilenismo)
                       VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING id""",
                    p.id, it["es"], it["en"], it["word_type"], it["example_es"], it["example_en"], it["is_chilenismo"])
                cards.append({"id": cid, "owner_id": p.id, "es": it["es"], "en": it["en"], "state": 0})
                created += 1
            await con.execute(
                "INSERT INTO group_cards (group_id, card_id, position) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                gid, cid, pos)
        await con.execute("UPDATE sessions SET group_id=$2, status='saved' WHERE id=$1", sid, gid)
    return {"group_id": gid, "created": created, "linked": linked}


@app.get("/api/sessions")
async def list_sessions(p: Principal = Owner):
    rows = await db.pool.fetch(
        SESSION_SQL + " WHERE s.owner_id=$1 AND s.status <> 'recording' ORDER BY s.started_at DESC LIMIT 200", p.id)
    out = []
    for r in rows:
        fb = r["feedback_json"]
        if isinstance(fb, str):
            fb = json.loads(fb)
        out.append({
            "id": r["id"], "status": r["status"], "mode": r["mode"], "title": r["title"],
            "prompt": r["prompt"], "type": r["type"], "started_at": r["started_at"].isoformat(),
            "duration_s": r["duration_s"], "word_count": len(fb["items"]) if fb else 0,
            "group_id": r["group_id"],
        })
    return out


# ── stats ───────────────────────────────────────────────────────────────────
@app.get("/api/stats")
async def stats(p: Principal = Owner):
    tz = str(srs.TZ)
    async with db.pool.acquire() as con:
        days = await con.fetch(
            """SELECT DISTINCT ((ts AT TIME ZONE $1) - interval '4 hours')::date AS d FROM (
                 SELECT started_at AS ts FROM sessions WHERE owner_id=$2 AND status IN ('ready','saved')
                 UNION ALL SELECT reviewed_at FROM review_log WHERE owner_id=$2) x ORDER BY d DESC""", tz, p.id)
        start, _ = srs.day_bounds()
        today = start.astimezone(srs.TZ).date()
        dset = {r["d"] for r in days}
        streak = 0
        cur = today if today in dset else today - timedelta(days=1)
        while cur in dset:
            streak += 1
            cur -= timedelta(days=1)
        learned = await con.fetchval(
            f"SELECT count(*) {srs.FROM} WHERE {srs.VISIBLE} AND {srs.STATE} = 2", p.id)
        total = await con.fetchval(f"SELECT count(*) FROM cards c WHERE {srs.VISIBLE}", p.id)
        sessions = await con.fetchval(
            "SELECT count(*) FROM sessions WHERE owner_id=$1 AND status IN ('ready','saved')", p.id)
        c = await srs.counts(con, p.id)
        since = start - timedelta(days=12 * 7)
        act = await con.fetch(
            """WITH d AS (SELECT ((ts AT TIME ZONE $1) - interval '4 hours')::date AS d, kind FROM (
                   SELECT reviewed_at AS ts, 'review' AS kind FROM review_log WHERE owner_id=$3 AND reviewed_at >= $2
                   UNION ALL SELECT started_at, 'session' FROM sessions
                     WHERE owner_id=$3 AND status IN ('ready','saved') AND started_at >= $2) x)
               SELECT d, count(*) FILTER (WHERE kind='review') AS reviews,
                         count(*) FILTER (WHERE kind='session') AS sessions
               FROM d GROUP BY d ORDER BY d""", tz, since, p.id)
    return {"streak": streak, "practiced_today": today in dset, "learned": learned, "total_cards": total,
            "sessions": sessions, "due": c, "today": today.isoformat(),
            "activity": [{"d": r["d"].isoformat(), "reviews": r["reviews"], "sessions": r["sessions"]} for r in act]}


# ── groups ──────────────────────────────────────────────────────────────────
@app.get("/api/groups")
async def list_groups(p: Principal = Owner):
    rows = await db.pool.fetch(
        f"""SELECT g.id, g.name, g.section, g.order_index, count(gc.card_id) AS total,
                  count(*) FILTER (WHERE cs.state = 2) AS learned
           FROM groups g LEFT JOIN group_cards gc ON gc.group_id=g.id
           LEFT JOIN card_state cs ON cs.card_id=gc.card_id AND cs.owner_id=$1
           WHERE {srs.GROUP_VISIBLE}
           GROUP BY g.id
           ORDER BY g.section DESC, CASE WHEN g.section='topics' THEN g.order_index ELSE -g.order_index END""", p.id)
    return [dict(r) for r in rows]


async def visible_group(owner: int, gid: int):
    g = await db.pool.fetchrow(
        f"SELECT g.id, g.name, g.section, g.order_index, g.owner_id FROM groups g WHERE g.id=$2 AND {srs.GROUP_VISIBLE}",
        owner, gid)
    if g is None:
        raise HTTPException(404)
    return g


@app.get("/api/groups/{gid}")
async def get_group(gid: int, p: Principal = Owner):
    g = await visible_group(p.id, gid)
    rows = await db.pool.fetch(
        f"""SELECT {srs.CARD_COLS} {srs.FROM} JOIN group_cards gc ON gc.card_id=c.id
            WHERE gc.group_id=$2 AND {srs.VISIBLE} ORDER BY gc.position, c.id""", p.id, gid)
    session_id = await db.pool.fetchval("SELECT id FROM sessions WHERE group_id=$1 AND owner_id=$2", gid, p.id)
    return {"id": g["id"], "name": g["name"], "section": g["section"], "order_index": g["order_index"],
            "session_id": session_id, "cards": [srs.card_json(r) for r in rows]}


@app.delete("/api/groups/{gid}")
async def delete_group(gid: int, p: Principal = Owner):
    """Only your own AI lists can be deleted. Your cards that also belong to
    another of your groups stay; cards only in this list go with it."""
    async with db.pool.acquire() as con, con.transaction():
        g = await con.fetchrow("SELECT section FROM groups WHERE id=$1 AND owner_id=$2 FOR UPDATE", gid, p.id)
        if g is None:
            raise HTTPException(404)
        if g["section"] != "lists":
            raise HTTPException(400, "only your own lists can be deleted")
        ids = [r["card_id"] for r in await con.fetch("SELECT card_id FROM group_cards WHERE group_id=$1", gid)]
        await con.execute("DELETE FROM groups WHERE id=$1", gid)
        removed = await con.fetchval(
            """WITH d AS (DELETE FROM cards c WHERE c.id = ANY($1::int[]) AND c.owner_id = $2
                 AND NOT EXISTS (SELECT 1 FROM group_cards gc WHERE gc.card_id = c.id) RETURNING 1)
               SELECT count(*) FROM d""", ids, p.id)
    return {"ok": True, "cards_removed": removed, "cards_kept": len(ids) - removed}


# ── AI vocabulary lists ─────────────────────────────────────────────────────
class ListRequest(BaseModel):
    topic: str = Field(max_length=200)
    mode: Mode = "chileno"
    size: Literal[10, 20, 30, 50] = 20
    pow: pow_check.Solution | None = None


@app.post("/api/lists/generate")
async def generate_list(body: ListRequest, request: Request, p: Principal = Owner):
    topic = clean_text(body.topic)
    if not topic:
        raise HTTPException(400, "Describe the topic in a few words (up to 200 characters).")
    if not p.is_user and body.size > config.GUEST_LIST_MAX_SIZE:
        raise HTTPException(400, f"Guests can generate up to {config.GUEST_LIST_MAX_SIZE} words. Sign in for bigger lists.")
    await budget.require_ai()
    if not p.is_user:
        await pow_check.verify(body.pow)
    await budget.charge(p, request)
    iph = ip_hash(client_ip(request))
    try:
        out = await feedback.generate_list(topic, body.mode, body.size)
    except feedback.FeedbackError as e:
        await budget.record("list", p.id, iph, input_tokens=e.usage["in"], output_tokens=e.usage["out"], ok=False)
        raise HTTPException(502, str(e))
    await budget.record("list", p.id, iph, input_tokens=out["usage"]["in"], output_tokens=out["usage"]["out"])
    async with db.pool.acquire() as con:
        cards = await visible_cards(con, p.id)
    for it in out["items"]:
        ex = find_existing(cards, it["es"], it["en"])
        it["existing_card_id"] = ex["id"] if ex else None
        it["existing_learned"] = bool(ex and ex["state"] == srs.REVIEW)
    return {"name": out["name"], "items": out["items"]}


S120 = Field(max_length=120)
S400 = Field(default=None, max_length=400)


class NewListItem(BaseModel):
    es: str = S120
    en: str = S120
    de: str | None = Field(default=None, max_length=120)
    word_type: Literal["noun", "verb", "adjective", "adverb", "expression", "connector", "other"] | None = None
    example_es: str | None = S400
    example_en: str | None = S400
    example_de: str | None = S400
    is_chilenismo: bool = False


class NewList(BaseModel):
    name: str = Field(max_length=120)
    items: list[NewListItem] = Field(max_length=60)


@app.post("/api/lists")
async def create_list(body: NewList, p: Principal = Owner):
    name = clean_text(body.name)[:60]
    if not name:
        raise HTTPException(400, "Give the list a name.")
    for i in body.items:
        i.es, i.en = clean_text(i.es), clean_text(i.en)
        for f in ("de", "example_es", "example_en", "example_de"):
            setattr(i, f, clean_text(getattr(i, f)) or None)
    items = [i for i in body.items if i.es and i.en][:60]
    if not items:
        raise HTTPException(400, "Select at least one word.")
    async with db.pool.acquire() as con, con.transaction():
        await own_card_cap(con, p, len(items))
        nxt = await con.fetchval(
            "SELECT coalesce(max(order_index), 0) + 1 FROM groups WHERE section='lists' AND owner_id=$1", p.id)
        gid = await con.fetchval(
            "INSERT INTO groups (owner_id, name, section, order_index) VALUES ($1,$2,'lists',$3) RETURNING id",
            p.id, name, nxt)
        cards = await visible_cards(con, p.id)
        linked, created = 0, 0
        for pos, it in enumerate(items):
            ex = find_existing(cards, it.es, it.en)
            if ex:
                cid = ex["id"]
                linked += 1
                # Fill German in on your own cards only; seed cards are shared.
                await con.execute(
                    "UPDATE cards SET de = coalesce(de, $2), example_de = coalesce(example_de, $3) "
                    "WHERE id=$1 AND owner_id=$4", cid, it.de, it.example_de, p.id)
            else:
                cid = await con.fetchval(
                    """INSERT INTO cards (owner_id, es, en, de, word_type, example_es, example_en, example_de, is_chilenismo)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) RETURNING id""",
                    p.id, it.es.strip(), it.en.strip(), it.de, it.word_type, it.example_es, it.example_en,
                    it.example_de, it.is_chilenismo)
                cards.append({"id": cid, "owner_id": p.id, "es": it.es, "en": it.en, "state": 0})
                created += 1
            await con.execute(
                "INSERT INTO group_cards (group_id, card_id, position) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                gid, cid, pos)
    return {"group_id": gid, "created": created, "linked": linked}


class Known(BaseModel):
    known: bool


@app.post("/api/cards/{cid}/known")
async def mark_known(cid: int, body: Known, p: Principal = Owner):
    """The 'I know it' chip: graduates the card with an Easy review; un-pinning resets it to new."""
    async with db.pool.acquire() as con:
        row = await srs.fetch_card(con, p.id, cid)
        if row is None:
            raise HTTPException(404)
        if body.known and row["state"] != srs.REVIEW:
            await srs.review(con, p.id, cid, "easy")
        elif not body.known and row["state"] == srs.REVIEW:
            await srs.reset(con, p.id, cid)
        row = await srs.fetch_card(con, p.id, cid)
    return srs.card_json(row)


# ── study ───────────────────────────────────────────────────────────────────
@app.get("/api/study/next")
async def study_next(group_id: int | None = None, p: Principal = Owner):
    if group_id is not None:
        await visible_group(p.id, group_id)
    async with db.pool.acquire() as con:
        return await srs.next_card(con, p.id, group_id)


class ReviewIn(BaseModel):
    card_id: int
    rating: Literal["again", "hard", "good", "easy"]
    duration_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    group_id: int | None = None


@app.post("/api/study/review")
async def study_review(body: ReviewIn, p: Principal = Owner):
    if body.group_id is not None:
        await visible_group(p.id, body.group_id)
    async with db.pool.acquire() as con:
        try:
            await srs.review(con, p.id, body.card_id, body.rating, body.duration_ms)
        except KeyError:
            raise HTTPException(404)
        return await srs.next_card(con, p.id, body.group_id)


# ── settings ────────────────────────────────────────────────────────────────
@app.get("/api/settings")
async def get_settings(p: Principal = Owner):
    async with db.pool.acquire() as con:
        return {"new_per_day": await srs.new_limit(con, p.id)}


class SettingsIn(BaseModel):
    new_per_day: int = Field(ge=0, le=500)


@app.put("/api/settings")
async def put_settings(body: SettingsIn, p: Principal = Owner):
    await db.pool.execute(
        "INSERT INTO user_settings (owner_id, key, value) VALUES ($1, 'new_per_day', $2::jsonb) "
        "ON CONFLICT (owner_id, key) DO UPDATE SET value=EXCLUDED.value", p.id, json.dumps(body.new_per_day))
    return {"new_per_day": body.new_per_day}
