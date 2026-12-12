"""Anki-style study queue on top of py-fsrs (6.x).

Behaviour, modelled on Anki's v3 scheduler:
  * One queue across all cards. A group can also be studied on its own: that
    is a filtered view of the same queue (same cards, same FSRS state, same
    daily new-card cap), so a review in a group counts everywhere.
  * The day rolls over at 04:00 America/Santiago.
  * New cards are capped per day (settings.new_per_day); the cap counts cards
    whose *first* review happened today, exactly like Anki.
  * Learning / relearning cards that are due come first. If nothing else is
    left, learning cards due within LEARN_AHEAD are shown early, so learning
    steps come back within the same session.
  * Due reviews and new cards are interleaved, never "all new first".
  * Button intervals come from an unfuzzed scheduler: Anki also shows the
    pre-fuzz interval on the buttons, then fuzzes the real one.
"""
from __future__ import annotations

import os
import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fsrs import Card, Rating, Scheduler, State

TZ = ZoneInfo(os.environ.get("TZ_NAME", "America/Santiago"))
ROLLOVER_HOUR = 4
LEARN_AHEAD = timedelta(minutes=20)

scheduler = Scheduler(desired_retention=0.9, enable_fuzzing=True)
preview_scheduler = Scheduler(desired_retention=0.9, enable_fuzzing=False)

NEW, LEARNING, REVIEW, RELEARNING = 0, 1, 2, 3
RATINGS = {"again": Rating.Again, "hard": Rating.Hard, "good": Rating.Good, "easy": Rating.Easy}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def day_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Start/end of the current study day (04:00 local to 04:00 local)."""
    local = (now or now_utc()).astimezone(TZ)
    start = local.replace(hour=ROLLOVER_HOUR, minute=0, second=0, microsecond=0)
    if local.hour < ROLLOVER_HOUR:
        start -= timedelta(days=1)
    end = (start + timedelta(days=1)).replace(hour=ROLLOVER_HOUR)  # DST-safe
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def to_fsrs(row) -> Card:
    if row["state"] == NEW:
        return Card(card_id=row["id"], due=now_utc())
    return Card(
        card_id=row["id"],
        state=State(row["state"]),
        step=row["step"],
        stability=row["stability"],
        difficulty=row["difficulty"],
        due=row["due"],
        last_review=row["last_review"],
    )


def fmt_interval(delta: timedelta) -> str:
    s = max(delta.total_seconds(), 60)
    if s < 3600:
        return f"{round(s / 60)}m"
    if s < 86400:
        return f"{round(s / 3600)}h"
    d = s / 86400
    if d < 30:
        return f"{round(d)}d"
    if d < 365:
        return f"{d / 30:.1f}mo".replace(".0mo", "mo")
    return f"{d / 365:.1f}y".replace(".0y", "y")


def preview(row, now: datetime | None = None) -> dict[str, str]:
    now = now or now_utc()
    out = {}
    for name, rating in RATINGS.items():
        card, _ = preview_scheduler.review_card(to_fsrs(row), rating, now)
        out[name] = fmt_interval(card.due - now)
    return out


CARD_COLS = "c.id, c.es, c.en, c.de, c.word_type, c.example_es, c.example_en, c.example_de, c.is_chilenismo, c.state, c.step, c.stability, c.difficulty, c.due, c.last_review, c.reps, c.lapses"

# New cards: words from your own speaking sessions first (newest session
# first), then your own AI lists (newest first), then the topic groups in
# their teaching order.
NEW_ORDER_SQL = f"""
SELECT {CARD_COLS},
       bool_or(g.section = 'sessions') AS from_session,
       max(CASE WHEN g.section = 'sessions' THEN g.id END) AS session_gid,
       min(CASE WHEN g.section = 'topics' THEN g.order_index * 10000 + gc.position END) AS topic_rank
FROM cards c
LEFT JOIN group_cards gc ON gc.card_id = c.id
LEFT JOIN groups g ON g.id = gc.group_id
WHERE c.state = 0
GROUP BY c.id
ORDER BY bool_or(g.section = 'sessions') DESC NULLS LAST,
         max(CASE WHEN g.section = 'sessions' THEN g.id END) DESC NULLS LAST,
         bool_or(g.section = 'lists') DESC NULLS LAST,
         max(CASE WHEN g.section = 'lists' THEN g.id END) DESC NULLS LAST,
         min(CASE WHEN g.section = 'topics' THEN g.order_index * 10000 + gc.position END) ASC NULLS LAST,
         c.id
