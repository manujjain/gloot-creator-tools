"""Offline tests for the order tool's fast path (Bob Go JSON). Run: python tools/order_status/test_fast.py
Fixtures are trimmed copies of real Bob Go responses (18 Nov: GN117481 Delivered, GN118941 In transit,
GN119026 Pending collection). No network, no Saral, no real files written."""
import copy, json, pathlib, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_orders as co

passed = failed = 0


def check(name, fn, expect=None, raises=None):
    global passed, failed
    try:
        got = fn()
        ok = raises is None and got == expect
        detail = f"got {got!r}"
    except Exception as e:
        ok = raises is not None and isinstance(e, raises)
        detail = f"raised {type(e).__name__}: {e}"
    passed += ok
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}, expected {expect if raises is None else raises.__name__}"))


def cp(status, friendly, time_, ts):
    return {"status": status, "status_friendly": friendly, "time": time_, "time_string": ts}


DELIVERED = {"shipment_tracking_reference": "UAT4TBRFQ", "status": "delivered", "status_friendly": "Delivered",
             "order_number": "#GN117481", "last_checkpoint_time": "2026-11-09 07:52:24+00:00",
             "checkpoints": [cp("delivered", "Delivered", "2026-11-09 09:52:24+02:00", "09:52"),
                             cp("out-for-delivery", "Out for delivery", "2026-11-09 09:48:42+02:00", "09:48"),
                             cp("delivery-assigned", "Delivery assigned", "2026-11-06 19:07:41+02:00", "19:07"),
                             cp("collected", "Collected", "2026-11-06 16:22:39+02:00", "16:22")]}
IN_TRANSIT = {"shipment_tracking_reference": "UATGTZ73M", "status": "in-transit", "status_friendly": "In transit",
              "order_number": "#GN118941", "last_checkpoint_time": "2026-11-17 16:21:31+00:00",
              "checkpoints": [cp("in-transit", "In transit", "2026-11-17 18:21:31+02:00", "18:21"),
                              cp("at-hub", "At hub", "2026-11-17 18:18:02+02:00", "18:18")]}
PENDING = {"shipment_tracking_reference": "UAT68ZXHV", "status": "pending-collection",
           "status_friendly": "Pending collection", "order_number": "#GN119026", "last_checkpoint_time": "",
           "checkpoints": []}


def mod(obj, **kw):
    o = copy.deepcopy(obj)
    o.update(kw)
    return o


# ---- status mapping (same TRACKING_STATUSES as the page path)
check("delivered -> Delivered", lambda: co.read_bobgo(DELIVERED, "117481"), "Delivered")
check("in transit -> In Transit", lambda: co.read_bobgo(IN_TRANSIT, "118941"), "In Transit")
check("pending collection -> Pending Collection", lambda: co.read_bobgo(PENDING, "119026"),
      "Pending Collection")
check("out for delivery -> Out for Delivery",
      lambda: co.read_bobgo(mod(IN_TRANSIT, status="out-for-delivery", status_friendly="Out for delivery"),
                            "118941"), "Out for Delivery")
check("unknown status -> Flag",
      lambda: co.read_bobgo(mod(IN_TRANSIT, status="returned-to-sender", status_friendly="Returned to sender"),
                            "118941"), raises=co.Flag)
check("status/status_friendly disagree -> Flag",
      lambda: co.read_bobgo(mod(IN_TRANSIT, status="delivered"), "118941"), raises=co.Flag)

# ---- verification (the order number replaces the saved-ID check on the fast path)
check("order number mismatch -> Flag", lambda: co.read_bobgo(IN_TRANSIT, "118942"), raises=co.Flag)
check("missing order number -> Flag", lambda: co.read_bobgo(mod(IN_TRANSIT, order_number=""), "118941"),
      raises=co.Flag)
check("shipment ref is not compared on the fast path",
      lambda: co.read_bobgo(mod(IN_TRANSIT, shipment_tracking_reference="OTHER"), "118941"), "In Transit")

# ---- delivery date (must equal what read_delivered_at gives from the page, and the sheet's '9 Nov, 9:52AM')
check("delivered date from checkpoints", lambda: co.fmt_delivery(co.delivered_at_from_bobgo(DELIVERED)),
      "9 Nov, 9:52AM")
PAGE_LINES = ["Shipping details", "Delivered", "DELIVERED", "9 Nov 2026", "09:52", "Tracking events",
              "Mon, 9 November 2026", "09:52", "Delivered", "09:48", "Out for delivery"]
check("same as read_delivered_at (page method)",
      lambda: co.delivered_at_from_bobgo(DELIVERED) == co.read_delivered_at(PAGE_LINES), True)
check("delivered time vs last_checkpoint mismatch -> Flag",
      lambda: co.delivered_at_from_bobgo(mod(DELIVERED, last_checkpoint_time="2026-11-09 08:10:00+00:00")),
      raises=co.Flag)
