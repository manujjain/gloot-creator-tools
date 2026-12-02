"""Offline tests for the text parsers and matching rules. Run: python tools/order_status/test_parsers.py"""
import sys, pathlib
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


REAL_POPUP = """Previously Shipped Products

Kauthar ...

Order No. #117001

In Transit

Order Page

Protein & Fibre Fix

Title 🌸 Lychee • Qty: 1

ZAR699.00
Created on
31 Oct, 2026
Total Products: 1
•
Total Value: ZAR699
Tracking ID: UATZ9VCWP
Track Order
Got it, thanks"""

TWO_PRODUCTS_NO_VARIATION = """Order No. #117089
Shipped
Order Page
Protein Water
Title 🌸 Lychee • Qty: 1
ZAR399.00
Gloot Snooze Gummies
Qty: 1
ZAR199.00
Created on 01 Nov, 2026
Tracking ID: UATQDWZZL
Track Order"""

QTY_TWO_AND_REPEAT = """Order No. #200
Shipped
Snooze Gummies
Title Strawberry • Qty: 2
ZAR10
Snooze Gummies
Title Mango • Qty: 1
ZAR10
Created on 01 Nov, 2026
Tracking ID: T1
Track Order"""

TWO_ORDERS = """Order No. #100
Delivered
Glow Gummies
Qty: 1
ZAR1
Created on 20 Oct, 2026
Tracking ID: OLD1
Track Order
Order No. #101
In Transit
Loaded Water Energy
Title Berry • Qty: 1
ZAR1
Created on 02 Nov, 2026
Tracking ID: NEW1
Track Order"""

# --- popup parsing
check("real popup: title only, variation dropped",
      lambda: co.parse_popup(REAL_POPUP)[0]["products"], ["Protein & Fibre Fix"])
check("real popup: order no / status / tracking id",
      lambda: {k: co.parse_popup(REAL_POPUP)[0][k] for k in ("order", "status", "tracking_id")},
      {"order": "117001", "status": "In Transit", "tracking_id": "UATZ9VCWP"})
check("product without variation line",
      lambda: co.parse_popup(TWO_PRODUCTS_NO_VARIATION)[0]["products"], ["Protein Water", "Gloot Snooze Gummies"])
check("Qty 2 listed twice + same title repeated",
      lambda: co.parse_popup(QTY_TWO_AND_REPEAT)[0]["products"], ["Snooze Gummies"] * 3)
check("two orders: products from both",
      lambda: [p for o in co.parse_popup(TWO_ORDERS) for p in o["products"]], ["Glow Gummies", "Loaded Water Energy"])
check("two orders: dates parsed for 'latest' pick",
      lambda: [o["created"].strftime("%Y-%m-%d") for o in co.parse_popup(TWO_ORDERS)], ["2026-10-20", "2026-11-02"])
check("empty popup is flagged", lambda: co.parse_popup("Previously Shipped Products\nGot it, thanks"), raises=co.Flag)
check("price line where title should be is flagged",
      lambda: co.parse_popup("Order No. #1\nShipped\nZAR10\nQty: 1"), raises=co.Flag)

# --- tracking status mapping
for raw, exp in [("Delivered", "Delivered"), ("Out for delivery", "Out for Delivery"),
                 ("Failed delivery", "Failed Delivery"),
                 ("In transit", "In Transit"), ("Collected", "In Transit"), ("At destination hub", "In Transit")]:
    check(f"tracking '{raw}' -> {exp}", lambda r=raw: co.map_tracking_status(r), exp)
for raw in ["Undelivered", "Delivery failed", "Returned to sender", "Not delivered", ""]:
    check(f"tracking '{raw}' is flagged, not guessed", lambda r=raw: co.map_tracking_status(r), raises=co.Flag)

# --- delivery date (real Kauthar tracking page text, browser in SA time)
import datetime as dt
TRACK_SA = ["UATZ9VCWP", "CREATED", "2 Nov 2026", "04:47", "COLLECTED", "3 Nov 2026", "16:37", "IN TRANSIT",
            "3 Nov 2026", "16:37", "OUT FOR DELIVERY", "5 Nov 2026", "07:48", "DELIVERED", "5 Nov 2026", "10:48",
            "Shipping details", "Delivered", "Shipment", "UATZ9VCWP", "Tracking events", "Thu, 5 November 2026",
            "10:48", "Delivered", "PIN entered successfully", "10:46", "Out for delivery",
            "Tue, 3 November 2026", "16:37", "Collected"]
TRACK_IST = [x if x != "10:48" or i > 16 else "14:18" for i, x in enumerate(TRACK_SA)]  # bar in India time
check("delivered time read from events list", lambda: co.read_delivered_at(TRACK_SA), dt.datetime(2026, 11, 5, 10, 48))
check("format '5 Nov, 10:48AM'", lambda: co.fmt_delivery(dt.datetime(2026, 11, 5, 10, 48)), "5 Nov, 10:48AM")
check("format PM / no leading zero", lambda: co.fmt_delivery(dt.datetime(2026, 11, 12, 15, 5)), "12 Nov, 3:05PM")
check("format midnight", lambda: co.fmt_delivery(dt.datetime(2026, 11, 1, 0, 7)), "1 Nov, 12:07AM")
check("format noon", lambda: co.fmt_delivery(dt.datetime(2026, 11, 1, 12, 0)), "1 Nov, 12:00PM")
check("browser in wrong timezone -> mismatch flagged", lambda: co.read_delivered_at(TRACK_IST), raises=co.Flag)
check("no Delivered event -> flagged",
      lambda: co.read_delivered_at(["Tracking events", "Thu, 5 November 2026", "07:48", "Out for delivery"]), raises=co.Flag)
