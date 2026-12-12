"""CachAI — Chilean Spanish speaking practice. FastAPI backend."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import random
import re
import shutil
import subprocess
import unicodedata
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

import db
import feedback
import srs
import transcribe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("api")

AUDIO_DIR = Path(os.environ.get("AUDIO_DIR", "/data/audio"))
SEED_DIR = Path(__file__).parent / "seed"
MAX_SESSION_BYTES = 8 * 1024 * 1024  # 90 s at 48 kbps is ~540 KB; generous for AAC
TOPIC_COOLDOWN = timedelta(days=7)
MODES = ("chileno", "neutral", "profesional")


# ── seed ────────────────────────────────────────────────────────────────────
async def load_seed():
    """Idempotent: content is refreshed from the JSON, FSRS state never touched.
    Skipped when the seed files are unchanged since the last load (upserts
    would otherwise burn ~800 serial ids per restart)."""
    digest = hashlib.sha256(b"".join(
        p.read_bytes() for p in (SEED_DIR / "topics.json", SEED_DIR / "groups.json") if p.exists()
    )).hexdigest()
    async with db.pool.acquire() as con, con.transaction():
        if await con.fetchval("SELECT value FROM settings WHERE key='seed_hash'") == json.dumps(digest):
            return
        await con.execute(
            "INSERT INTO settings (key, value) VALUES ('seed_hash', $1::jsonb) "
            "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", json.dumps(digest))
        topics = SEED_DIR / "topics.json"
        if topics.exists():
            for t in json.loads(topics.read_text()):
                await con.execute(
                    """INSERT INTO topic_cards (prompt, type, title, title_en, prompt_en) VALUES ($1,$2,$3,$4,$5)
                       ON CONFLICT (prompt) DO UPDATE SET type=EXCLUDED.type, title=EXCLUDED.title,
                         title_en=EXCLUDED.title_en, prompt_en=EXCLUDED.prompt_en""",
                    t["prompt"], t["type"], t["title"], t.get("title_en"), t.get("prompt_en"),
                )
        groups = SEED_DIR / "groups.json"
        if not groups.exists():
            return
        seed_groups = json.loads(groups.read_text())
        # Topic groups no longer in the seed go away (session groups are never
        # touched); their memberships cascade.
        await con.execute(
            "DELETE FROM groups WHERE section='topics' AND NOT (seed_key = ANY($1::text[]))",
            [g["key"] for g in seed_groups])
        for g in seed_groups:
            gid = await con.fetchval(
                """INSERT INTO groups (name, section, order_index, seed_key) VALUES ($1,'topics',$2,$3)
                   ON CONFLICT (seed_key) DO UPDATE SET name=EXCLUDED.name, order_index=EXCLUDED.order_index
                   RETURNING id""",
                g["name"], g["order_index"], g["key"],
            )
            kept = []
            for pos, w in enumerate(g["words"]):
                key = f"{norm_es(w['es'])}|{w['en'].strip().lower()}"
                cid = await con.fetchval(
                    """INSERT INTO cards (es, en, word_type, example_es, example_en, is_chilenismo, seed_key)
                       VALUES ($1,$2,$3,$4,$5,$6,$7)
                       ON CONFLICT (seed_key) DO UPDATE SET es=EXCLUDED.es, en=EXCLUDED.en,
                         word_type=EXCLUDED.word_type, example_es=EXCLUDED.example_es,
                         example_en=EXCLUDED.example_en, is_chilenismo=EXCLUDED.is_chilenismo
                       RETURNING id""",
                    w["es"], w["en"], w.get("word_type"), w.get("example_es"), w.get("example_en"),
                    bool(w.get("is_chilenismo")), key,
                )
                await con.execute(
                    """INSERT INTO group_cards (group_id, card_id, position) VALUES ($1,$2,$3)
                       ON CONFLICT (group_id, card_id) DO UPDATE SET position=EXCLUDED.position""",
                    gid, cid, pos,
                )
                kept.append(cid)
            await con.execute(
                "DELETE FROM group_cards WHERE group_id=$1 AND NOT (card_id = ANY($2::int[]))", gid, kept)
        # Seed cards left in no group are dropped unless they carry progress
        # (reviews) - learning state is never thrown away by a reseed.
        await con.execute(
            """DELETE FROM cards c WHERE c.seed_key IS NOT NULL AND c.reps = 0 AND c.state = 0
                 AND NOT EXISTS (SELECT 1 FROM group_cards gc WHERE gc.card_id = c.id)
                 AND NOT EXISTS (SELECT 1 FROM review_log r WHERE r.card_id = c.id)""")


@asynccontextmanager
async def lifespan(app: FastAPI):
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    await db.init()
    async with db.pool.acquire() as con:
        await con.execute("ALTER TABLE topic_cards ADD COLUMN IF NOT EXISTS title text")
        # What the browser actually delivered (track settings, recorder mime/bitrate).
        await con.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS audio_info jsonb")
        # Sessions interrupted by a restart can't resume their in-memory state.
        await con.execute(
            "UPDATE sessions SET status='error', error='Interrupted by a server restart' "
            "WHERE status IN ('transcribing','analyzing')"
        )
    await load_seed()
    transcribe.warm()
    yield


app = FastAPI(lifespan=lifespan)


# ── helpers ─────────────────────────────────────────────────────────────────
ARTICLES = re.compile(r"^(el|la|los|las|un|una|unos|unas)\s+")
STOP_EN = {"to", "a", "an", "the", "be", "of", "sth", "sb", "something", "someone", "one's", "oneself", "get", "for"}


def norm_es(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower().strip()
    s = re.sub(r"[¡!¿?.,;:\"'()…]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return ARTICLES.sub("", s)


def en_tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z']+", s.lower()) if t not in STOP_EN}


def find_existing(cards: list, es: str, en: str):
    """Same Spanish word and an overlapping English meaning → same card.
    Same word with an unrelated gloss is a different meaning (polysemy) and
    gets its own card."""
    key = norm_es(es)
    toks = en_tokens(en)
    same_word = [c for c in cards if norm_es(c["es"]) == key]
    for c in same_word:
        if not toks or not en_tokens(c["en"]) or toks & en_tokens(c["en"]):
            return c
    return None


def mime_ext(mime: str) -> str:
    m = (mime or "").lower()
    if "mp4" in m or "aac" in m or "m4a" in m:
        return "m4a"
    if "ogg" in m:
        return "ogg"
    return "webm"


def session_row_json(r) -> dict:
    fb = r["feedback_json"]
    if isinstance(fb, str):
        fb = json.loads(fb)
    return {
        "id": r["id"], "status": r["status"], "mode": r["mode"],
        "topic": {"id": r["topic_card_id"], "prompt": r["prompt"], "title": r["title"], "type": r["type"]},
        "started_at": r["started_at"].isoformat(), "ended_at": r["ended_at"].isoformat() if r["ended_at"] else None,
        "duration_s": r["duration_s"], "transcript": r["transcript"], "live_transcript": r["live_transcript"],
        "feedback": fb, "error": r["error"], "group_id": r["group_id"],
        "has_audio": bool(r["audio_path"]),
    }


SESSION_SQL = """SELECT s.*, t.prompt, t.title, t.type FROM sessions s
                 LEFT JOIN topic_cards t ON t.id = s.topic_card_id"""


# ── topics ──────────────────────────────────────────────────────────────────
@app.get("/api/health")
async def health():
    return {"ok": True, "whisper": transcribe.MODEL_NAME, "llm": feedback.MODEL,
            "llm_key": bool(os.environ.get("ANTHROPIC_API_KEY"))}


TOPICS_SQL = """SELECT t.id, t.prompt, t.title, t.type, t.title_en, t.prompt_en, max(s.started_at) AS last_used
                FROM topic_cards t LEFT JOIN sessions s ON s.topic_card_id = t.id
                GROUP BY t.id ORDER BY t.id"""


def topic_json(r) -> dict:
    return {"id": r["id"], "prompt": r["prompt"], "title": r["title"], "type": r["type"],
            "title_en": r["title_en"], "prompt_en": r["prompt_en"],
            "last_used": r["last_used"].isoformat() if r["last_used"] else None}


@app.get("/api/topics")
async def topics():
    return [topic_json(r) for r in await db.pool.fetch(TOPICS_SQL)]


@app.get("/api/topics/draw")
async def draw_topic(current: int | None = None):
    """A topic used (recorded) in the last 7 days is not drawn again. If every
    topic was used in that window, the least recently used one comes up. The
    card on screen right now is never drawn twice in a row."""
    rows = [r for r in await db.pool.fetch(TOPICS_SQL) if r["id"] != current]
    if not rows:
        raise HTTPException(404, "no topics")
    cutoff = srs.now_utc() - TOPIC_COOLDOWN
    fresh = [r for r in rows if r["last_used"] is None or r["last_used"] < cutoff]
    if fresh:
        pick = random.choice(fresh)
    else:
        pick = min(rows, key=lambda r: r["last_used"])
    return topic_json(pick)


# ── sessions: record → transcribe → feedback → save ────────────────────────
class NewSession(BaseModel):
    topic_card_id: int | None = None
    mode: str = "chileno"
    mime: str = "audio/webm"
    audio_info: dict | None = None


@app.post("/api/sessions")
async def create_session(body: NewSession):
    if body.mode not in MODES:
        raise HTTPException(400, "unknown mode")
    sid = await db.pool.fetchval(
        "INSERT INTO sessions (topic_card_id, mode, audio_mime, audio_info) VALUES ($1,$2,$3,$4::jsonb) RETURNING id",
        body.topic_card_id, body.mode, body.mime, json.dumps(body.audio_info) if body.audio_info else None,
    )
    path = AUDIO_DIR / f"{sid}.{mime_ext(body.mime)}"
    path.write_bytes(b"")
    await db.pool.execute("UPDATE sessions SET audio_path=$2 WHERE id=$1", sid, path.name)
    return {"id": sid}


_next_seq: dict[int, int] = {}


@app.post("/api/sessions/{sid}/chunk")
async def upload_chunk(sid: int, seq: int, request: Request):
    r = await db.pool.fetchrow("SELECT status, audio_path FROM sessions WHERE id=$1", sid)
    if r is None:
        raise HTTPException(404)
    if r["status"] != "recording":
        raise HTTPException(409, "session is not recording")
    expected = _next_seq.get(sid, 0)
    if seq < expected:
        return {"ok": True, "duplicate": True}
    if seq > expected:
        raise HTTPException(409, f"expected chunk {expected}")
    data = await request.body()
    path = AUDIO_DIR / r["audio_path"]
    if path.stat().st_size + len(data) > MAX_SESSION_BYTES:
        raise HTTPException(413, "recording too large")
    with open(path, "ab") as f:
        f.write(data)
    _next_seq[sid] = seq + 1
    asyncio.create_task(transcribe.poke(sid, str(path)))
    return {"ok": True}


class Finish(BaseModel):
    duration_s: float | None = None
    live_transcript: str | None = None


def remux(path: Path) -> None:
    """MediaRecorder writes a stream with no duration or seek index (WebM) or
    a chain of fragments (MP4), so players can't show the length or seek.
    Copy the packets into a proper container: `-c copy`, no re-encoding, the
    audio is bit-for-bit what the phone recorded. On any failure the
    original file stays."""
    tmp = path.with_suffix(".remux" + path.suffix)
    args = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(path), "-map", "0:a", "-c", "copy"]
    if path.suffix == ".m4a":
        args += ["-movflags", "+faststart"]
    try:
        subprocess.run(args + [str(tmp)], check=True, timeout=60, capture_output=True)
        if tmp.stat().st_size > 0:
            shutil.move(tmp, path)
    except Exception as e:
        log.warning("remux of %s failed, keeping the original: %s", path.name, e)
        tmp.unlink(missing_ok=True)


async def process(sid: int):
    r = await db.pool.fetchrow(SESSION_SQL + " WHERE s.id=$1", sid)
    path = AUDIO_DIR / r["audio_path"]
    try:
        text, spent = await transcribe.finish(sid, str(path))
        await asyncio.to_thread(remux, path)
        log.info("session %s: whisper total %.1fs", sid, spent)
        await db.pool.execute("UPDATE sessions SET transcript=$2, status='analyzing' WHERE id=$1", sid, text)
    except Exception as e:
        log.exception("transcription failed")
        await db.pool.execute("UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid,
                              f"Transcription failed: {e}")
        return
    await run_feedback(sid)


async def run_feedback(sid: int):
    r = await db.pool.fetchrow(SESSION_SQL + " WHERE s.id=$1", sid)
    try:
        fb = await feedback.get_feedback(r["transcript"] or "", r["prompt"] or "", r["mode"])
        await db.pool.execute(
            "UPDATE sessions SET feedback_json=$2::jsonb, status='ready', error=NULL WHERE id=$1",
            sid, json.dumps(fb),
        )
    except feedback.FeedbackError as e:
        await db.pool.execute("UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid, str(e))
    except Exception as e:
        log.exception("feedback failed")
        await db.pool.execute("UPDATE sessions SET status='error', error=$2 WHERE id=$1", sid,
                              f"Feedback failed: {e}")


@app.post("/api/sessions/{sid}/finish")
async def finish_session(sid: int, body: Finish):
    r = await db.pool.fetchrow("SELECT status FROM sessions WHERE id=$1", sid)
    if r is None:
        raise HTTPException(404)
    if r["status"] != "recording":
        return {"ok": True}
    await db.pool.execute(
        """UPDATE sessions SET status='transcribing', ended_at=now(), duration_s=$2, live_transcript=$3
           WHERE id=$1""",
        sid, body.duration_s, body.live_transcript,
    )
    _next_seq.pop(sid, None)
    asyncio.create_task(process(sid))
    return {"ok": True}


@app.post("/api/sessions/{sid}/retry")
async def retry_session(sid: int):
    r = await db.pool.fetchrow("SELECT status, transcript FROM sessions WHERE id=$1", sid)
    if r is None:
        raise HTTPException(404)
    if r["status"] != "error":
        raise HTTPException(409, "nothing to retry")
    if r["transcript"] is None:
        await db.pool.execute("UPDATE sessions SET status='transcribing', error=NULL WHERE id=$1", sid)
        asyncio.create_task(process(sid))
    else:
        await db.pool.execute("UPDATE sessions SET status='analyzing', error=NULL WHERE id=$1", sid)
        asyncio.create_task(run_feedback(sid))
    return {"ok": True}


@app.get("/api/sessions/{sid}")
async def get_session(sid: int):
    r = await db.pool.fetchrow(SESSION_SQL + " WHERE s.id=$1", sid)
    if r is None:
        raise HTTPException(404)
    out = session_row_json(r)
    if r["status"] == "ready" and out["feedback"]:
        cards = await db.pool.fetch("SELECT id, es, en, state FROM cards")
        for item in out["feedback"]["items"]:
            ex = find_existing(cards, item["es"], item["en"])
            item["existing_card_id"] = ex["id"] if ex else None
            item["existing_learned"] = bool(ex and ex["state"] == srs.REVIEW)
    if r["group_id"]:
        rows = await db.pool.fetch(
            f"""SELECT {srs.CARD_COLS} FROM cards c JOIN group_cards gc ON gc.card_id=c.id
                WHERE gc.group_id=$1 ORDER BY gc.position""", r["group_id"])
        out["cards"] = [srs.card_json(x) for x in rows]
    return out


class Save(BaseModel):
    selected: list[int]


MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


@app.post("/api/sessions/{sid}/save")
async def save_session(sid: int, body: Save):
    async with db.pool.acquire() as con, con.transaction():
        r = await con.fetchrow(SESSION_SQL + " WHERE s.id=$1 FOR UPDATE OF s", sid)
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
        local = r["started_at"].astimezone(srs.TZ)
        name = f"{r['title'] or 'Sesión'} · {local.day} {MONTHS[local.month - 1]}"
        gid = await con.fetchval(
            "INSERT INTO groups (name, section, order_index) VALUES ($1,'sessions',$2) RETURNING id", name, sid
        )
        cards = await con.fetch("SELECT id, es, en, state FROM cards")
        linked, created = 0, 0
        for pos, it in enumerate(items):
            ex = find_existing(cards, it["es"], it["en"])
            if ex:
                cid = ex["id"]
                linked += 1
            else:
                cid = await con.fetchval(
                    """INSERT INTO cards (es, en, word_type, example_es, example_en, is_chilenismo)
                       VALUES ($1,$2,$3,$4,$5,$6) RETURNING id""",
                    it["es"], it["en"], it["word_type"], it["example_es"], it["example_en"], it["is_chilenismo"],
                )
                cards = list(cards) + [{"id": cid, "es": it["es"], "en": it["en"], "state": 0}]
                created += 1
            await con.execute(
                "INSERT INTO group_cards (group_id, card_id, position) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                gid, cid, pos,
            )
        await con.execute("UPDATE sessions SET group_id=$2, status='saved' WHERE id=$1", sid, gid)
    return {"group_id": gid, "created": created, "linked": linked}


@app.get("/api/sessions/{sid}/audio")
async def session_audio(sid: int):
    r = await db.pool.fetchrow("SELECT audio_path, audio_mime FROM sessions WHERE id=$1", sid)
    if r is None or not r["audio_path"]:
        raise HTTPException(404)
    path = AUDIO_DIR / r["audio_path"]
    if not path.exists() or path.stat().st_size == 0:
        raise HTTPException(404)
    mime = (r["audio_mime"] or "audio/webm").split(";")[0]
    return FileResponse(path, media_type=mime)


@app.get("/api/sessions")
async def list_sessions():
    rows = await db.pool.fetch(
        SESSION_SQL + " WHERE s.status <> 'recording' ORDER BY s.started_at DESC LIMIT 200"
    )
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
async def stats():
    async with db.pool.acquire() as con:
        days = await con.fetch(
            """SELECT DISTINCT ((ts AT TIME ZONE $1) - interval '4 hours')::date AS d FROM (
                 SELECT started_at AS ts FROM sessions WHERE status IN ('ready','saved')
                 UNION ALL SELECT reviewed_at FROM review_log) x ORDER BY d DESC""",
            str(srs.TZ),
        )
        start, _ = srs.day_bounds()
        today = start.astimezone(srs.TZ).date()
        dset = {r["d"] for r in days}
        streak = 0
        cur = today if today in dset else today - timedelta(days=1)
        while cur in dset:
            streak += 1
            cur -= timedelta(days=1)
        learned = await con.fetchval("SELECT count(*) FROM cards WHERE state = 2")
        total = await con.fetchval("SELECT count(*) FROM cards")
        sessions = await con.fetchval("SELECT count(*) FROM sessions WHERE status IN ('ready','saved')")
        c = await srs.counts(con)
        # Per study day (04:00 rollover), last 12 weeks: reviews, sessions and
        # cards that graduated (first review that left them in Review state).
        since = start - timedelta(days=12 * 7)
        act = await con.fetch(
            """WITH d AS (SELECT ((ts AT TIME ZONE $1) - interval '4 hours')::date AS d, kind FROM (
                   SELECT reviewed_at AS ts, 'review' AS kind FROM review_log WHERE reviewed_at >= $2
                   UNION ALL SELECT started_at, 'session' FROM sessions
                     WHERE status IN ('ready','saved') AND started_at >= $2) x)
               SELECT d, count(*) FILTER (WHERE kind='review') AS reviews,
                         count(*) FILTER (WHERE kind='session') AS sessions
               FROM d GROUP BY d ORDER BY d""",
            str(srs.TZ), since,
        )
    return {"streak": streak, "practiced_today": today in dset, "learned": learned, "total_cards": total,
            "sessions": sessions, "due": c, "today": today.isoformat(),
            "activity": [{"d": r["d"].isoformat(), "reviews": r["reviews"], "sessions": r["sessions"]} for r in act]}


# ── groups ──────────────────────────────────────────────────────────────────
@app.get("/api/groups")
async def list_groups():
    rows = await db.pool.fetch(
        """SELECT g.id, g.name, g.section, g.order_index, count(gc.card_id) AS total,
                  count(*) FILTER (WHERE c.state = 2) AS learned
           FROM groups g LEFT JOIN group_cards gc ON gc.group_id=g.id LEFT JOIN cards c ON c.id=gc.card_id
           GROUP BY g.id
           ORDER BY g.section DESC, CASE WHEN g.section='topics' THEN g.order_index ELSE -g.order_index END"""
    )
    return [dict(r) for r in rows]


@app.get("/api/groups/{gid}")
async def get_group(gid: int):
    g = await db.pool.fetchrow("SELECT id, name, section, order_index FROM groups WHERE id=$1", gid)
    if g is None:
        raise HTTPException(404)
    rows = await db.pool.fetch(
        f"""SELECT {srs.CARD_COLS} FROM cards c JOIN group_cards gc ON gc.card_id=c.id
            WHERE gc.group_id=$1 ORDER BY gc.position, c.id""", gid)
    session_id = await db.pool.fetchval("SELECT id FROM sessions WHERE group_id=$1", gid)
    return {**dict(g), "session_id": session_id, "cards": [srs.card_json(r) for r in rows]}


@app.delete("/api/groups/{gid}")
async def delete_group(gid: int):
    """Only your own AI lists can be deleted. Cards that also belong to
    another group stay (with their progress); cards that were only in this
    list go with it."""
    async with db.pool.acquire() as con, con.transaction():
        g = await con.fetchrow("SELECT section FROM groups WHERE id=$1 FOR UPDATE", gid)
        if g is None:
            raise HTTPException(404)
        if g["section"] != "lists":
            raise HTTPException(400, "only your own lists can be deleted")
        ids = [r["card_id"] for r in await con.fetch("SELECT card_id FROM group_cards WHERE group_id=$1", gid)]
        await con.execute("DELETE FROM groups WHERE id=$1", gid)
        removed = await con.fetchval(
            """WITH d AS (DELETE FROM cards c WHERE c.id = ANY($1::int[])
                 AND NOT EXISTS (SELECT 1 FROM group_cards gc WHERE gc.card_id = c.id) RETURNING 1)
               SELECT count(*) FROM d""", ids)
    return {"ok": True, "cards_removed": removed, "cards_kept": len(ids) - removed}


# ── AI vocabulary lists ─────────────────────────────────────────────────────
LISTS_DAILY_CAP = int(os.environ.get("LISTS_DAILY_CAP", "40"))
_list_calls: dict[str, int] = {}


class ListRequest(BaseModel):
    topic: str
    mode: str = "chileno"
    size: int = 20


@app.post("/api/lists/generate")
async def generate_list(body: ListRequest):
    topic = body.topic.strip()
    if not topic or len(topic) > 200:
        raise HTTPException(400, "Describe the topic in a few words (up to 200 characters).")
    if body.mode not in MODES:
        raise HTTPException(400, "unknown mode")
    if body.size not in feedback.LIST_SIZES:
        raise HTTPException(400, "size must be 10, 20, 30 or 50")
    day = srs.day_bounds()[0].date().isoformat()
    if _list_calls.get(day, 0) >= LISTS_DAILY_CAP:
        raise HTTPException(429, f"That's {LISTS_DAILY_CAP} lists today. More tomorrow.")
    _list_calls[day] = _list_calls.get(day, 0) + 1
    try:
        out = await feedback.generate_list(topic, body.mode, body.size)
    except feedback.FeedbackError as e:
        raise HTTPException(502, str(e))
    log.info("list generated: %d items, usage %s", len(out["items"]), out["usage"])
    cards = await db.pool.fetch("SELECT id, es, en, state FROM cards")
    for it in out["items"]:
        ex = find_existing(cards, it["es"], it["en"])
        it["existing_card_id"] = ex["id"] if ex else None
        it["existing_learned"] = bool(ex and ex["state"] == srs.REVIEW)
    return out


class NewListItem(BaseModel):
    es: str
    en: str
    de: str | None = None
    word_type: str | None = None
    example_es: str | None = None
    example_en: str | None = None
    example_de: str | None = None
    is_chilenismo: bool = False


class NewList(BaseModel):
    name: str
    items: list[NewListItem]


@app.post("/api/lists")
async def create_list(body: NewList):
    name = body.name.strip()[:60]
    if not name:
        raise HTTPException(400, "Give the list a name.")
    items = [i for i in body.items if i.es.strip() and i.en.strip()][:60]
    if not items:
        raise HTTPException(400, "Select at least one word.")
    async with db.pool.acquire() as con, con.transaction():
        nxt = await con.fetchval("SELECT coalesce(max(order_index), 0) + 1 FROM groups WHERE section='lists'")
        gid = await con.fetchval(
            "INSERT INTO groups (name, section, order_index) VALUES ($1,'lists',$2) RETURNING id", name, nxt)
        cards = list(await con.fetch("SELECT id, es, en, state FROM cards"))
        linked, created = 0, 0
        for pos, it in enumerate(items):
            ex = find_existing(cards, it.es, it.en)
            if ex:
                cid = ex["id"]
                linked += 1
                # Fill German in where the existing card has none yet.
                await con.execute(
                    "UPDATE cards SET de = coalesce(de, $2), example_de = coalesce(example_de, $3) WHERE id=$1",
                    cid, it.de, it.example_de)
            else:
                cid = await con.fetchval(
                    """INSERT INTO cards (es, en, de, word_type, example_es, example_en, example_de, is_chilenismo)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING id""",
                    it.es.strip(), it.en.strip(), it.de, it.word_type, it.example_es, it.example_en,
                    it.example_de, it.is_chilenismo)
                cards.append({"id": cid, "es": it.es, "en": it.en, "state": 0})
                created += 1
            await con.execute(
                "INSERT INTO group_cards (group_id, card_id, position) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                gid, cid, pos)
    return {"group_id": gid, "created": created, "linked": linked}


class Known(BaseModel):
    known: bool


@app.post("/api/cards/{cid}/known")
async def mark_known(cid: int, body: Known):
    """The 'I know it' chip: graduates the card with an Easy review (logged,
    like any review); un-pinning resets it to new."""
    async with db.pool.acquire() as con:
        state = await con.fetchval("SELECT state FROM cards WHERE id=$1", cid)
        if state is None:
            raise HTTPException(404)
        if body.known and state != srs.REVIEW:
            await srs.review(con, cid, "easy")
        elif not body.known and state == srs.REVIEW:
            await srs.reset(con, cid)
        row = await con.fetchrow(f"SELECT {srs.CARD_COLS} FROM cards c WHERE id=$1", cid)
    return srs.card_json(row)


# ── study ───────────────────────────────────────────────────────────────────
@app.get("/api/study/next")
async def study_next(group_id: int | None = None):
    async with db.pool.acquire() as con:
        return await srs.next_card(con, group_id)


class ReviewIn(BaseModel):
    card_id: int
    rating: str
    duration_ms: int | None = None
    group_id: int | None = None


@app.post("/api/study/review")
async def study_review(body: ReviewIn):
    if body.rating not in srs.RATINGS:
        raise HTTPException(400, "rating must be again/hard/good/easy")
    async with db.pool.acquire() as con:
        try:
            await srs.review(con, body.card_id, body.rating, body.duration_ms)
        except KeyError:
            raise HTTPException(404)
        return await srs.next_card(con, body.group_id)


# ── settings ────────────────────────────────────────────────────────────────
@app.get("/api/settings")
async def get_settings():
    rows = await db.pool.fetch("SELECT key, value FROM settings")
    return {r["key"]: json.loads(r["value"]) for r in rows}


class SettingsIn(BaseModel):
    new_per_day: int


@app.put("/api/settings")
async def put_settings(body: SettingsIn):
    n = max(0, min(500, body.new_per_day))
    await db.pool.execute(
        "INSERT INTO settings (key, value) VALUES ('new_per_day', $1::jsonb) "
        "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", json.dumps(n))
    return {"new_per_day": n}
