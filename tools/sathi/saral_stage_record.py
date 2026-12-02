"""The user 18 Nov: open ONE active ambassador's Saral profile in a VISIBLE window so THE USER shows how he changes the
stage (Posted -> Active affiliate). This script clicks NOTHING and types NOTHING; the user does any click himself.
It records, for Saral API requests only: method + address (no query string) + type, and for non-GET requests the
request body (to learn exactly which single request changes the stage). No headers, no cookies, no tokens.
Output: tools/sathi/output/saral_stage_network.jsonl. Saral login is reused read from tools/order_status/saral_session.json
and is NOT re-saved.

  python tools/sathi/saral_stage_record.py <saral profile url>
"""
import json
import re
import pathlib
import sys
import time
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SESSION = HERE.parent / "order_status" / "saral_session.json"
OUT = HERE / "output"
OUT.mkdir(exist_ok=True)
NET = OUT / "saral_stage_network.jsonl"
url = sys.argv[1]
assert url.startswith("https://app.getsaral.com/dashboard/profile/"), "only a Saral profile address"

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=False)
    ctx = browser.new_context(storage_state=str(SESSION), viewport={"width": 1400, "height": 900})
    log = NET.open("a", encoding="utf-8")

    def on_req(r):
        if "getsaral" in r.url and r.resource_type in ("xhr", "fetch", "document"):
            rec = {"t": time.strftime("%H:%M:%S"), "method": r.method, "url": r.url.split("?")[0], "type": r.resource_type}
            if r.method != "GET":
                rec["body"] = re.sub(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", "<token removed>", (r.post_data or ""))[:2000]
            log.write(json.dumps(rec, ensure_ascii=False) + "\n"); log.flush()

    def on_resp(r):
        if "getsaral" in r.url and r.request.method != "GET" and r.request.resource_type in ("xhr", "fetch"):
            log.write(json.dumps({"t": time.strftime("%H:%M:%S"), "response_to": r.request.method + " " + r.url.split("?")[0],
                                  "status": r.status}) + "\n"); log.flush()

    ctx.on("request", on_req)
    ctx.on("response", on_resp)
    page = ctx.new_page()
    page.goto(url)
    print("Saral profile open. Show the stage change yourself; close the window when done.")
    try:
        while browser.is_connected() and ctx.pages:
            time.sleep(2)
    except Exception:
        pass
    print("closed")
