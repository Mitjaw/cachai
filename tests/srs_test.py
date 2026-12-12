"""Scheduler checks. Pure-function tests run anywhere; the queue test talks
to the live API and REVIEWS REAL CARDS, then resets them — only run it on a
deck without real progress (or pass --unit-only)."""
import json, sys, urllib.request
from datetime import datetime, timezone

sys.path.insert(0, "/app")
fails = []
def ok(label, cond, extra=""):
    print(("  PASS  " if cond else "  FAIL  ") + label + ("" if cond else f"   {extra}"))
    if not cond: fails.append(label)

import srs
# Day rollover at 04:00 Santiago (UTC-3 in December).
s, e = srs.day_bounds(datetime(2026, 12, 12, 6, 59, tzinfo=timezone.utc))   # 03:59 local
ok("03:59 local belongs to the previous day", s == datetime(2026, 12, 11, 7, tzinfo=timezone.utc), s)
s, e = srs.day_bounds(datetime(2026, 12, 12, 7, 0, tzinfo=timezone.utc))    # 04:00 local
ok("04:00 local starts a new day", s == datetime(2026, 12, 12, 7, tzinfo=timezone.utc) and (e - s).days == 1, (s, e))
s, e = srs.day_bounds(datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc))    # winter, UTC-4
ok("winter offset (UTC-4) handled", s.hour == 8, s)
from datetime import timedelta as td
ok("interval format", [srs.fmt_interval(x) for x in (td(seconds=30), td(minutes=10), td(hours=5), td(days=3), td(days=75), td(days=800))]
   == ["1m", "10m", "5h", "3d", "2.5mo", "2.2y"])

if "--unit-only" in sys.argv:
    sys.exit(1 if fails else 0)

API = "http://127.0.0.1:8000/api"
def call(path, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body else "GET")
    return json.load(urllib.request.urlopen(req))

touched = []
n0 = call("/study/next")
a = n0["card"]; touched.append(a["id"])
ok("first card is new", a["queue"] == "new")
n1 = call("/study/review", {"card_id": a["id"], "rating": "good"})
ok("after Good, new count drops by one", n1["counts"]["new"] == n0["counts"]["new"] - 1, n1["counts"])
ok("after Good, one card is learning", n1["counts"]["learning"] == 1, n1["counts"])
b = n1["card"]; touched.append(b["id"])
ok("next card is a different new card, not the learning one", b["id"] != a["id"] and b["queue"] == "new", b)
n2 = call("/study/review", {"card_id": b["id"], "rating": "again"})
ok("Again keeps the card in learning", n2["counts"]["learning"] == 2, n2["counts"])
# Burn through the rest of today's new cards; learning cards must come back
# within the session (learn-ahead), not wait until tomorrow.
seen_learning = False
for _ in range(60):
    c = n2["card"]
    if c is None: break
    touched.append(c["id"])
    if c["queue"] == "learning": seen_learning = True
    n2 = call("/study/review", {"card_id": c["id"], "rating": "easy" if c["queue"] == "learning" else "good"})
ok("learning cards came back in the same session", seen_learning)
ok("new-card cap reached for today", n2["counts"]["new"] == 0 and n2["counts"]["new_today"] == n0["counts"]["new_limit"], n2["counts"])

# reset everything this test touched
import asyncio, asyncpg, os
async def reset():
    con = await asyncpg.connect(os.environ["DATABASE_URL"])
    ids = list(set(touched))
    await con.execute("DELETE FROM review_log WHERE card_id = ANY($1)", ids)
    await con.execute("UPDATE cards SET state=0, step=NULL, stability=NULL, difficulty=NULL, due=now(), last_review=NULL, reps=0, lapses=0 WHERE id = ANY($1)", ids)
    await con.close()
asyncio.run(reset())
print(f"reset {len(set(touched))} cards")
sys.exit(1 if fails else 0)
