"""The user 21 Nov: open the Saral email campaign page (Creators tab) in a VISIBLE window so THE USER shows how he adds a
creator (Add creators -> Add creator -> search username -> select -> Add). This script clicks NOTHING and types NOTHING;
The user does every click himself. It records, for Saral API requests only: method + address (no query string) + type,
and for non-GET requests the request body (to learn exactly which request adds a creator, and whether anything is SENT).
No headers, no cookies, no tokens. Output: tools/sathi/output/saral_campaign_network.jsonl.
The Saral login is read from tools/order_status/saral_session.json and is NOT re-saved.

  python tools/sathi/saral_campaign_record.py <saral email-templates url>
"""
import json
import pathlib
import re
import sys
import time
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SESSION = HERE.parent / "order_status" / "saral_session.json"
OUT = HERE / "output"
OUT.mkdir(exist_ok=True)
NET = OUT / "saral_campaign_network.jsonl"
url = sys.argv[1]
assert url.startswith("https://app.getsaral.com/dashboard/email-templates/"), "only a Saral email-templates address"

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=False, args=["--start-maximized", "--window-position=0,0"])
    ctx = browser.new_context(storage_state=str(SESSION), no_viewport=True)
    log = NET.open("a", encoding="utf-8")

    def on_req(r):
        if "getsaral" in r.url and r.resource_type in ("xhr", "fetch", "document"):
            rec = {"t": time.strftime("%H:%M:%S"), "method": r.method, "url": r.url.split("?")[0], "type": r.resource_type}
            if r.method != "GET":
                rec["body"] = re.sub(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", "<token removed>",
                                     (r.post_data or ""))[:3000]
            else:
                q = r.url.split("?", 1)[1] if "?" in r.url else ""
                rec["query_keys"] = sorted({kv.split("=")[0] for kv in q.split("&") if kv})
            log.write(json.dumps(rec, ensure_ascii=False) + "\n"); log.flush()

    def on_resp(r):
        if "getsaral" in r.url and r.request.method != "GET" and r.request.resource_type in ("xhr", "fetch"):
            log.write(json.dumps({"t": time.strftime("%H:%M:%S"), "response_to": r.request.method + " " + r.url.split("?")[0],
                                  "status": r.status}) + "\n"); log.flush()

    # exact clicks / typing the user does: element tag, text, role, aria, classes, test ids, and its parent chain
    def on_ui(source, ev):
        log.write(json.dumps({"t": time.strftime("%H:%M:%S"), "ui": ev}, ensure_ascii=False) + "\n"); log.flush()
    ctx.expose_binding("__recUI", on_ui)
    ctx.add_init_script("""
    (() => {
      const desc = el => { if (!el || !el.tagName) return null;
        return {tag: el.tagName.toLowerCase(), text: (el.innerText||el.value||'').trim().slice(0,80),
                role: el.getAttribute('role'), aria: el.getAttribute('aria-label'), type: el.getAttribute('type'),
                placeholder: el.getAttribute('placeholder'), testid: el.getAttribute('data-testid'), id: el.id||null,
                cls: (typeof el.className==='string'? el.className : '').slice(0,160)}; };
      const chain = el => { const out=[]; let e=el; for (let i=0;i<5&&e;i++){ out.push(desc(e)); e=e.parentElement;} return out; };
      document.addEventListener('click', e => { try { window.__recUI({kind:'click', x:e.clientX, y:e.clientY, el: chain(e.target)}); } catch(_){} }, true);
      document.addEventListener('change', e => { try { window.__recUI({kind:'change', el: chain(e.target), value: (e.target.value||'').slice(0,60)}); } catch(_){} }, true);
      document.addEventListener('keydown', e => { if (e.key==='Enter') { try { window.__recUI({kind:'enter', el: chain(e.target), value:(e.target.value||'').slice(0,60)}); } catch(_){} } }, true);
    })();
    """)
    ctx.on("request", on_req)
    ctx.on("response", on_resp)
    page = ctx.new_page()
    log.write(json.dumps({"t": time.strftime("%H:%M:%S"), "marker": "recording started", "page": url.split("?")[0]}) + "\n"); log.flush()
    page.goto(url)
    page.bring_to_front()
    print("Saral campaign page open. Add ONE creator yourself; close the window when done.")
    try:
        # NOT time.sleep: the sync Playwright API only delivers events (requests, clicks) while it is called,
        # so a plain sleep silently records nothing after page load (bug found 21 Nov).
        while browser.is_connected() and ctx.pages:
            ctx.pages[0].wait_for_timeout(500)
    except Exception:
        pass
    print("closed")
