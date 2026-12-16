"""One-shot migration: schema, grants, seed content. Runs as the schema owner
(MIGRATE_DATABASE_URL) in the `migrate` compose service before the API starts;
the API itself only holds the DML-only app role.

    python migrate.py
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path

import asyncpg

from util import norm_es

log = logging.getLogger("migrate")
HERE = Path(__file__).parent
SEED_DIR = HERE / "seed"


async def load_seed(con: asyncpg.Connection) -> None:
    """Idempotent: content is refreshed from the JSON, learning state is never
    touched. Skipped when the seed files are unchanged since the last load."""
    files = [SEED_DIR / "topics.json", SEED_DIR / "groups.json"]
    digest = hashlib.sha256(b"".join(p.read_bytes() for p in files if p.exists())).hexdigest()
    async with con.transaction():
        if await con.fetchval("SELECT value FROM app_meta WHERE key='seed_hash'") == json.dumps(digest):
            log.info("seed unchanged")
            return
        await con.execute(
            "INSERT INTO app_meta (key, value) VALUES ('seed_hash', $1::jsonb) "
            "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", json.dumps(digest))
        for t in json.loads(files[0].read_text()):
            await con.execute(
                """INSERT INTO topic_cards (prompt, type, title, title_en, prompt_en) VALUES ($1,$2,$3,$4,$5)
                   ON CONFLICT (prompt) DO UPDATE SET type=EXCLUDED.type, title=EXCLUDED.title,
                     title_en=EXCLUDED.title_en, prompt_en=EXCLUDED.prompt_en""",
                t["prompt"], t["type"], t["title"], t.get("title_en"), t.get("prompt_en"))
        seed_groups = json.loads(files[1].read_text())
        await con.execute(
            "DELETE FROM groups WHERE section='topics' AND NOT (seed_key = ANY($1::text[]))",
            [g["key"] for g in seed_groups])
        for g in seed_groups:
            gid = await con.fetchval(
                """INSERT INTO groups (name, section, order_index, seed_key) VALUES ($1,'topics',$2,$3)
                   ON CONFLICT (seed_key) DO UPDATE SET name=EXCLUDED.name, order_index=EXCLUDED.order_index
                   RETURNING id""", g["name"], g["order_index"], g["key"])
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
                    bool(w.get("is_chilenismo")), key)
                await con.execute(
                    """INSERT INTO group_cards (group_id, card_id, position) VALUES ($1,$2,$3)
                       ON CONFLICT (group_id, card_id) DO UPDATE SET position=EXCLUDED.position""", gid, cid, pos)
                kept.append(cid)
            await con.execute(
                "DELETE FROM group_cards WHERE group_id=$1 AND NOT (card_id = ANY($2::int[]))", gid, kept)
        # Seed cards left in no group go, unless someone has progress on them.
        await con.execute(
            """DELETE FROM cards c WHERE c.owner_id IS NULL
                 AND NOT EXISTS (SELECT 1 FROM group_cards gc WHERE gc.card_id = c.id)
                 AND NOT EXISTS (SELECT 1 FROM card_state s WHERE s.card_id = c.id)
                 AND NOT EXISTS (SELECT 1 FROM review_log r WHERE r.card_id = c.id)""")
        log.info("seed loaded")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    app_role = os.environ.get("APP_DB_ROLE", "cachai_app")
    con = await asyncpg.connect(os.environ["MIGRATE_DATABASE_URL"])
    try:
        await con.execute((HERE / "schema.sql").read_text())
        # Least privilege for the API: data access only, no DDL, no TRUNCATE.
        ident = '"' + app_role.replace('"', '""') + '"'
        await con.execute(f"GRANT USAGE ON SCHEMA public TO {ident}")
        await con.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ident}")
        await con.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {ident}")
        await load_seed(con)
        email = os.environ.get("LEGACY_OWNER_EMAIL", "").strip().lower()
        if email:
            n = await con.execute(
                """UPDATE principals SET email=$1 WHERE legacy AND email IS NULL
                     AND NOT EXISTS (SELECT 1 FROM principals WHERE email=$1)""", email)
            log.info("legacy owner email attach: %s", n)
    finally:
        await con.close()


if __name__ == "__main__":
    asyncio.run(main())
