"""AWKWARD-CASES tests for the order tools (1 Dec 2026: stop basic mistakes).
Every real-world surprise that broke (or nearly broke) a tool gets a case here, so it can never happen twice.
Offline: no network, no Saral, no courier, no files written.   Run: python tools/order_status/test_edge_cases.py

Rule these tests protect: ONE BAD ITEM NEVER STOPS THE BATCH (flag it, keep going).
Add a case whenever a new odd status / missing field / failure shows up (see tools/DEV_CHECKLIST.md).
"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_orders as co
import fast_orders as fo

passed = failed = 0


def check(name, fn, expect=None, raises=None):
    global passed, failed
    try:
        got = fn()
        ok = raises is None and got == expect
        detail = f"got {got!r}"
    except BaseException as e:                      # SystemExit too
        ok = raises is not None and isinstance(e, raises)
        detail = f"raised {type(e).__name__}: {e}"
    passed += ok
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}, expected {expect if raises is None else raises.__name__}"))


def row(order):
    return {"tracking_link": f"https://glootnu.com/a/track/GN{order}", "status": "In Transit"}


def fake_capture(bad):
    """Stands in for co.capture_bobgo_channel: orders in `bad` raise Flag like the real one did on 1 Dec."""
    calls = []
    def cap(ctx, order):
        calls.append(order)
        if order in bad:
            raise co.Flag(bad[order])
        return "channel-ok"
    return cap, calls


real_capture = co.capture_bobgo_channel
try:
    # --- 1 Dec incident: first order 'Returned to sender' stopped the whole tracking step
    cap, calls = fake_capture({"123100": "unknown tracking status 'Returned to sender' - not written, please check"})
    co.capture_bobgo_channel = cap
    check("first order Returned to sender -> next order used", lambda: fo.connect_courier(None, [row(123100), row(123101)]), "channel-ok")
    check("  ...and it tried exactly 2 orders", lambda: calls, ["123100", "123101"])

    # --- 1 Dec: tracking number unknown to the courier (404) as the first row
    cap, calls = fake_capture({"123802": "Bob Go request failed for GN123802: HTTP Error 404: Not Found"})
    co.capture_bobgo_channel = cap
    check("first order 404 at courier -> next order used", lambda: fo.connect_courier(None, [row(123802), row(124000)]), "channel-ok")

    # --- both odd cases first, good one third
    cap, calls = fake_capture({"1": "Returned to sender", "2": "404"})
    co.capture_bobgo_channel = cap
    check("two bad then one good -> connects", lambda: fo.connect_courier(None, [row(1), row(2), row(3)]), "channel-ok")

    # --- every row bad: must stop with a clear message, not a raw traceback
    cap, calls = fake_capture({str(i): "bad" for i in range(20)})
    co.capture_bobgo_channel = cap
    check("all rows bad -> clear stop (SystemExit)", lambda: fo.connect_courier(None, [row(i) for i in range(20)]), raises=SystemExit)
    check("  ...tries at most 10", lambda: len(calls), 10)
finally:
    co.capture_bobgo_channel = real_capture

# --- statuses: known ones map, unknown ones FLAG (never guessed)
check("'Returned to sender' is flagged, not guessed", lambda: co.map_tracking_status("Returned to sender"), raises=co.Flag)
check("unknown status is flagged", lambda: co.map_tracking_status("Lost in space"), raises=co.Flag)
check("'Delivered' maps", lambda: co.map_tracking_status("Delivered"), "Delivered")
check("status case/space tolerant", lambda: co.map_tracking_status("  delivered "), "Delivered")

# --- tracking link parsing: odd links give no order (never crash)
check("normal tracking link", lambda: co.order_from_track_url("https://glootnu.com/a/track/GN123802"), "123802")
check("empty tracking link", lambda: bool(co.order_from_track_url("")), False)
check("non-Gloot link", lambda: bool(co.order_from_track_url("https://example.com/track/GN1")), False)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