"""


async def new_limit(con) -> int:
    v = await con.fetchval("SELECT value FROM settings WHERE key = 'new_per_day'")
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 20


def group_filter(group_id: int | None) -> str:
    """SQL fragment restricting `cards c` to one group. group_id is an int
    (validated by FastAPI), so inlining it is safe."""
    if group_id is None:
        return ""
    return f" AND c.id IN (SELECT card_id FROM group_cards WHERE group_id = {int(group_id)})"


def new_order_sql(group_id: int | None) -> str:
    if group_id is None:
        return NEW_ORDER_SQL
    # Inside one group, its own order.
    return f"""SELECT {CARD_COLS} FROM cards c
               JOIN group_cards gc ON gc.card_id = c.id AND gc.group_id = {int(group_id)}
               WHERE c.state = 0 ORDER BY gc.position, c.id"""


async def counts(con, now: datetime | None = None, group_id: int | None = None) -> dict:
    now = now or now_utc()
    start, end = day_bounds(now)
    f = group_filter(group_id)
    limit = await new_limit(con)
    # The new-card cap is global: studying a group doesn't bypass it.
    introduced = await con.fetchval(
        "SELECT count(DISTINCT card_id) FROM review_log WHERE was_new AND reviewed_at >= $1", start
    )
    total_new = await con.fetchval(f"SELECT count(*) FROM cards c WHERE state = 0{f}")
    learning = await con.fetchval(
        f"SELECT count(*) FROM cards c WHERE state IN (1,3) AND due < $1{f}", end
    )
    review = await con.fetchval(f"SELECT count(*) FROM cards c WHERE state = 2 AND due < $1{f}", end)
    new = max(0, min(limit - introduced, total_new))
    return {"new": new, "learning": learning, "review": review, "total": new + learning + review,
            "new_limit": limit, "new_today": introduced, "new_available": total_new}


async def next_card(con, group_id: int | None = None) -> dict:
    now = now_utc()
    _, end = day_bounds(now)
    f = group_filter(group_id)
    c = await counts(con, now, group_id)

    row = await con.fetchrow(
        f"SELECT {CARD_COLS} FROM cards c WHERE state IN (1,3) AND due <= $1{f} ORDER BY due LIMIT 1", now
    )
    if row is None:
        rev = c["review"]
        new = c["new"]
        pick_new = new > 0 and (rev == 0 or random.random() < new / (new + rev))
        if pick_new:
            row = await con.fetchrow(new_order_sql(group_id) + " LIMIT 1")
        elif rev > 0:
            # Anki order: most overdue relative to day first, then random-ish.
            row = await con.fetchrow(
                f"SELECT {CARD_COLS} FROM cards c WHERE state = 2 AND due < $1{f} ORDER BY due LIMIT 1", end
            )
    if row is None:
        row = await con.fetchrow(
            f"SELECT {CARD_COLS} FROM cards c WHERE state IN (1,3) AND due <= $1{f} ORDER BY due LIMIT 1",
            now + LEARN_AHEAD,
        )
    if row is None:
        later = await con.fetchval(
            f"SELECT min(due) FROM cards c WHERE state IN (1,3) AND due < $1{f}", end)
        return {"card": None, "counts": c,
                "next_learning_in_s": (later - now).total_seconds() if later else None}

    card = card_json(row)
    card["queue"] = "new" if row["state"] == NEW else ("review" if row["state"] == REVIEW else "learning")
    return {"card": card, "intervals": preview(row, now), "counts": c}


async def review(con, card_id: int, rating_name: str, duration_ms: int | None = None) -> dict:
    rating = RATINGS[rating_name]
    now = now_utc()
    async with con.transaction():
        row = await con.fetchrow(f"SELECT {CARD_COLS} FROM cards c WHERE id = $1 FOR UPDATE", card_id)
        if row is None:
            raise KeyError(card_id)
        updated, _ = scheduler.review_card(to_fsrs(row), rating, now)
        lapse = row["state"] == REVIEW and rating == Rating.Again
        await con.execute(
            """UPDATE cards SET state=$2, step=$3, stability=$4, difficulty=$5, due=$6, last_review=$7,
                      reps = reps + 1, lapses = lapses + $8 WHERE id = $1""",
            card_id, int(updated.state), updated.step, updated.stability, updated.difficulty,
            updated.due, updated.last_review, 1 if lapse else 0,
        )
        await con.execute(
            """INSERT INTO review_log (card_id, rating, state_before, was_new, reviewed_at, due_after, duration_ms)
               VALUES ($1,$2,$3,$4,$5,$6,$7)""",
            card_id, int(rating), row["state"], row["state"] == NEW, now, updated.due, duration_ms,
        )
    return {"due": updated.due.isoformat(), "state": int(updated.state)}


async def reset(con, card_id: int):
    await con.execute(
        """UPDATE cards SET state=0, step=NULL, stability=NULL, difficulty=NULL, due=now(),
                  last_review=NULL WHERE id=$1""",
        card_id,
    )


def card_json(row) -> dict:
    return {
        "id": row["id"], "es": row["es"], "en": row["en"], "de": row["de"], "word_type": row["word_type"],
        "example_es": row["example_es"], "example_en": row["example_en"], "example_de": row["example_de"],
        "is_chilenismo": row["is_chilenismo"], "state": row["state"],
        "learned": row["state"] == REVIEW,
        "due": row["due"].isoformat() if row["due"] else None,
    }
