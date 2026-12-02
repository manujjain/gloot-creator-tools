"""TEST (the user 1 Dec 2026): does opening a Saral thread by its DIRECT LINK mark it read, vs clicking it in the inbox list?
Engineer's claim: the direct link bypasses the API call that marks read.

Step A: read her threads' unread flags (inbox list API, read-only) -> open her unread thread by direct link, wait 15 s,
        click NOTHING -> flags again. Every request the page sends to Saral is logged.
Step B: on the inbox page, click her conversation in the list (the normal way) -> wait -> flags again, requests logged.
Step B marks the thread read: The user clicks "mark unread" afterwards. Nothing else is clicked or typed.
Log: tools/learning/output/read_marking_test.jsonl  (method, address, body; no headers/cookies/tokens)

  python tools/learning/test_read_marking.py <email>
"""
import json, re, sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from read_fast import Api, email_of, flags, INBOX          # read-only list helpers
import check_orders as co
from playwright.sync_api import sync_playwright

EMAIL = sys.argv[1].lower()
LOG = pathlib.Path(__file__).resolve().parent / "output" / "read_marking_test.jsonl"
log = LOG.open("a", encoding="utf-8")
def w(rec):
    rec = {"t": time.strftime("%H:%M:%S"), **rec}
    log.write(json.dumps(rec, ensure_ascii=False) + "\n"); log.flush()
    if rec.get("kind") != "req": print(json.dumps(rec, ensure_ascii=False)[:300], flush=True)

def mine(ctx_page, phase):
    def on_req(r):
        if "api.getsaral.com" in r.url and r.resource_type in ("xhr", "fetch"):
            body = re.sub(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", "<token>", r.post_data or "")[:600]
            w({"kind": "req", "phase": phase, "method": r.method, "url": r.url.split("?")[0], "body": body})
    ctx_page.on("request", on_req)
    return on_req

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=False)
    ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1500, "height": 950})
    inbox = ctx.new_page(); api = Api(inbox)
    inbox.goto(INBOX, wait_until="domcontentloaded")
    for _ in range(30):
        if api.hdr: break
        inbox.wait_for_timeout(1000)

    def state(label):
        got, _ = api.listing(search=EMAIL)
        got = {t: n for t, n in got.items() if email_of(n.get("display_name")) == EMAIL}
        s = {t: flags(n)["unread"] for t, n in got.items()}
        w({"kind": "flags", "when": label, "unread_by_thread": s, "subjects": {t: n.get("subject") for t, n in got.items()}})
        return got, s

    got, s0 = state("before")
    unread = [t for t, u in s0.items() if u]
    if not unread:
        w({"kind": "stop", "why": "no unread thread for this email - nothing to test"}); b.close(); sys.exit()
    tid = unread[0]; subject = got[tid].get("subject") or ""
    w({"kind": "test_thread", "thread": tid, "subject": subject})

    # ---- Step A: direct link, click nothing
    pa = ctx.new_page(); mine(pa, "A_direct_link")
    pa.goto(f"https://app.getsaral.com/dashboard/inbox?threadId={tid}", wait_until="domcontentloaded")
    pa.wait_for_timeout(15000)
    pa.close()
    inbox.wait_for_timeout(3000)
    _, sA = state("after A (direct link)")

    # ---- Step B: click her conversation in the inbox list
    mine(inbox, "B_inbox_click")
    inbox.reload(wait_until="domcontentloaded"); inbox.wait_for_timeout(6000)
    name = (got[tid].get("display_name") or "").split("<")[0].strip().strip('"')
    cand = inbox.get_by_text(subject[:40], exact=False) if subject else inbox.get_by_text(name)
    w({"kind": "list_match", "subject": subject[:40], "matches": cand.count()})
    if cand.count() == 0:
        w({"kind": "stop", "why": "her conversation not visible in the first inbox page - step B not done"})
    else:
        cand.first.click()                         # the one click of step B: her conversation in the list
        inbox.wait_for_timeout(8000)
        _, sB = state("after B (inbox click)")
    w({"kind": "done"})
    print("Done. Close the window when you've looked.", flush=True)
    try:
        while not inbox.is_closed():
            inbox.wait_for_timeout(500)
    except Exception:
        pass
