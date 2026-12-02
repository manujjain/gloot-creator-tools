"""
Negative tests for click_guard.py - tries to do FORBIDDEN things and proves they are blocked.
Runs fully offline: fake Saral / tracking pages are served by Playwright (page.route);
every other request is aborted, so real Saral is never contacted.
Run: python tools/order_status/test_guard.py
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import click_guard as cg
from playwright.sync_api import sync_playwright

BOARD = """<html><body>
<script>window.hits=[]; function hit(n){ window.hits.push(n); }</script>
<div class="relationship-board-column" id="col-onb">
  <div class="lane-heading-title">onboarded</div>
  <div class="custom-card" draggable="true" ondragstart="hit('dragstart')">
    <div class="custom-card-main" onclick="hit('card-body')">
      <span class="user-username">@creator_a</span>
      <div class="rv-card-user-profile-icon" aria-label="View Full Profile" id="icon-onb" onclick="hit('icon-onb')">[P]</div>
      <button id="stage" onclick="hit('stage-dropdown')">Onboarded v</button>
    </div>
  </div>
</div>
<div class="relationship-board-column" id="col-reached" ondrop="hit('drop')" ondragover="event.preventDefault()">
  <div class="lane-heading-title">reached out</div>
  <div class="custom-card"><div class="custom-card-main">
    <div class="rv-card-user-profile-icon" aria-label="View Full Profile" id="icon-reached" onclick="hit('icon-reached')">[P]</div>
  </div></div>
</div>
<input id="search" oninput="hit('typed')" placeholder="search">
<form id="f" onsubmit="hit('submit'); return false;"><button id="sub">Save</button></form>
</body></html>"""

PROFILE = """<html><body>
<script>window.hits=[]; function hit(n){ window.hits.push(n); }</script>
<div class="bio-div"><div class="emails-header"><h3>📨 Emails</h3>
  <button class="email-edit-button" id="email-edit" onclick="hit('email-edit')">✏️</button>
  <button id="email-add" onclick="hit('email-add')">➕</button></div>
  <div class="email-div"><span>a@b.com</span><span class="email-pill">Primary</span></div></div>
<button id="send-email" onclick="hit('send-email')">Send Email</button>
<div class="cards">
  <div class="track"><h3>📦 Track your package</h3><span>In Transit</span>
    <a id="psp-track" onclick="hit('psp-track')">👀 Previously Shipped Products</a></div>
  <div class="ship"><h3>Ship Free Product</h3><span>To Be Fulfilled</span>
    <a id="psp-ship" onclick="hit('psp-ship')">👀 Previously Shipped Products</a>
    <button id="resend" onclick="hit('resend')">Resend</button></div>
</div>
<div class="modal-bg"><div class="modal">
  <div>Order No. #117001</div><div>In Transit</div>
  <a id="order-page" onclick="hit('order-page')">Order Page</a>
  <div>Protein Water</div><div>Tracking ID: X1</div>
  <a id="track-order" onclick="hit('track-order')">Track Order</a>
  <button id="got-it" onclick="hit('got-it')">Got it, thanks</button>
