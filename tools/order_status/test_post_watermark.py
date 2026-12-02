"""Offline tests for post_check's "checked up to" watermark (the user 19 Nov). No browser, no files.
Run: python tools/order_status/test_post_watermark.py"""
import sys, pathlib, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from post_check import to_consider, gap_flag, advance_upto, SAST

UTC = dt.timezone.utc
DELIV = dt.date(2026, 11, 5)          # delivered 5 Nov (SA date)


def T(day, hour=12):
    return dt.datetime(2026, 11, day, hour, tzinfo=UTC)


def P(code, day, hour=12, pinned=False):
    return {"code": code, "posted": T(day, hour), "pinned": pinned}


def window(*posts):                   # newest first, like load_profile
    return sorted(posts, key=lambda x: x["posted"], reverse=True)


fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS" if ok else "FAIL"), name, "->", got, "" if ok else f"(want {want})")


# 1. first run (no watermark): today's behaviour = every post on/after the delivery date
w = window(P("a", 3), P("b", 6), P("c", 8))
check("first run considers all after delivery", [x["code"] for x in to_consider(w, None, DELIV)], ["c", "b"])
dec = {"a": None, "b": "not_gloot", "c": "gloot"}.get
check("first run advances to newest handled", advance_upto(w, dec, None, DELIV, False), T(8))

# 2. advance: only posts after the watermark are considered; all handled -> moves to the newest
w = window(P("a", 6), P("b", 8), P("c", 10), P("d", 12))
check("skips posts up to watermark", [x["code"] for x in to_consider(w, T(8), DELIV)], ["d", "c"])
dec = {"c": "gloot", "d": "not_gloot"}.get
check("advance past handled posts", advance_upto(w, dec, T(8), DELIV, False), T(12))
check("excluded (still decision gloot) counts as handled",
      advance_upto(w, {"c": "gloot", "d": "gloot"}.get, T(8), DELIV, False), T(12))
check("no new posts -> unchanged", advance_upto(window(P("a", 6), P("b", 8)), dec, T(8), DELIV, False), T(8))

# 3. pending blocks advance: stops just below the pending post, so it is re-seen next run
w = window(P("c", 10), P("d", 12), P("e", 14))
dec = {"c": "gloot", "d": "pending", "e": "gloot"}.get
check("pending blocks advance", advance_upto(w, dec, T(8), DELIV, False), T(10))
dec = {"c": "pending", "d": "gloot", "e": "gloot"}.get
check("pending oldest keeps watermark", advance_upto(w, dec, T(8), DELIV, False), T(8))
check("unprocessed (no decision) blocks too", advance_upto(w, {"c": "gloot"}.get, T(8), DELIV, False), T(10))
check("pending re-considered next run", "d" in [x["code"] for x in to_consider(w, T(10), DELIV)], True)
check("first run with pending oldest -> no watermark",
      advance_upto(window(P("c", 10), P("d", 12)), {"c": "pending", "d": "gloot"}.get, None, DELIV, False), None)

# 4. pinned post: an OLD pinned post at the top of the grid is judged by posted time, not grid order
pinned_old = P("pin", 2, pinned=True)
w = [pinned_old] + window(P("c", 10), P("d", 12))          # grid order: pinned first
check("pinned old post not considered", sorted(x["code"] for x in to_consider(w, T(8), DELIV)), ["c", "d"])
check("pinned old post doesn't move watermark back",
      advance_upto(w, {"c": "gloot", "d": "gloot"}.get, T(8), DELIV, False), T(12))
pinned_new = P("pin2", 11, pinned=True)
w = window(P("c", 10), pinned_new, P("d", 12))
check("pinned new pending post blocks like any other",
      advance_upto(w, {"c": "gloot", "pin2": "pending", "d": "gloot"}.get, T(8), DELIV, False), T(10))
# full window of 9 where an old pinned post sits in it: the pinned one must not hide a gap
w = [P("pin", 2, pinned=True)] + [P(f"n{i}", 10 + i) for i in range(8)]
check("pinned old post doesn't hide a >9 gap", gap_flag(w, T(8), DELIV, 9) is not None, True)

# 5. >9 flag: all 9 latest non-pinned are newer than the watermark -> flag, watermark kept
w = window(*[P(f"n{i}", 10 + i) for i in range(9)])
g = gap_flag(w, T(8), DELIV, 9)
check(">9 flag raised", g is not None and "more than 9 new posts" in g, True)
check(">9 flag keeps watermark", advance_upto(w, lambda c: "gloot", T(8), DELIV, bool(g)), T(8))
w2 = window(P("old", 7), *[P(f"n{i}", 10 + i) for i in range(8)])
check("no flag when oldest is at/below watermark", gap_flag(w2, T(8), DELIV, 9), None)
check("no flag when window not full", gap_flag(window(*[P(f"n{i}", 10 + i) for i in range(5)]), T(8), DELIV, 9), None)
check("no flag on first run", gap_flag(w, None, DELIV, 9), None)
w3 = window(*[P(f"n{i}", 1 + i) for i in range(9)])     # 1..9 Nov; gap below 1 Nov is before delivery
check("no flag when unseen gap is before delivery", gap_flag(w3, dt.datetime(2026, 10, 20, tzinfo=UTC), DELIV, 9), None)

# 6. delivery-date floor (SA date): before-delivery posts never considered but don't block the watermark
w = window(P("pre1", 3), P("pre2", 4), P("c", 6))
check("floor: only on/after delivery", [x["code"] for x in to_consider(w, None, DELIV)], ["c"])
check("floor: pre-delivery posts let it advance", advance_upto(w, {"c": "gloot"}.get, None, DELIV, False), T(6))
check("floor: pre-delivery only -> moves to newest pre-delivery", advance_upto(window(P("pre1", 3)), {}.get, None, DELIV, False), T(3))
# 4 Nov 23:00 UTC = 5 Nov 01:00 SAST -> on the delivery date in SA time
edge = {"code": "edge", "posted": dt.datetime(2026, 11, 4, 23, tzinfo=UTC), "pinned": False}
check("floor uses SA date", [x["code"] for x in to_consider([edge], None, DELIV)], ["edge"])
check("SA date of edge post", edge["posted"].astimezone(SAST).date(), DELIV)

print(f"\n{'ALL PASSED' if not fails else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
