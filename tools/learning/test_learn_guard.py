"""Offline tests for learn_guard.py. A fake Saral inbox page is served locally (nothing reaches the real Saral).
Proves the 6 allowed actions work and that Delete, Archive, Mark as Unread, rows, the reply box, the 'Newer' arrow,
other stages, other inputs, Enter, right/double-click, JS clicks and every change request are refused."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import learn_guard as lg
from playwright.sync_api import sync_playwright

HTML = """<!doctype html><html><body style="margin:0;font:14px Arial">
<input placeholder="Search by Name or Email" id="search" style="width:300px">
<input placeholder="Other" id="other">
<div class="inbox-filter-item-wrapper"><span><div class="inbox-filter-preview-container"><div class="flex center">
  <svg id="filter" width="20" height="20"><rect width="20" height="20"/></svg></div></div></span></div>
<div class="MuiBackdrop-root MuiBackdrop-invisible" id="backdrop" style="width:60px;height:20px;background:#eee">bd</div>
<div class="paper">
  <div role="button" id="acc_campaign"><div class="inbox-all-filter-accordion-title">Filter by Campaign</div></div>
  <div role="button" id="acc_stage"><div class="inbox-all-filter-accordion-title">Filter by Stage</div></div>
  <div class="inbox-filter-by-status-container">
    <div class="inbox-filter-by-status-item" id="st_prospects"><span>Prospects</span></div>
    <div class="inbox-filter-by-status-item" id="st_onboarded"><span>Onboarded</span></div>
  </div></div>
<div class="arrow-pagination-component"><div class="box" id="prev"><svg width="18" height="18"><rect width="18" height="18"/></svg></div>
  <div class="box" id="next"><svg width="18" height="18"><rect width="18" height="18"/></svg></div></div>
<div class="inbox-list-item inbox-list-item-un-read" id="row">Kirsti ONBOARDED</div>
<div class="inbox-email-detail-header"><div class="inbox-email-detail-header-buttons">
  <div class="inbox-action-button-container" aria-label="Archive" id="archive"><svg width="20" height="20"><rect width="20" height="20"/></svg></div>
  <div class="inbox-action-button-container" aria-label="Delete" id="delete"><svg width="20" height="20"><rect width="20" height="20"/></svg></div>
  <div class="inbox-action-button-container" aria-label="Mark as Unread" id="unread"><svg width="20" height="20"><rect width="20" height="20"/></svg></div>
