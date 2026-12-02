"""READ-ONLY look at how a Saral profile page shows the creator's stage (the user 18 Nov idea: find the exact element).
Headless. NO clicks, NO typing, NO hovering. Every non-GET request that is not a known page-load read is aborted.
Also records WebSocket connections (address only) to see whether stage changes go over a live connection.
Saves: output/stage_inspect_<label>.json (elements whose text is a stage name, with tag/class/role/aria and the
outer HTML of the nearest small container) + a screenshot. Writes nothing else.

  python tools/sathi/saral_stage_inspect.py <label> <saral profile url>
"""
import json
import pathlib
import sys
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SESSION = HERE.parent / "order_status" / "saral_session.json"
OUT = HERE / "output"
label, url = sys.argv[1], sys.argv[2]
assert url.startswith("https://app.getsaral.com/dashboard/profile/")
STAGES = ["Reached Out", "In Conversation", "Onboarded", "Posted", "Active Affiliate", "Rejected", "Not Interested"]

JS = """(stages) => {
  const low = stages.map(s => s.toLowerCase());
  const out = [];
  for (const el of document.querySelectorAll('body *')) {
    if (el.children.length > 2) continue;
    const t = (el.innerText || '').trim();
    if (!t || t.length > 40 || !low.includes(t.toLowerCase())) continue;
    const r = el.getBoundingClientRect();
    let box = el; for (let i = 0; i < 4 && box.parentElement; i++) { box = box.parentElement; if ((box.outerHTML||'').length > 1500) break; }
    out.push({text: t, tag: el.tagName, cls: el.className && el.className.toString(), role: el.getAttribute('role'),
              aria: el.getAttribute('aria-label'), visible: r.width > 0 && r.height > 0,
              x: Math.round(r.x), y: Math.round(r.y), container: (box.outerHTML || '').slice(0, 1500)});
  }
  return out;
}"""

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(SESSION), viewport={"width": 1400, "height": 900})
    sockets, blocked = [], []
    ctx.on("websocket", lambda ws: sockets.append(ws.url.split("?")[0]))

    def guard(route):
        rq = route.request
        if rq.method in ("GET", "OPTIONS", "HEAD"):
            return route.continue_()
        # page-load reads only (seen when the user opened a profile); anything else is aborted
        ok = any(k in rq.url for k in ("/inbound/applications", "/blacklist-influencers", "/get-conversion-rates",
                                       "/connected-brands", "/get-intelligent-name", "/profile/threads",
                                       "/activation-campaigns/", "/list-campaigns", "/contracts/list", "/post-tracking/",
                                       "/logPost/refresh-log-posts", "google", "doubleclick", "hubspot", "sentry"))
        if ok:
            return route.continue_()
        blocked.append(rq.method + " " + rq.url.split("?")[0])
        return route.abort()

    ctx.route("**/*", guard)
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_timeout(8000)
    found = page.evaluate(JS, STAGES)
    OUT.mkdir(exist_ok=True)
    try:
        page.screenshot(path=str(OUT / f"stage_inspect_{label}.png"), full_page=False, timeout=8000, animations="disabled")
    except Exception:
        pass
    (OUT / f"stage_inspect_{label}.json").write_text(json.dumps({"url": url, "found": found, "websockets": sockets,
                                                                 "blocked": blocked}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{label}: {len(found)} stage-text elements | websockets {sockets} | blocked {blocked}")
    for f in found:
        print(f"  {f['text']!r} <{f['tag']} class='{(f['cls'] or '')[:80]}' role={f['role']}> visible={f['visible']} at {f['x']},{f['y']}")
    browser.close()
