"""Anki-style study queue on top of py-fsrs (6.x), per owner.

Behaviour, modelled on Anki's v3 scheduler:
  * One queue across all cards the owner can see (shared seed cards plus
    their own). A group can also be studied on its own: a filtered view of
    the same queue with the same daily new-card cap.
  * The day rolls over at 04:00 in TZ_NAME.
  * New cards are capped per day (user setting new_per_day); the cap counts
    cards whose *first* review happened today, exactly like Anki.
  * Learning / relearning cards that are due come first. If nothing else is
    left, learning cards due within LEARN_AHEAD are shown early.
  * Due reviews and new cards are interleaved, never "all new first".
  * Button intervals come from an unfuzzed scheduler.

Every query takes the owner id as $1, and a card is only ever visible when it
is a seed card (owner NULL) or owned by that owner.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fsrs import Card, Rating, Scheduler, State

import config

TZ = ZoneInfo(config.TZ_NAME)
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
    return Card(card_id=row["id"], state=State(row["state"]), step=row["step"], stability=row["stability"],
                difficulty=row["difficulty"], due=row["due"], last_review=row["last_review"])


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


# $1 is always the owner.
VISIBLE = "(c.owner_id IS NULL OR c.owner_id = $1)"
FROM = "FROM cards c LEFT JOIN card_state cs ON cs.card_id = c.id AND cs.owner_id = $1"
STATE = "coalesce(cs.state, 0)"
DUE = "coalesce(cs.due, c.created_at)"
CARD_COLS = (f"c.id, c.owner_id, c.es, c.en, c.de, c.word_type, c.example_es, c.example_en, c.example_de, "
             f"c.is_chilenismo, {STATE} AS state, cs.step, cs.stability, cs.difficulty, {DUE} AS due, "
             f"cs.last_review, coalesce(cs.reps, 0) AS reps, coalesce(cs.lapses, 0) AS lapses")
# Groups the owner can see: seed topic groups and their own.
GROUP_VISIBLE = "(g.owner_id IS NULL OR g.owner_id = $1)"

# New cards: words from your own speaking sessions first (newest first), then
# your own AI lists (newest first), then the topic groups in teaching order.
NEW_ORDER_SQL = f"""
SELECT {CARD_COLS}
{FROM}
LEFT JOIN group_cards gc ON gc.card_id = c.id
LEFT JOIN groups g ON g.id = gc.group_id AND {GROUP_VISIBLE}
WHERE {VISIBLE} AND {STATE} = 0
GROUP BY c.id, cs.owner_id, cs.card_id
ORDER BY bool_or(g.section = 'sessions') DESC NULLS LAST,
         max(CASE WHEN g.section = 'sessions' THEN g.id END) DESC NULLS LAST,
         bool_or(g.section = 'lists') DESC NULLS LAST,
         max(CASE WHEN g.section = 'lists' THEN g.id END) DESC NULLS LAST,
         min(CASE WHEN g.section = 'topics' THEN g.order_index * 10000 + gc.position END) ASC NULLS LAST,
         c.id
