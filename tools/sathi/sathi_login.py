"""Sathi login (the user 18 Nov). Opens a VISIBLE browser at Sathi; THE USER logs in himself (Claude never types passwords).
When the campaign page has loaded, the login (cookies) is saved to tools/sathi/sathi_session.json (gitignored, never
uploaded, never printed). While the window is open it records ONLY method + address + type of each Sathi network request
(no bodies, no headers, no cookies) to tools/sathi/output/login_network.jsonl, so we can see which requests are reads
and build the read-only lock. Close the window when done.

  python tools/sathi/sathi_login.py
"""
import json
import pathlib
import re
import time
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SESSION = HERE / "sathi_session.json"
OUT = HERE / "output"
OUT.mkdir(exist_ok=True)
NET = OUT / "login_network.jsonl"
CAMPAIGN = "https://app.mysathi.io/campaigns/24058030-a3e6-4340-bf01-034d04928372"


def clean(url):
    # drop query strings (they can carry tokens)
    return url.split("?")[0]


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=False)
    ctx = browser.new_context(storage_state=str(SESSION) if SESSION.exists() else None, viewport={"width": 1400, "height": 900})
    log = NET.open("a", encoding="utf-8")

    def on_req(r):
        if r.resource_type not in ("image", "font", "stylesheet", "media") and not r.url.startswith(("data:", "blob:")):
            log.write(json.dumps({"t": time.strftime("%H:%M:%S"), "method": r.method, "url": clean(r.url),
                                  "type": r.resource_type}) + "\n")
            log.flush()

    ctx.on("request", on_req)
    page = ctx.new_page()
    page.goto(CAMPAIGN)
    print("Log in to Sathi in the window. Then open the SARAL affiliates campaign and one Active ambassador's profile.")
    print("Close the window when done; the login is saved automatically.")
    saved = False
    try:
        while browser.is_connected() and ctx.pages:
            logged_in = page.locator('input[type="password"]').count() == 0 and page.get_by_text("Ambassador Name").count() > 0
            if re.search(r"app\.mysathi\.io/campaigns/", page.url or "") and logged_in:
                ctx.storage_state(path=str(SESSION))
                saved = True
            time.sleep(3)
    except Exception:
        pass
    print("SATHI LOGIN SAVED" if saved else "SATHI LOGIN NOT SAVED (campaign page never loaded)")
