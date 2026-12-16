"""One-off: move the pre-accounts single-user data into the new database as
one 'legacy' account. The old database is only read, never changed.

    # 1. read the old DB (a throwaway container on the old network)
    docker run --rm --network wilmstech-net -e OLD_DATABASE_URL=... cachai-api \\
        python legacy_migrate.py export > legacy.json
    # 2. write into the new DB (owner role)
    docker compose run --rm -T migrate python legacy_migrate.py import < legacy.json

Set LEGACY_OWNER_EMAIL (then re-run `migrate`) to make the data yours on
first sign-in with that address.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime

import asyncpg


def _ser(v):
    if isinstance(v, datetime):
        return {"$dt": v.isoformat()}
    return v


def _de(v):
    if isinstance(v, dict) and "$dt" in v:
        return datetime.fromisoformat(v["$dt"])
    return v


async def export() -> None:
    con = await asyncpg.connect(os.environ["OLD_DATABASE_URL"])
    out = {}
    for t, q in {
        "topics": "SELECT id, prompt FROM topic_cards",
        "cards": "SELECT * FROM cards",
        "groups": "SELECT * FROM groups",
        "group_cards": "SELECT * FROM group_cards",
        "sessions": "SELECT * FROM sessions",
        "review_log": "SELECT * FROM review_log",
        "settings": "SELECT key, value FROM settings WHERE key='new_per_day'",
    }.items():
        out[t] = [{k: _ser(v) for k, v in dict(r).items()} for r in await con.fetch(q)]
    await con.close()
    json.dump(out, sys.stdout, ensure_ascii=False, default=str)


async def import_() -> None:
    data = json.load(sys.stdin)
    rows = {t: [{k: _de(v) for k, v in r.items()} for r in rs] for t, rs in data.items()}
    con = await asyncpg.connect(os.environ["MIGRATE_DATABASE_URL"])
    async with con.transaction():
        if await con.fetchval("SELECT 1 FROM principals WHERE legacy"):
            sys.exit("legacy data already imported; nothing done")
        owner = await con.fetchval("INSERT INTO principals (kind, legacy) VALUES ('user', true) RETURNING id")
        topic_map = {}
        new_topics = {r["prompt"]: r["id"] for r in await con.fetch("SELECT id, prompt FROM topic_cards")}
        for t in rows["topics"]:
            topic_map[t["id"]] = new_topics.get(t["prompt"])
        seed_cards = {r["seed_key"]: r["id"] for r in await con.fetch("SELECT id, seed_key FROM cards WHERE seed_key IS NOT NULL")}
        card_map = {}
        for c in rows["cards"]:
            if c.get("seed_key"):
                nid = seed_cards.get(c["seed_key"])
                if nid is None:  # seed card that no longer exists: keep it as an own card
                    nid = await con.fetchval(
                        """INSERT INTO cards (owner_id, es, en, de, word_type, example_es, example_en, example_de, is_chilenismo, created_at)
                           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) RETURNING id""",
                        owner, c["es"], c["en"], c.get("de"), c["word_type"], c["example_es"], c["example_en"],
                        c.get("example_de"), c["is_chilenismo"], c["created_at"])
            else:
                nid = await con.fetchval(
                    """INSERT INTO cards (owner_id, es, en, de, word_type, example_es, example_en, example_de, is_chilenismo, created_at)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) RETURNING id""",
                    owner, c["es"], c["en"], c.get("de"), c["word_type"], c["example_es"], c["example_en"],
                    c.get("example_de"), c["is_chilenismo"], c["created_at"])
            card_map[c["id"]] = nid
            if c["state"] != 0 or c["reps"]:
                await con.execute(
                    """INSERT INTO card_state (owner_id, card_id, state, step, stability, difficulty, due, last_review, reps, lapses)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) ON CONFLICT DO NOTHING""",
                    owner, nid, c["state"], c["step"], c["stability"], c["difficulty"], c["due"], c["last_review"],
                    c["reps"], c["lapses"])
        seed_groups = {r["seed_key"]: r["id"] for r in await con.fetch("SELECT id, seed_key FROM groups WHERE seed_key IS NOT NULL")}
        group_map = {}
        for g in rows["groups"]:
            if g["section"] == "topics":
                group_map[g["id"]] = seed_groups.get(g.get("seed_key"))
                continue
            group_map[g["id"]] = await con.fetchval(
                "INSERT INTO groups (owner_id, name, section, order_index, created_at) VALUES ($1,$2,$3,$4,$5) RETURNING id",
                owner, g["name"], g["section"], g["order_index"], g["created_at"])
        own_groups = {o for g, o in group_map.items() if o is not None and
                      next(x for x in rows["groups"] if x["id"] == g)["section"] != "topics"}
        for gc in rows["group_cards"]:
            ng, nc = group_map.get(gc["group_id"]), card_map.get(gc["card_id"])
            if ng in own_groups and nc:
                await con.execute("INSERT INTO group_cards (group_id, card_id, position) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                                  ng, nc, gc["position"])
        for s in rows["sessions"]:
            fb = s["feedback_json"]
            await con.execute(
                """INSERT INTO sessions (owner_id, topic_card_id, mode, status, started_at, ended_at, duration_s, audio_mime,
                                         transcript, live_transcript, feedback_json, error, group_id, created_at)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12,$13,$14)""",
                owner, topic_map.get(s["topic_card_id"]), s["mode"],
                s["status"] if s["status"] in ("ready", "saved", "error") else "error",
                s["started_at"], s["ended_at"], s["duration_s"], s["audio_mime"], s["transcript"], s["live_transcript"],
                fb if isinstance(fb, str) or fb is None else json.dumps(fb), s["error"],
                group_map.get(s["group_id"]) if group_map.get(s["group_id"]) in own_groups else None, s["created_at"])
        for r in rows["review_log"]:
            if card_map.get(r["card_id"]):
                await con.execute(
                    """INSERT INTO review_log (owner_id, card_id, rating, state_before, was_new, reviewed_at, due_after, duration_ms)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8)""",
                    owner, card_map[r["card_id"]], r["rating"], r["state_before"], r["was_new"], r["reviewed_at"],
                    r["due_after"], r["duration_ms"])
        for st in rows["settings"]:
            v = st["value"]
            await con.execute("INSERT INTO user_settings (owner_id, key, value) VALUES ($1,$2,$3::jsonb)",
                              owner, st["key"], v if isinstance(v, str) else json.dumps(v))
    print(f"imported legacy data as principal {owner}: {len(card_map)} cards, {len(rows['sessions'])} sessions, "
          f"{len(rows['review_log'])} reviews", file=sys.stderr)
    await con.close()


if __name__ == "__main__":
    asyncio.run({"export": export, "import": import_}[sys.argv[1]]())