bad_ts = copy.deepcopy(DELIVERED); bad_ts["checkpoints"][0]["time_string"] = "10:52"
check("time_string disagrees -> Flag", lambda: co.delivered_at_from_bobgo(bad_ts), raises=co.Flag)
utc_ev = copy.deepcopy(DELIVERED); utc_ev["checkpoints"][0]["time"] = "2026-11-09 07:52:24+00:00"
check("non-SA courier time -> Flag", lambda: co.delivered_at_from_bobgo(utc_ev), raises=co.Flag)
check("no delivered event -> Flag", lambda: co.delivered_at_from_bobgo(IN_TRANSIT), raises=co.Flag)
evening = mod(DELIVERED, last_checkpoint_time="2026-11-09 13:05:10+00:00")
evening["checkpoints"] = [cp("delivered", "Delivered", "2026-11-09 15:05:10+02:00", "15:05")]
check("afternoon delivery formats as PM", lambda: co.fmt_delivery(co.delivered_at_from_bobgo(evening)),
      "9 Nov, 3:05PM")

# ---- routing in fast mode (the user 18 Nov)
row = lambda **kw: {"status": "In Transit", "tracking_link": "https://glootnu.com/a/track/GN118941", **kw}
check("tracking link + In Transit -> bobgo", lambda: co.fast_route(row()), "bobgo")
check("tracking link + Pending Collection -> bobgo", lambda: co.fast_route(row(status="Pending Collection")), "bobgo")
check("no tracking link -> keep status", lambda: co.fast_route(row(tracking_link="")), "keep")
check("non-GN link -> keep status", lambda: co.fast_route(row(tracking_link="https://example.com/x")), "keep")
check("To Be Fulfilled -> saral (even without link)", lambda: co.fast_route(row(status="To Be Fulfilled",
                                                                                  tracking_link="")), "saral")
check("new row (no status) -> saral", lambda: co.fast_route(row(status="", tracking_link="")), "saral")
check("Delivered -> saral (old path)", lambda: co.fast_route(row(status="Delivered")), "saral")

# ---- label rules
check("label kept when status unchanged",
      lambda: co.fast_label("track · Saral says Shipped", "Pending Collection", "Pending Collection"),
      "track · Saral says Shipped")
check("status change keeps a still-different Saral part",
      lambda: co.fast_label("track · Saral says Shipped", "Pending Collection", "In Transit"),
      "track · Saral says Shipped")
check("status change drops Saral part equal to new status",
      lambda: co.fast_label("track · Saral says In Transit", "Pending Collection", "In Transit"), "track")
check("status change never invents a Saral part", lambda: co.fast_label("track", "In Transit", "Delivered"), "track")
check("order N kept on change",
      lambda: co.fast_label("track · order 2 · In Transit", "In Transit", "Delivered"), "track · order 2 · Delivered")


# ---- fetch: exactly one shipment, one request at a time with a pause
class FakeResp:
    def __init__(self, body): self.body = body
    def read(self): return json.dumps(self.body).encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False


calls = []


def fake_urlopen(body):
    def f(req, timeout=None):
        calls.append((time.monotonic(), req.full_url, dict(req.header_items())))
        return FakeResp(body)
    return f


real_urlopen = co.urllib.request.urlopen
try:
    co.urllib.request.urlopen = fake_urlopen([IN_TRANSIT])
    check("fetch returns the one shipment", lambda: co.fetch_bobgo("118941", "chan")["status"], "in-transit")
    check("fetch sends order + channel",
          lambda: calls[-1][1], "https://api.bobgo.co.za/tracking?tracking_reference=GN118941&channel=chan")
    co.fetch_bobgo("118941", "chan")
    check("second request waits >= 1 s", lambda: calls[-1][0] - calls[-2][0] >= co.BOBGO_PAUSE_S - 0.01, True)
    co.urllib.request.urlopen = fake_urlopen([IN_TRANSIT, PENDING])
    check("two shipments -> Flag", lambda: co.fetch_bobgo("118941", "chan"), raises=co.Flag)
    co.urllib.request.urlopen = fake_urlopen([])
    check("no shipment -> Flag", lambda: co.fetch_bobgo("118941", "chan"), raises=co.Flag)

    def boom(req, timeout=None): raise OSError("network down")
    co.urllib.request.urlopen = boom
    check("network error -> Flag", lambda: co.fetch_bobgo("118941", "chan"), raises=co.Flag)

    # ---- fast_check end to end
    co.urllib.request.urlopen = fake_urlopen([DELIVERED])
    r = {"status": "In Transit", "tracking_label": "track", "delivered_at": "",
         "tracking_link": "https://glootnu.com/a/track/GN117481"}
    res = co.fast_check(r, "chan")
    check("fast_check delivered: status/date/link",
          lambda: (res["status"], res["delivered_at"], res["track_url"], res["tracking_link"], res["tracking_label"]),
          ("Delivered", "9 Nov, 9:52AM", "https://glootnu.com/a/track/GN117481",
           "https://glootnu.com/a/track/GN117481", "track"))
    res2 = co.fast_check({**r, "delivered_at": "9 Nov, 9:52AM"}, "chan", need_date=False)
    check("fast_check keeps existing date (need_date False)", lambda: res2["delivered_at"], "")
    check("fast_check wrong order in JSON -> Flag",
          lambda: co.fast_check({**r, "tracking_link": "https://glootnu.com/a/track/GN117482"}, "chan"),
          raises=co.Flag)
    check("fast_check without link -> Flag", lambda: co.fast_check({**r, "tracking_link": ""}, "chan"),
          raises=co.Flag)
finally:
    co.urllib.request.urlopen = real_urlopen

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
