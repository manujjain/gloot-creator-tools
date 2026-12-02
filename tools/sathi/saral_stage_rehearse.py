"""BLOCKED rehearsal of a Saral stage change (the user 18 Nov). Nothing can change in Saral:
- every request that is not a GET or a known page-load read is ABORTED (and its body recorded, tokens stripped),
  so when the option is picked, the stage-change request is captured and cancelled.
- only two clicks are made: the stage dropdown (.right-select-container) and then the option whose text is exactly
  "Active Affiliate". No typing. Before clicking, the dropdown must show exactly "POSTED".
Saves output/rehearse_<label>.json: dropdown options (text + tag/class), the captured (aborted) requests, and what the
dropdown shows after (should still be POSTED because the change was blocked).

  python tools/sathi/saral_stage_rehearse.py <label> <saral profile url>
"""
import json
import pathlib
import re
import sys
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SESSION = HERE.parent / "order_status" / "saral_session.json"
OUT = HERE / "output"
label, url = sys.argv[1], sys.argv[2]
assert url.startswith("https://app.getsaral.com/dashboard/profile/")
READS = ("/inbound/applications", "/blacklist-influencers", "/get-conversion-rates", "/connected-brands",
         "/get-intelligent-name", "/profile/threads", "/activation-campaigns/", "/list-campaigns", "/contracts/list",
         "/post-tracking/", "/logPost/refresh-log-posts")
TOKEN = re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(SESSION), viewport={"width": 1400, "height": 900})
    aborted, phase = [], {"now": "load"}

    def guard(route):
        rq = route.request
        if rq.method in ("GET", "OPTIONS", "HEAD") or ("getsaral" in rq.url and any(k in rq.url for k in READS)):
            return route.continue_()
        if "getsaral" in rq.url:
            aborted.append({"phase": phase["now"], "method": rq.method, "url": rq.url.split("?")[0],
                            "body": TOKEN.sub("<token>", rq.post_data or "")[:3000]})
        return route.abort()

    ctx.route("**/*", guard)
    ctx.on("websocket", lambda ws: aborted.append({"phase": phase["now"], "websocket": ws.url.split("?")[0]}))
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_timeout(8000)
    sel = page.locator(".iiv-header-right .right-select-container").first
    before = sel.inner_text().strip()
    res = {"url": url, "before": before}
    if before.upper() != "POSTED":
        res["stopped"] = f"dropdown shows {before!r}, not POSTED: no clicks made"
    else:
        phase["now"] = "open dropdown"
        sel.click()
        page.wait_for_timeout(1500)
        opts = page.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => {
              const t=(e.innerText||'').trim(); const r=e.getBoundingClientRect();
              return e.children.length===0 && t && t.length<30 && r.width>0 && r.y>90 && r.y<700 && r.x>900; })
            .map(e => ({text:(e.innerText||'').trim(), tag:e.tagName, cls:(e.className||'').toString().slice(0,80),
                        parent:(e.parentElement.className||'').toString().slice(0,80)}))""")
        res["options_seen"] = opts
        target = page.get_by_text(re.compile(r"^\s*Active Affiliate\s*$", re.I))
        n = target.count()
        res["active_affiliate_matches"] = n
        visible = [i for i in range(n) if target.nth(i).is_visible() and target.nth(i).bounding_box()["y"] > 110]
        if len(visible) != 1:
            res["stopped"] = f"expected exactly 1 visible 'Active Affiliate' option, found {len(visible)}: not clicked"
        else:
            phase["now"] = "pick Active Affiliate"
            target.nth(visible[0]).click()
            page.wait_for_timeout(4000)
            # a confirm dialog may appear: record its text and buttons, click NOTHING
            res["dialog_text"] = page.evaluate("""() => { const d=document.querySelector('[role=dialog], .MuiDialog-root, .modal');
                return d ? (d.innerText||'').slice(0,600) : null }""")
        res["after"] = sel.inner_text().strip() if sel.count() else None
    res["aborted_requests"] = aborted
    OUT.mkdir(exist_ok=True)
    (OUT / f"rehearse_{label}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "options_seen"}, indent=1, ensure_ascii=False)[:4000])
    print("options seen:", [o["text"] for o in res.get("options_seen", [])])
    browser.close()
