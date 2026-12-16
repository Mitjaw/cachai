"""GDPR and account lifecycle: data export (Art. 20), deletion (Art. 17),
and importing a guest's progress into an account after sign-in."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

import auth
import db

router = APIRouter()


def _rows(rows) -> list[dict]:
    out = []
    for r in rows:
        d = {}
        for k, v in dict(r).items():
            if isinstance(v, datetime):
                v = v.isoformat()
            elif k == "feedback_json" and isinstance(v, str):
                v = json.loads(v)
            elif hasattr(v, "isoformat"):
                v = v.isoformat()
            d[k] = v
        out.append(d)
    return out


@router.get("/api/account/export")
async def export(request: Request):
    """Everything stored about the caller, as JSON."""
    p = await auth.require(request)
    async with db.pool.acquire() as con:
        me = await con.fetchrow("SELECT id, kind, email, github_id, created_at, last_seen_at FROM principals WHERE id=$1", p.id)
        data = {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "account": _rows([me])[0],
            "sessions": _rows(await con.fetch(
                """SELECT id, topic_card_id, mode, status, started_at, ended_at, duration_s, transcript,
                          live_transcript, feedback_json, group_id FROM sessions WHERE owner_id=$1 ORDER BY id""", p.id)),
            "own_cards": _rows(await con.fetch(
                """SELECT id, es, en, de, word_type, example_es, example_en, example_de, is_chilenismo, created_at
                   FROM cards WHERE owner_id=$1 ORDER BY id""", p.id)),
            "card_states": _rows(await con.fetch(
                """SELECT cs.card_id, c.es, c.en, cs.state, cs.step, cs.stability, cs.difficulty, cs.due,
                          cs.last_review, cs.reps, cs.lapses
                   FROM card_state cs JOIN cards c ON c.id = cs.card_id WHERE cs.owner_id=$1 ORDER BY cs.card_id""", p.id)),
            "groups": _rows(await con.fetch(
                """SELECT g.id, g.name, g.section, g.created_at,
                          coalesce(array_agg(gc.card_id ORDER BY gc.position) FILTER (WHERE gc.card_id IS NOT NULL), '{}') AS card_ids
                   FROM groups g LEFT JOIN group_cards gc ON gc.group_id=g.id
                   WHERE g.owner_id=$1 GROUP BY g.id ORDER BY g.id""", p.id)),
            "reviews": _rows(await con.fetch(
                """SELECT card_id, rating, state_before, was_new, reviewed_at, due_after, duration_ms
                   FROM review_log WHERE owner_id=$1 ORDER BY id""", p.id)),
            "settings": _rows(await con.fetch("SELECT key, value FROM user_settings WHERE owner_id=$1", p.id)),
            "ai_usage_last_30_days": _rows(await con.fetch(
                "SELECT at, kind, input_tokens, output_tokens, audio_seconds, ok FROM ai_usage_log "
                "WHERE principal_id=$1 ORDER BY at", p.id)),
            "active_sessions": await con.fetchval("SELECT count(*) FROM auth_sessions WHERE principal_id=$1", p.id),
        }
    body = json.dumps(data, ensure_ascii=False, indent=1, default=str)
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": 'attachment; filename="cachai-export.json"'})


class DeleteIn(BaseModel):
    confirm: str


@router.post("/api/account/delete")
async def delete(body: DeleteIn, request: Request, response: Response):
    """Deletes the principal; every table references it ON DELETE CASCADE,
    so sessions (transcripts, feedback), own cards, groups, FSRS state,
    reviews, settings, usage log and login sessions all go in one
    transaction. Outstanding magic links for the address go too."""
    p = await auth.require(request)
    if body.confirm != "DELETE":
        raise HTTPException(400, 'Type DELETE to confirm.')
    async with db.pool.acquire() as con, con.transaction():
        email = await con.fetchval("SELECT email FROM principals WHERE id=$1", p.id)
        if email:
            await con.execute("DELETE FROM magic_tokens WHERE email=$1", email)
        await con.execute("DELETE FROM ai_quota WHERE subject=$1", f"p:{p.id}")
        await con.execute("DELETE FROM principals WHERE id=$1", p.id)
    auth.clear_session_cookie(response)
    return {"ok": True}


@router.post("/api/account/import-guest")
async def import_guest(request: Request):
    """Move a guest's progress into the signed-in account. The guest is
    proven by its signed token (X-Guest-Token) and must still exist; the data
    never comes from the client, so there is nothing to forge. FSRS state on
    a card both have keeps whichever was reviewed more recently."""
    p = await auth.require_user(request)
    guest = await auth.guest_from_token(request.headers.get("x-guest-token"))
    if guest is None:
        raise HTTPException(404, "No guest progress to import.")
    g, u = guest.id, p.id
    async with db.pool.acquire() as con, con.transaction():
        moved_sessions = await con.fetchval(
            "WITH m AS (UPDATE sessions SET owner_id=$2 WHERE owner_id=$1 RETURNING 1) SELECT count(*) FROM m", g, u)
        base = await con.fetchval(
            "SELECT coalesce(max(order_index), 0) FROM groups WHERE owner_id=$1 AND section='lists'", u)
        await con.execute(
            "UPDATE groups SET owner_id=$2, order_index = order_index + $3 WHERE owner_id=$1 AND section='lists'", g, u, base)
        await con.execute("UPDATE groups SET owner_id=$2 WHERE owner_id=$1", g, u)
        moved_cards = await con.fetchval(
            "WITH m AS (UPDATE cards SET owner_id=$2 WHERE owner_id=$1 RETURNING 1) SELECT count(*) FROM m", g, u)
        await con.execute(
            """INSERT INTO card_state (owner_id, card_id, state, step, stability, difficulty, due, last_review, reps, lapses)
               SELECT $2, card_id, state, step, stability, difficulty, due, last_review, reps, lapses
               FROM card_state WHERE owner_id=$1
               ON CONFLICT (owner_id, card_id) DO UPDATE SET state=EXCLUDED.state, step=EXCLUDED.step,
                 stability=EXCLUDED.stability, difficulty=EXCLUDED.difficulty, due=EXCLUDED.due,
                 last_review=EXCLUDED.last_review, reps=EXCLUDED.reps, lapses=EXCLUDED.lapses
               WHERE EXCLUDED.last_review > coalesce(card_state.last_review, '-infinity')""", g, u)
        moved_reviews = await con.fetchval(
            "WITH m AS (UPDATE review_log SET owner_id=$2 WHERE owner_id=$1 RETURNING 1) SELECT count(*) FROM m", g, u)
        await con.execute(
            """INSERT INTO user_settings (owner_id, key, value) SELECT $2, key, value FROM user_settings
               WHERE owner_id=$1 ON CONFLICT DO NOTHING""", g, u)
        # Today's AI use carries over, so a guest→account switch isn't a quota reset.
        used = await con.fetchval("SELECT used FROM ai_quota WHERE day=current_date AND subject=$1", f"p:{g}")
        if used:
            await con.execute(
                """INSERT INTO ai_quota (day, subject, used) VALUES (current_date, $1, $2)
                   ON CONFLICT (day, subject) DO UPDATE SET used = ai_quota.used + EXCLUDED.used""", f"p:{u}", used)
        await con.execute("DELETE FROM principals WHERE id=$1", g)  # cascades the rest (old card_state, usage log)
    return {"ok": True, "sessions": moved_sessions, "cards": moved_cards, "reviews": moved_reviews}
