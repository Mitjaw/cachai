"""Scheduler unit checks (pure functions, no database). Run inside the API image:
    docker run --rm -v $PWD/tests/srs_test.py:/t.py:ro --entrypoint python cachai-api /t.py
The owner-scoped queue and review paths are covered end to end by security_test.py."""
import sys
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

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
