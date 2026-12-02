"""The user 30 Nov: RECORD how the user adds a phone number to a creator's Saral address (one time).
Opens ONE Saral profile in a VISIBLE window. This script clicks NOTHING and types NOTHING; the user does every click.
It records:
  - every click the user makes: tag, text, aria-label, role, placeholder, name, id, classes, data-testid, and the same for
    up to 4 parent elements (to build exact selectors later);
  - every input/change: which field + its value (the phone number typed; kept in this local file only);
  - Saral API requests (method + address, no query string); for non-GET requests the request body (tokens removed),
    and the response status. No headers, no cookies.
Output: tools/order_status/output/phone_record.jsonl (appended). Saral login reused from saral_session.json, not re-saved.

  python tools/order_status/phone_record.py <saral profile url>
"""
import json, re, sys, time, pathlib
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SESSION = HERE / "saral_session.json"
OUT = HERE / "output"; OUT.mkdir(exist_ok=True)
SELFTEST = sys.argv[1] == "--selftest"   # fake page served locally; NOTHING reaches Saral (all other requests aborted)
LOG = OUT / ("phone_record_selftest.jsonl" if SELFTEST else "phone_record.jsonl")
url = "https://app.getsaral.com/dashboard/profile/selftest/" if SELFTEST else sys.argv[1]
assert url.startswith("https://app.getsaral.com/dashboard/profile/"), "only a Saral profile address"
FAKE = """<html><body><h3>Address</h3><button aria-label='edit address' id='ed'>&#9998;</button>
<div id='f' style='display:none'><select name='country'><option>India +91</option><option>South Africa +27</option></select>
<input name='phone' placeholder='Phone'><button id='sv'>Save</button></div>
<script>ed.onclick=()=>f.style.display='block';
sv.onclick=()=>fetch('https://api.getsaral.com/selftest/save',{method:'POST',body:JSON.stringify({phone:document.querySelector('[name=phone]').value})});</script>
</body></html>"""

DOM_HOOK = r"""
(() => {
  if (window.__phRec) return; window.__phRec = 1;
  const d = el => !el || !el.tagName ? null : ({
    tag: el.tagName.toLowerCase(), id: el.id || '', name: el.getAttribute('name') || '',
    cls: (typeof el.className === 'string' ? el.className : '').slice(0, 200),
    role: el.getAttribute('role') || '', aria: el.getAttribute('aria-label') || '', title: el.getAttribute('title') || '',
    ph: el.getAttribute('placeholder') || '', testid: el.getAttribute('data-testid') || '', type: el.getAttribute('type') || '',
    text: (el.innerText || el.value || '').trim().slice(0, 80)
  });
  const chain = el => { const a = []; let e = el; for (let i = 0; i < 5 && e; i++, e = e.parentElement) a.push(d(e)); return a; };
  document.addEventListener('click', ev => window.__phLog({kind: 'click', x: ev.clientX, y: ev.clientY, chain: chain(ev.target)}), true);
  document.addEventListener('change', ev => window.__phLog({kind: 'change', value: (ev.target.value || '').slice(0, 80), chain: chain(ev.target)}), true);
  document.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === 'Tab') window.__phLog({kind: 'key', key: ev.key, chain: chain(ev.target)}); }, true);
  let t = 0; document.addEventListener('input', ev => { clearTimeout(t); const tg = ev.target;
    t = setTimeout(() => window.__phLog({kind: 'input', value: (tg.value || tg.innerText || '').slice(0, 80), chain: chain(tg)}), 600); }, true);
})();
"""

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=False)
    ctx = browser.new_context(storage_state=str(SESSION), viewport={"width": 1400, "height": 900})
    log = LOG.open("a", encoding="utf-8")
    w = lambda rec: (log.write(json.dumps({"t": time.strftime("%H:%M:%S"), **rec}, ensure_ascii=False) + "\n"), log.flush())
    w({"kind": "start", "url": url})
    ctx.expose_binding("__phLog", lambda src, rec: w({**rec, "page": src["page"].url.split("?")[0]}))
    ctx.add_init_script(DOM_HOOK)

    def on_req(r):
        if "getsaral" in r.url and r.resource_type in ("xhr", "fetch"):
            rec = {"kind": "req", "method": r.method, "url": r.url.split("?")[0]}
            if r.method != "GET":
                rec["body"] = re.sub(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", "<token removed>", r.post_data or "")[:3000]
            w(rec)

    def on_resp(r):
        if "getsaral" in r.url and r.request.method != "GET" and r.request.resource_type in ("xhr", "fetch"):
            try: body = r.text()[:1500]
            except Exception: body = ""
            w({"kind": "resp", "to": r.request.method + " " + r.url.split("?")[0], "status": r.status, "body": body})

    ctx.on("request", on_req); ctx.on("response", on_resp)
    if SELFTEST:
        def fake(route):
            u = route.request.url
            if u == url: return route.fulfill(status=200, content_type="text/html", body=FAKE)
            if u.startswith("https://api.getsaral.com/selftest/"): return route.fulfill(status=200, content_type="application/json", body='{"status":true}')
            return route.abort()
        ctx.route("**/*", fake)
    page = ctx.new_page(); page.goto(url)
    if SELFTEST:   # the test plays the user: click edit, pick country, type, save, then close the window
        page.wait_for_timeout(800)
        page.click("#ed"); page.select_option("select", label="South Africa +27")
        page.click("[name=phone]"); page.keyboard.type("821234567"); page.click("#sv")
        page.wait_for_timeout(1500); page.close()
    print("Profile open. Add the phone yourself (edit address -> South Africa +27 -> number -> Save), then close the window.", flush=True)
    # NOTE (30 Nov): time.sleep() blocks Playwright's sync event loop, so clicks/requests were never logged.
    # wait_for_timeout keeps processing events while we wait.
    try:
        while not page.is_closed():
            page.wait_for_timeout(500)
    except Exception:
        pass
    w({"kind": "end"})
    print("closed", flush=True)
