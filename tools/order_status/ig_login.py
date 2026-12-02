"""Log in to Instagram once in the Playwright browser and save the session.
Your password is typed by you in the window; nothing is recorded.
Run: python tools/order_status/ig_login.py  -> log in -> close the window."""
import pathlib
from playwright.sync_api import sync_playwright

SESSION = pathlib.Path(__file__).parent / "ig_session.json"

with sync_playwright() as p:
    b = p.chromium.launch(headless=False)
    ctx = b.new_context(viewport={"width": 1400, "height": 900})
    page = ctx.new_page()
    page.goto("https://www.instagram.com/")
    saved = False
    while not page.is_closed():
        try:
            if any(c["name"] == "sessionid" for c in ctx.cookies("https://www.instagram.com")):
                ctx.storage_state(path=str(SESSION))
                if not saved:
                    print("Logged in - session saved. You can close the window.")
                    saved = True
            page.wait_for_timeout(2000)
        except Exception:
            break
    b.close()
print("Saved." if saved else "Not logged in - nothing saved.")