check("delivery date cell round-trip",
      lambda: co.SheetBase._delivery(co.hyperlink("https://glootnu.com/a/track/GN117001", "5 Nov, 10:48AM")),
      {"delivered_at": "5 Nov, 10:48AM", "track_url": "https://glootnu.com/a/track/GN117001"})

# --- email validation
for good in ["kristensolomons@gmail.com", "tiangkabo1@icloud.com", "a.b+c@sub.co.za"]:
    check(f"email ok: {good}", lambda g=good: bool(co.EMAIL_RE.match(g)), True)
for bad in ["kristensolomons@gmai...", "neebadt@gmail", "two@a.com three@b.com", "Primary", ""]:
    check(f"email rejected: {bad!r}", lambda b=bad: bool(co.EMAIL_RE.match(b)), False)

# --- Saral badge reading (uses card text)
class FakeCard:
    def __init__(self, t): self.t = t
    def inner_text(self): return self.t
check("badge: In Transit", lambda: co.read_badge(FakeCard("📦 Track your package\nTrack\nX\nZAR 1\nIn Transit\n👀 Previously Shipped Products")), "In Transit")
check("badge: To be fulfilled (any case)", lambda: co.read_badge(FakeCard("Track your package\nTo Be Fulfilled")), "To Be Fulfilled")
check("badge: none -> flagged", lambda: co.read_badge(FakeCard("Track your package\nX")), raises=co.Flag)
check("badge: two statuses -> flagged", lambda: co.read_badge(FakeCard("Shipped\nDelivered")), raises=co.Flag)
check("badge: unknown wording -> flagged", lambda: co.read_badge(FakeCard("Cancelled")), raises=co.Flag)

# --- handle matching (cards truncate long handles)
check("handle exact", lambda: co.handle_matches("@s.inevaa", "s.inevaa"), True)
check("handle case-insensitive", lambda: co.handle_matches("@Abc", "abc"), True)
check("handle different", lambda: co.handle_matches("@abc", "abcd"), False)
check("handle truncated prefix", lambda: co.handle_matches("@miyelani_the_teache...", "miyelani_the_teacher_sa"), True)
check("handle truncated wrong", lambda: co.handle_matches("@miyelani_the_teache...", "someone_else"), False)

# --- sheet cell helpers
check("hyperlink formula round-trip",
      lambda: co.url_from_cell(co.hyperlink("https://app.getsaral.com/dashboard/profile/a/b/", "Open in Saral")),
      "https://app.getsaral.com/dashboard/profile/a/b/")
check("profile link label = creator name (emoji + quotes survive)",
      lambda: co.label_from_cell(co.hyperlink("https://x/p/", 'Kauthar 💕 "UGC"')), 'Kauthar 💕 "UGC"')
check("url survives a name with quotes",
      lambda: co.url_from_cell(co.hyperlink("https://x/p/", 'A "B"')), "https://x/p/")
check("label from raw url is empty", lambda: co.label_from_cell("https://x/p/"), "")
check("raw pasted url accepted", lambda: co.url_from_cell(" https://x.com/a "), "https://x.com/a")
check("ig handle from url", lambda: co.handle_from_ig("https://www.instagram.com/S.Inevaa/"), "s.inevaa")

# --- read_email against small offline HTML pages (local headless browser, no Saral)
from playwright.sync_api import sync_playwright


def email_html(rows, extra=""):
    body = "".join(
        f'<div class="email-div">{"<span class=email-pill>Primary</span>" if prim else ""}'
        f'<div aria-label="{aria}"><span>{shown}</span></div></div>' for shown, aria, prim in rows)
    return (f'<div class="bio-div"><div class="emails-header"><h3>📨 Emails</h3></div>{body}</div>'
            f'<div class="bio-div"><p>PayPal: paypal.person@gmail.com</p></div>{extra}')


with sync_playwright() as _p:
    _b = _p.chromium.launch(headless=True)
    _pg = _b.new_page()

    def email_from(html):
        _pg.set_content(html)
        return co.read_email(_pg)

    check("email: plain primary", lambda: email_from(email_html([("kristensolomons@gmail.com", "kristensolomons@gmail.com", True)])),
          "kristensolomons@gmail.com")
    check("email: shortened on screen -> full address from aria-label",
          lambda: email_from(email_html([("michelledevilliers1613@gmail.c...", "michelledevilliers1613@gmail.com", True)])),
          "michelledevilliers1613@gmail.com")
    check("email: shortened but aria-label is a different address -> flagged",
          lambda: email_from(email_html([("michelledevilliers1613@gmail.c...", "someone.else@gmail.com", True)])), raises=co.Flag)
    check("email: shortened and no aria-label address -> flagged",
          lambda: email_from(email_html([("michelledevilliers1613@gmail.c...", "", True)])), raises=co.Flag)
    check("email: Primary row picked, secondary ignored",
          lambda: email_from(email_html([("second@gmail.com", "second@gmail.com", False), ("first@gmail.com", "first@gmail.com", True)])),
          "first@gmail.com")
    check("email: no Primary row -> flagged",
          lambda: email_from(email_html([("x@gmail.com", "x@gmail.com", False)])), raises=co.Flag)
    check("email: PayPal/bio email never used when Emails section missing",
          lambda: email_from('<div class="bio-div"><p>PayPal: paypal.person@gmail.com</p></div>'), raises=co.Flag)
    _b.close()

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
