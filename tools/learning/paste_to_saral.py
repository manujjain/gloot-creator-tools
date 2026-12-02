"""Paste drafts into Saral reply boxes in a VISIBLE Chrome window, one tab per creator (the user, 30 Nov 2026).
It NEVER sends. Per thread it clicks ONLY that thread's newest "Reply" button, then fills the reply box.
The user reviews every tab and presses Send himself. The window stays open until he closes it.

Usage:
  python tools/learning/paste_to_saral.py drafts.json
drafts.json = [{"email": "...", "url": "https://app.getsaral.com/dashboard/inbox?threadId=...", "text": "..."}, ...]

Checks before filling: the thread page shows her email (else SKIP). After filling: reads the box back and needs the
draft's first line, every link and the sign-off (else FAILED: nothing else is tried in that tab).

Why the retries (30 Nov): 3 of 7 tabs failed with Quill "RangeError: Maximum call stack size exceeded" while the same
threads + same text filled fine minutes later. The box was the same empty <div><br></div> in failed and working
threads, so it is timing: Saral re-renders the reply box shortly after it opens and Quill is mid-update. Fix: bring the
tab to the front, wait for the box to stay unchanged, try Quill's API up to 3 times, then fall back to typing.
"""
import json, sys, html, re, time, pathlib
from playwright.sync_api import sync_playwright

SESSION = pathlib.Path(__file__).resolve().parent.parent / "order_status" / "saral_session.json"

FIND_REPLY = r"""() => {
  const lab = el => (el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().toLowerCase();
  const set = new Set();
  document.querySelectorAll('button,[role=button]').forEach(b => {
    if (b.offsetParent && (lab(b) === 'reply' || (b.innerText || '').trim().toLowerCase() === 'reply')) set.add(b); });
  const list = [...set];
  if (!list.length) return false;
  list.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
  document.querySelectorAll('[data-gloot-reply]').forEach(e => e.removeAttribute('data-gloot-reply'));
  list[list.length - 1].setAttribute('data-gloot-reply', '1');
  return true;
}"""

QUILL_FILL = r"""(h) => {
  const ed = [...document.querySelectorAll('.ql-editor[contenteditable=true]')].filter(e => e.offsetParent).pop();
  if (!ed) return 'no box';
  const q = ed.closest('.ql-container') && ed.closest('.ql-container').__quill;
  if (!q) return 'no quill';
  try { q.setText('', 'user'); q.clipboard.dangerouslyPasteHTML(0, h, 'user'); return 'ok'; }
  catch (e) { return 'error: ' + String(e).slice(0, 100); }
}"""

BOX = ".ql-editor[contenteditable=true]"


def to_html(text):
    out = []
    for line in text.split("\n"):
        if not line.strip():
            out.append("<p><br></p>")
            continue
        esc = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', html.escape(line))
        out.append(f"<p>{esc}</p>")
    return "".join(out)


def looks_right(got, text):
    """The WHOLE draft must be in the box, word for word (only spacing/line breaks ignored)."""
    norm = lambda s: re.sub(r"\s+", "", s.replace("​", "").replace("﻿", ""))
    return norm(got) == norm(text)


def wait_stable(page, ms=1500, tries=10):
    """Wait until the reply box HTML stops changing for `ms`."""
    last = None
    for _ in range(tries):
        cur = page.locator(BOX).last.inner_html()
        if cur == last:
            return
        last = cur
        page.wait_for_timeout(ms)


def fill(page, text):
    ed = page.locator(BOX).last
    for attempt in range(3):
        page.bring_to_front()
        wait_stable(page)
        r = page.evaluate(QUILL_FILL, to_html(text))
        page.wait_for_timeout(1200)
        if r == "ok" and looks_right(ed.inner_text(), text):
            return f"ok (quill, try {attempt + 1})"
        page.wait_for_timeout(1500)
    # fallback: type it (plain text; links stay visible and mail apps make them tappable)
    page.bring_to_front()
    ed.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    page.keyboard.insert_text(text)
    page.wait_for_timeout(1200)
    return "ok (typed)" if looks_right(ed.inner_text(), text) else "readback mismatch"


def main():
    drafts = json.load(open(sys.argv[1], encoding="utf-8"))
    with sync_playwright() as p:
        # 1 Dec (the window could not scroll): a fixed 1400x900 viewport is bigger than his screen, so the
        # bottom of the page (reply box, Send) was cut off and the window didn't scroll. no_viewport = page follows
        # the real window size; the window opens maximized.
        b = p.chromium.launch(channel="chrome", headless=False, args=["--start-maximized"])
        ctx = b.new_context(storage_state=str(SESSION), no_viewport=True)
        for d in drafts:
            page = ctx.new_page()
            try:
                page.goto(d["url"], wait_until="domcontentloaded")
                page.wait_for_timeout(6000)
                if d["email"].lower() not in page.inner_text("body").lower():
                    print("SKIP (her email not on the page):", d["email"], flush=True)
                    continue
                if not page.evaluate(FIND_REPLY):
                    print("SKIP (no Reply button):", d["email"], flush=True)
                    continue
                page.click("[data-gloot-reply='1']")          # the thread's newest Reply: the only click
                page.wait_for_selector(BOX, timeout=15000)
                r = fill(page, d["text"])
                print(("FILLED " if r.startswith("ok") else "FAILED ") + d["email"] + " " + r, flush=True)
            except Exception as e:
                print("ERROR", d["email"], str(e)[:200], flush=True)
        print("ALL DONE - window stays open; the user reviews and sends.", flush=True)
        while b.is_connected() and ctx.pages:
            time.sleep(3)


if __name__ == "__main__":
    main()