"""


async def new_limit(con, owner: int) -> int:
    v = await con.fetchval("SELECT value FROM user_settings WHERE owner_id=$1 AND key='new_per_day'", owner)
    try:
        return max(0, int(v)) if v is not None else 20
    except (TypeError, ValueError):
        return 20


def group_filter(group_id: int | None, param: int) -> str:
    """Restrict `cards c` to one group, passed as parameter $param."""
    if group_id is None:
        return ""
    return f" AND c.id IN (SELECT card_id FROM group_cards WHERE group_id = ${param})"


def _args(owner: int, group_id: int | None, *rest):
    return (owner, *rest, group_id) if group_id is not None else (owner, *rest)


async def counts(con, owner: int, now: datetime | None = None, group_id: int | None = None) -> dict:
    now = now or now_utc()
    start, end = day_bounds(now)
    lim = await new_limit(con, owner)
    introduced = await con.fetchval(
        "SELECT count(DISTINCT card_id) FROM review_log WHERE owner_id=$1 AND was_new AND reviewed_at >= $2",
        owner, start)
    total_new = await con.fetchval(
        f"SELECT count(*) {FROM} WHERE {VISIBLE} AND {STATE} = 0{group_filter(group_id, 2)}",
        *_args(owner, group_id))
    learning = await con.fetchval(
        f"SELECT count(*) {FROM} WHERE {VISIBLE} AND {STATE} IN (1,3) AND {DUE} < $2{group_filter(group_id, 3)}",
        *_args(owner, group_id, end))
    review = await con.fetchval(
        f"SELECT count(*) {FROM} WHERE {VISIBLE} AND {STATE} = 2 AND {DUE} < $2{group_filter(group_id, 3)}",
        *_args(owner, group_id, end))
    new = max(0, min(lim - introduced, total_new))
    return {"new": new, "learning": learning, "review": review, "total": new + learning + review,
            "new_limit": lim, "new_today": introduced, "new_available": total_new}


async def next_card(con, owner: int, group_id: int | None = None) -> dict:
    now = now_utc()
    _, end = day_bounds(now)
    c = await counts(con, owner, now, group_id)
    f3 = group_filter(group_id, 3)

    learn_sql = f"SELECT {CARD_COLS} {FROM} WHERE {VISIBLE} AND {STATE} IN (1,3) AND {DUE} <= $2{f3} ORDER BY {DUE} LIMIT 1"
    row = await con.fetchrow(learn_sql, *_args(owner, group_id, now))
    if row is None:
        rev, new = c["review"], c["new"]
        pick_new = new > 0 and (rev == 0 or random.random() < new / (new + rev))
        if pick_new:
            if group_id is None:
                row = await con.fetchrow(NEW_ORDER_SQL + " LIMIT 1", owner)
            else:
                row = await con.fetchrow(
                    f"""SELECT {CARD_COLS} {FROM} JOIN group_cards gc ON gc.card_id = c.id AND gc.group_id = $2
                        WHERE {VISIBLE} AND {STATE} = 0 ORDER BY gc.position, c.id LIMIT 1""", owner, group_id)
        elif rev > 0:
            row = await con.fetchrow(
                f"SELECT {CARD_COLS} {FROM} WHERE {VISIBLE} AND {STATE} = 2 AND {DUE} < $2{f3} ORDER BY {DUE} LIMIT 1",
                *_args(owner, group_id, end))
    if row is None:
        row = await con.fetchrow(learn_sql, *_args(owner, group_id, now + LEARN_AHEAD))
    if row is None:
        later = await con.fetchval(
            f"SELECT min({DUE}) {FROM} WHERE {VISIBLE} AND {STATE} IN (1,3) AND {DUE} < $2{f3}",
            *_args(owner, group_id, end))
        return {"card": None, "counts": c, "next_learning_in_s": (later - now).total_seconds() if later else None}

    card = card_json(row)
    card["queue"] = "new" if row["state"] == NEW else ("review" if row["state"] == REVIEW else "learning")
    return {"card": card, "intervals": preview(row, now), "counts": c}


async def fetch_card(con, owner: int, card_id: int, lock: bool = False):
    return await con.fetchrow(
        f"SELECT {CARD_COLS} {FROM} WHERE c.id = $2 AND {VISIBLE}" + (" FOR UPDATE OF c" if lock else ""),
        owner, card_id)


async def review(con, owner: int, card_id: int, rating_name: str, duration_ms: int | None = None) -> dict:
    rating = RATINGS[rating_name]
    now = now_utc()
    async with con.transaction():
        row = await fetch_card(con, owner, card_id, lock=True)
        if row is None:
            raise KeyError(card_id)
        updated, _ = scheduler.review_card(to_fsrs(row), rating, now)
        lapse = row["state"] == REVIEW and rating == Rating.Again
        await con.execute(
            """INSERT INTO card_state (owner_id, card_id, state, step, stability, difficulty, due, last_review, reps, lapses)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,1,$9)
               ON CONFLICT (owner_id, card_id) DO UPDATE SET state=EXCLUDED.state, step=EXCLUDED.step,
                 stability=EXCLUDED.stability, difficulty=EXCLUDED.difficulty, due=EXCLUDED.due,
                 last_review=EXCLUDED.last_review, reps=card_state.reps + 1,
                 lapses=card_state.lapses + EXCLUDED.lapses""",
            owner, card_id, int(updated.state), updated.step, updated.stability, updated.difficulty,
            updated.due, updated.last_review, 1 if lapse else 0)
        await con.execute(
            """INSERT INTO review_log (owner_id, card_id, rating, state_before, was_new, reviewed_at, due_after, duration_ms)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8)""",
            owner, card_id, int(rating), row["state"], row["state"] == NEW, now, updated.due, duration_ms)
    return {"due": updated.due.isoformat(), "state": int(updated.state)}


async def reset(con, owner: int, card_id: int):
    await con.execute("DELETE FROM card_state WHERE owner_id=$1 AND card_id=$2", owner, card_id)


def card_json(row) -> dict:
    return {
        "id": row["id"], "es": row["es"], "en": row["en"], "de": row["de"], "word_type": row["word_type"],
        "example_es": row["example_es"], "example_en": row["example_en"], "example_de": row["example_de"],
        "is_chilenismo": row["is_chilenismo"], "state": row["state"],
        "learned": row["state"] == REVIEW,
        "due": row["due"].isoformat() if row["due"] else None,
    }