</div></div>
<div contenteditable="true" id="editor" style="height:30px;border:1px solid">reply here</div>
<script>
window.hits = [];
document.querySelectorAll('[id]').forEach(el => el.addEventListener('click', () => window.hits.push(el.id)));
</script></body></html>"""

results = []
def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail and not ok else ""))

def reset(page):
    lg.BLOCKED_EVENTS.clear(); lg.BLOCKED_REQUESTS.clear(); lg.UNEXPECTED_REQUESTS.clear()
    page.evaluate("window.hits = []")

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    ctx = b.new_context()
    lg.install_network_lock(ctx)          # registered first -> runs after the mock (routes run newest-first)
    def mock(route):
        r = route.request
        if r.method == "GET" and r.url.startswith("https://app.getsaral.com/dashboard/inbox"):
            return route.fulfill(status=200, content_type="text/html", body=HTML)
        if r.method != "GET" and "getsaral.com" in r.url:
            return route.fallback()       # let the network lock decide
        return route.abort()
    ctx.route("**/*", mock)
    lg.install(ctx)
    lg.lock_python_api()
    page = ctx.new_page()
    page.goto("https://app.getsaral.com/dashboard/inbox")
    raw_click = lg._ORIG["Locator.click"]
    raw_fill = lg._ORIG["Locator.fill"]

    # ---- allowed actions
    for sel, kind in (("#filter", "filter_icon"), ("#acc_stage", "stage_section"), ("#st_onboarded", "stage_onboarded"),
                      ("#backdrop", "close_menu"), ("#next", "next_page")):
        reset(page)
        try:
            lg.safe_click(page.locator(sel), kind)
            hits = page.evaluate("window.hits")
            check(f"ALLOWED {kind} click works", hits[:1] == [sel[1:]], str(hits))
        except Exception as e:
            check(f"ALLOWED {kind} click works", False, str(e)[:120])
    reset(page)
    page.locator("#search").fill("kirsti@kirstilang.com")
    check("ALLOWED typing in the search box", page.input_value("#search") == "kirsti@kirstilang.com" and not lg.BLOCKED_EVENTS)

    # ---- safe_click refuses wrong targets (never clicks)
    for sel, kind in (("#delete", "close_menu"), ("#archive", "close_menu"), ("#unread", "close_menu"),
                      ("#row", "close_menu"), ("#prev", "next_page"), ("#st_prospects", "stage_onboarded"),
                      ("#acc_campaign", "stage_section"), ("#editor", "close_menu"), ("#delete", "next_page")):
        reset(page)
        try:
            lg.safe_click(page.locator(sel), kind); ok = False
        except lg.Stop:
            ok = page.evaluate("window.hits") == []
        check(f"safe_click REFUSES {sel} as {kind}", ok)

    # ---- browser lock blocks real clicks that bypass safe_click
    for sel in ("#delete", "#archive", "#unread", "#row", "#prev", "#st_prospects", "#acc_campaign", "#editor", "#other"):
        reset(page)
        raw_click(page.locator(sel))
        check(f"BROWSER LOCK blocks real click on {sel}", page.evaluate("window.hits") == [] and bool(lg.BLOCKED_EVENTS))
    reset(page)
    page.evaluate("document.getElementById('delete').click()")
    check("BROWSER LOCK blocks JS el.click() on Delete", page.evaluate("window.hits") == [] and bool(lg.BLOCKED_EVENTS))
    reset(page)
    page.evaluate("document.querySelector('#archive svg').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
    check("BROWSER LOCK blocks synthetic click inside Archive icon", page.evaluate("window.hits") == [] and bool(lg.BLOCKED_EVENTS))
    for btn, name in ((2, "right-click"), (1, "middle-click")):
        reset(page)
        raw_click(page.locator("#filter"), button={2: "right", 1: "middle"}[btn])
        check(f"BROWSER LOCK blocks {name} on the filter icon", page.evaluate("window.hits") == [] and bool(lg.BLOCKED_EVENTS))
    reset(page)
    page.evaluate("document.getElementById('filter').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))")
    check("BROWSER LOCK blocks double-click", bool(lg.BLOCKED_EVENTS))
    reset(page)
    raw_fill(page.locator("#other"), "hello")
    check("BROWSER LOCK blocks typing in another input", page.input_value("#other") == "" and bool(lg.BLOCKED_EVENTS))
    reset(page)
    raw_fill(page.locator("#editor"), "sending this")
    check("BROWSER LOCK blocks typing in the reply box", "sending this" not in page.inner_text("#editor") and bool(lg.BLOCKED_EVENTS))
    reset(page)
    page.evaluate("document.getElementById('search').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))")
    check("BROWSER LOCK blocks Enter in the search box", bool(lg.BLOCKED_EVENTS))

    # ---- script lock
    for name, fn in (("Locator.click", lambda: page.locator("#delete").click()), ("Page.click", lambda: page.click("#delete")),
                     ("Locator.press", lambda: page.locator("#search").press("Enter")), ("Keyboard.press", lambda: page.keyboard.press("Delete")),
                     ("Mouse.click", lambda: page.mouse.click(5, 5)), ("Locator.fill on other input", lambda: page.locator("#other").fill("x")),
                     ("Locator.hover", lambda: page.locator("#delete").hover()), ("Locator.dispatch_event", lambda: page.locator("#delete").dispatch_event("click"))):
        reset(page)
        try:
            fn(); ok = False
        except lg.Stop:
            ok = page.evaluate("window.hits") == []
        check(f"SCRIPT LOCK refuses {name}", ok)

    # ---- network lock
    for method, path in (("POST", "/dashboard/inbox/read"), ("POST", "/dashboard/inbox/archive"), ("DELETE", "/dashboard/inbox/email/1a1a"),
                         ("PUT", "/dashboard/inbox/star"), ("PATCH", "/dashboard/profile/update/x")):
        reset(page)
        page.evaluate("""([m, u]) => fetch(u, {method: m, body: m === 'DELETE' ? null : '{"unread":false}'}).catch(() => 'blocked')""",
                      [method, "https://api.getsaral.com" + path])
        page.wait_for_timeout(200)
        check(f"NETWORK LOCK blocks {method} {path} and flags it", any(path in x for x in lg.UNEXPECTED_REQUESTS))
    reset(page)
    page.evaluate("fetch('https://api.getsaral.com/dashboard/blacklist-influencers', {method: 'POST', body: '{}'}).catch(() => 0)")
    page.wait_for_timeout(200)
    check("NETWORK LOCK blocks Saral page-load extra without flagging it", lg.BLOCKED_REQUESTS and not lg.UNEXPECTED_REQUESTS)

    # ---- check() stops the run after any block
    reset(page)
    raw_click(page.locator("#delete"))
    try:
        lg.check(); ok = False
    except lg.Stop:
        ok = True
    check("check() STOPS the run after a blocked click", ok)
    b.close()

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
