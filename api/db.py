"""Connection pool for the app role (DML only; the schema is owned by the
migration role, see migrate.py)."""
from __future__ import annotations

import os

import asyncpg

pool: asyncpg.Pool | None = None


async def init() -> None:
    global pool
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], min_size=1, max_size=10,
        command_timeout=30,
        # A runaway query can't hold a connection forever.
        server_settings={"statement_timeout": "20000", "idle_in_transaction_session_timeout": "30000"},
    )


async def close() -> None:
    if pool is not None:
        await pool.close()