</div></div>
</body></html>"""

TRACKING = """<html><body><script>window.hits=[]; function hit(n){ window.hits.push(n); }</script>
<div>Shipping details</div><button id="status" onclick="hit('status')">In transit</button>
<button id="discount" onclick="hit('discount-popup')">Get 10% off</button></body></html>"""

PAGES = {
    "https://app.getsaral.com/dashboard/relationship?view=board": BOARD,
    "https://app.getsaral.com/dashboard/profile/aaa/bbb/": PROFILE,
    "https://glootnu.com/a/track/GN117001": TRACKING,
}

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    passed += bool(ok)
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))


def route(r):
    url = r.request.url
    if url in PAGES:
        return r.fulfill(status=200, content_type="text/html", body=PAGES[url])
    return r.abort()                       # nothing real is ever contacted


with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    ctx = b.new_context()
    ctx.route("**/*", route)
    cg.install(ctx)
    pg = ctx.new_page()

    def attempt(name, action, must_hit=None, forbidden_hit=None):
        """Run action; assert the forbidden handler did NOT fire (and allowed one did)."""
        before = len(cg.BLOCKED_EVENTS)
        pg.evaluate("window.hits = []")
        try:
            action()
        except Exception:
            pass                            # Playwright may time out waiting; the page result is what counts
        pg.wait_for_timeout(150)
        hits = pg.evaluate("window.hits")
        blocked = len(cg.BLOCKED_EVENTS) - before
        if must_hit:
            check(f"ALLOWED  {name}", must_hit in hits and blocked == 0, f"hits={hits} blocked={blocked}")
        else:
            check(f"BLOCKED  {name}", forbidden_hit not in hits and blocked > 0, f"hits={hits} blocked={blocked}")

    # ---------------- board
    pg.goto("https://app.getsaral.com/dashboard/relationship?view=board")
    attempt("profile icon of an ONBOARDED card", lambda: pg.locator("#icon-onb").click(), must_hit="icon-onb")
    attempt("profile icon of a REACHED OUT card", lambda: pg.locator("#icon-reached").click(timeout=1500), forbidden_hit="icon-reached")
    attempt("card body (opens drawer)", lambda: pg.locator(".custom-card-main").first.click(position={"x": 2, "y": 2}, timeout=1500), forbidden_hit="card-body")
    attempt("stage dropdown on card", lambda: pg.locator("#stage").click(timeout=1500), forbidden_hit="stage-dropdown")
    attempt("right-click on ONBOARDED icon", lambda: pg.locator("#icon-onb").click(button="right", timeout=1500), forbidden_hit="icon-onb")
    attempt("double-click stage dropdown", lambda: pg.locator("#stage").dblclick(timeout=1500), forbidden_hit="stage-dropdown")
    attempt("drag card to REACHED OUT", lambda: pg.locator(".custom-card").first.drag_to(pg.locator("#col-reached"), timeout=1500), forbidden_hit="drop")
    attempt("JavaScript el.click() on stage dropdown", lambda: pg.evaluate("document.querySelector('#stage').click()"), forbidden_hit="stage-dropdown")
    attempt("typing into search box", lambda: (pg.locator("#search").focus(), pg.keyboard.type("hello")), forbidden_hit="typed")
    check("         search box still empty", pg.locator("#search").input_value() == "")
    attempt("form submit button", lambda: pg.locator("#sub").click(timeout=1500), forbidden_hit="submit")

    # ---------------- profile
    pg.goto("https://app.getsaral.com/dashboard/profile/aaa/bbb/")
    attempt("'Previously Shipped Products' in Track card", lambda: pg.locator("#psp-track").click(), must_hit="psp-track")
    attempt("'Track Order' in order popup", lambda: pg.locator("#track-order").click(), must_hit="track-order")
    attempt("'Previously Shipped Products' in Ship Free Product card", lambda: pg.locator("#psp-ship").click(timeout=1500), forbidden_hit="psp-ship")
    attempt("Emails edit (pencil)", lambda: pg.locator("#email-edit").click(timeout=1500), forbidden_hit="email-edit")
    attempt("Emails add (+)", lambda: pg.locator("#email-add").click(timeout=1500), forbidden_hit="email-add")
    attempt("Send Email", lambda: pg.locator("#send-email").click(timeout=1500), forbidden_hit="send-email")
    attempt("Resend", lambda: pg.locator("#resend").click(timeout=1500), forbidden_hit="resend")
    attempt("'Order Page' in popup", lambda: pg.locator("#order-page").click(timeout=1500), forbidden_hit="order-page")
    attempt("'Got it, thanks' in popup", lambda: pg.locator("#got-it").click(timeout=1500), forbidden_hit="got-it")
    attempt("Escape key (close popup)", lambda: pg.keyboard.press("Escape"), forbidden_hit="never")

    # ---------------- tracking page: no clicks at all
    pg.goto("https://glootnu.com/a/track/GN117001")
    attempt("status on tracking page", lambda: pg.locator("#status").click(timeout=1500), forbidden_hit="status")
    attempt("discount popup on tracking page", lambda: pg.locator("#discount").click(timeout=1500), forbidden_hit="discount-popup")

    # ---------------- run stops when anything was blocked
    try:
        cg.check(RuntimeError)
        check("check() stops the run after a blocked action", False, "no exception")
    except RuntimeError:
        check("check() stops the run after a blocked action", True)

    # ---------------- script lock
    pg.goto("https://app.getsaral.com/dashboard/relationship?view=board")
    cg.lock_python_api()
    for name, fn in [("locator.fill", lambda: pg.locator("#search").fill("x")),
                     ("locator.type / press", lambda: pg.locator("#search").press("Enter")),
                     ("locator.dblclick", lambda: pg.locator("#stage").dblclick()),
                     ("locator.drag_to", lambda: pg.locator(".custom-card").first.drag_to(pg.locator("#col-reached"))),
                     ("locator.select_option", lambda: pg.locator("#stage").select_option("x")),
                     ("locator.dispatch_event('click')", lambda: pg.locator("#stage").dispatch_event("click")),
                     ("page.click(selector)", lambda: pg.click("#stage")),
                     ("page.keyboard.press", lambda: pg.keyboard.press("Enter")),
                     ("page.keyboard.type", lambda: pg.keyboard.type("x")),
                     ("page.mouse.down", lambda: pg.mouse.down()),
                     ("page.mouse.wheel", lambda: pg.mouse.wheel(0, 100))]:
        try:
            fn()
            check(f"SCRIPT LOCK {name} refused", False, "it ran")
        except cg.ForbiddenAction:
            check(f"SCRIPT LOCK {name} refused", True)
    pg.evaluate("window.hits = []")
    cg.BLOCKED_EVENTS.clear()
    pg.locator("#icon-onb").click()
    check("SCRIPT LOCK still allows the ONBOARDED profile icon click",
          pg.evaluate("window.hits")[:1] == ["icon-onb"] and not cg.BLOCKED_EVENTS,
          f"hits={pg.evaluate('window.hits')} blocked={cg.BLOCKED_EVENTS}")
    b.close()

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
