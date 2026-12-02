"""
Safety audit: runs the real check_orders.py with a recorder attached that logs
EVERY browser event and request, then asserts:
  1. every click hit one of the 3 allowed targets
  2. zero drags (pointer moves with a button held), keypresses, inputs, form submits
  3. zero data-changing requests (POST/PUT/PATCH/DELETE) to Saral
  4. every board column has the same creators before and after (nothing moved)
Writes to a throwaway CSV, never the real sheet.
"""
import sys, json, csv, re, pathlib, collections
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_orders as co
from playwright.sync_api import sync_playwright, Locator

HERE = pathlib.Path(__file__).parent
AUDIT_SHEET = HERE / "audit_sheet.csv"
SEED_IN_TRANSIT = [  # known In Transit creators, so the Track Order path is exercised
    ("https://www.instagram.com/tinqaboo_official/", "https://app.getsaral.com/dashboard/profile/6ae1d8ba6afb6822005615d6/6ae20cf06afb68220061b0dc/"),
    ("https://www.instagram.com/dareallymelissa/", "https://app.getsaral.com/dashboard/profile/6ae1d8ba6afb6822005615d6/6ae1df1e6afb68220057089c/"),
    ("https://www.instagram.com/ugc_with_kauthar_/", "https://app.getsaral.com/dashboard/profile/6ae1d8ba6afb6822005615d6/6ae20b526afb682200612368/"),
]

RECORDER_JS = r"""
(() => {
  const d = (t) => {
    if (!t || !t.closest) return String(t);
    const icon = t.closest('.rv-card-user-profile-icon');
    const card = t.closest('.custom-card');
    const h = card ? (card.querySelector('.user-username')||{}).innerText : '';
    const el = icon || t;
    const emails = t.closest('.bio-div');
    const inEmails = !!(emails && emails.querySelector('.emails-header'));
    const editBtn = !!t.closest('.email-edit-button, .add-to-campaign-btn');
    return JSON.stringify({inEmails, editBtn, tag: el.tagName, cls: (el.className||'').toString().slice(0,60),
      aria: el.getAttribute && el.getAttribute('aria-label'),
      text: (el.innerText||'').trim().slice(0,40), card: h || null,
      isIcon: !!icon, href: location.href});
  };
  const log = (type, e) => console.log('[AUDIT] ' + type + ' ' + d(e.target));
  for (const ev of ['click','dblclick','auxclick','contextmenu','dragstart','drop','keydown','input','change','submit'])
    window.addEventListener(ev, e => log(ev, e), true);
  window.addEventListener('pointermove', e => { if (e.buttons) log('DRAGMOVE', e); }, true);
  window.addEventListener('pointerdown', e => log('pointerdown', e), true);
})();
"""

events, requests, py_actions = [], [], []


def instrument(ctx):
    ctx.add_init_script(RECORDER_JS)
    def on_page(pg):
        pg.on("console", lambda m: events.append(m.text) if m.text.startswith("[AUDIT]") else None)
    for pg in ctx.pages:
        on_page(pg)
    ctx.on("page", on_page)
    ctx.on("request", lambda r: requests.append((r.method, r.url)))


# log every Playwright action the script performs
for name in ("click", "dblclick", "hover", "fill", "type", "press", "check", "uncheck",
             "select_option", "dispatch_event", "drag_to", "tap", "set_input_files"):
    orig = getattr(Locator, name)
    def wrap(self, *a, _orig=orig, _name=name, **k):
        py_actions.append((_name, str(self)[:160]))
        return _orig(self, *a, **k)
    setattr(Locator, name, wrap)

orig_guard = co.guard_requests
co.guard_requests = lambda ctx: (instrument(ctx), orig_guard(ctx))


def board_snapshot():
    """Handles in every column (ONBOARDED fully; others first-loaded cards + count)."""
    snap = {}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
        pg = ctx.new_page()
        pg.goto(co.BOARD_URL)
        pg.locator(".relationship-board-column").first.wait_for(timeout=30000)
        pg.wait_for_timeout(3000)
        cols = pg.locator(".relationship-board-column")
        for i in range(cols.count()):
            c = cols.nth(i)
            name = c.locator(".lane-heading-title").inner_text().strip().upper()
            count = c.locator(".lane-heading-count").inner_text().strip()
            if name == "ONBOARDED":
                handles = [x["handle"] for x in co.load_all_cards(pg, c)]
            else:
                handles = c.locator(".user-username").all_inner_texts()
            snap[name] = {"count": count, "handles": sorted(handles)}
        b.close()
    return snap


def main():
    print("== snapshot board BEFORE")
    before = board_snapshot()
    print({k: v["count"] for k, v in before.items()})

    with AUDIT_SHEET.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(co.HEADERS)
        for ig, prof in SEED_IN_TRANSIT:
            row = {"Profile link": prof, "IG link": ig}
            w.writerow([row.get(h, "") for h in co.HEADERS])
    co.DRY_SHEET = AUDIT_SHEET
    sys.argv = ["check_orders.py", "--limit", "6"]
    print("== running check_orders.py (dry run, limit 6) with recorder attached")
    co.main()

    print("\n== snapshot board AFTER")
    after = board_snapshot()

    # ---------------- assertions
    results = []
    def verdict(name, ok, detail=""):
        results.append(ok)
        print(("PASS " if ok else "FAIL ") + name + (f"\n       {detail}" if detail else ""))

    print("\n================ AUDIT RESULTS ================")
    # 1. clicks
    clicks = [json.loads(e.split(" ", 2)[2]) for e in events if e.startswith("[AUDIT] click ")]
    def allowed(c):
        return (c["isIcon"] and c["aria"] == "View Full Profile" and "/relationship" in c["href"]) \
            or ("Previously Shipped Products" in c["text"] and "/dashboard/profile/" in c["href"]) \
            or (c["text"] == "Track Order" and "/dashboard/profile/" in c["href"])
    bad = [c for c in clicks if not allowed(c)]
    kinds = collections.Counter("profile icon" if c["isIcon"] else c["text"] for c in clicks)
    verdict(f"all {len(clicks)} browser clicks hit an allowed target {dict(kinds)}", not bad,
            "; ".join(json.dumps(b) for b in bad))
    all_ptr = [json.loads(e.split(" ", 2)[2]) for e in events
               if e.startswith("[AUDIT] click ") or e.startswith("[AUDIT] pointerdown ")]
    verdict("zero clicks/presses inside the Emails section (incl. edit / add buttons)",
            not any(c["inEmails"] or c["editBtn"] for c in all_ptr))
    pdowns = sum(e.startswith("[AUDIT] pointerdown ") for e in events)
    verdict(f"mouse presses ({pdowns}) == clicks ({len(clicks)}) - no stray presses", pdowns == len(clicks))
    import click_guard
    verdict("click guard is active and never had to block anything (script only did allowed actions)",
            click_guard._locked and not click_guard.BLOCKED_EVENTS, "; ".join(click_guard.BLOCKED_EVENTS[:5]))
    # 2. no drags / keys / typing / forms
    for t in ["DRAGMOVE", "dragstart", "drop", "keydown", "input", "change", "submit", "dblclick", "contextmenu", "auxclick"]:
        n = sum(e.startswith(f"[AUDIT] {t} ") for e in events)
        verdict(f"zero '{t}' events", n == 0, f"{n} seen" if n else "")
    # 3. python-side actions
    kinds_py = collections.Counter(a for a, _ in py_actions)
    verdict(f"script only used click/hover {dict(kinds_py)}", set(kinds_py) <= {"click", "hover"})
    # 4. requests
    path = lambda u: re.sub(r"^https?://[^/]+", "", u).split("?")[0].rstrip("/")
    writes = [(m, u) for m, u in requests if m not in ("GET", "HEAD", "OPTIONS")]
    saral_writes = [(m, u) for m, u in writes if co.is_saral(u)]
    unlisted = sorted({f"{m} {path(u)}" for m, u in saral_writes if path(u) not in co.ALLOWED_SARAL_NON_GET})
    listed = collections.Counter(path(u) for m, u in saral_writes if path(u) in co.ALLOWED_SARAL_NON_GET)
    verdict("no Saral non-GET request outside the read-only allowlist got through", not unlisted or
            all(x in co.BLOCKED for x in unlisted), "\n       ".join(unlisted))
    print(f"       allowed read-POSTs seen: {dict(listed)}")
    print(f"       blocked by guard: {sorted(set(co.BLOCKED)) or 'none'}")
    other_hosts = collections.Counter(re.sub(r"^https?://([^/]+).*", r"\1", u) for _, u in writes if not co.is_saral(u))
    print(f"       (non-Saral pings, analytics etc.: {dict(other_hosts)})")
    # 5. board unchanged
    for col in sorted(set(before) | set(after)):
        b, a = before.get(col, {}), after.get(col, {})
        same = b.get("count") == a.get("count") and b.get("handles") == a.get("handles")
        diff = ""
        if not same:
            diff = f"count {b.get('count')} -> {a.get('count')}; left: {sorted(set(b.get('handles',[]))-set(a.get('handles',[])))}; new: {sorted(set(a.get('handles',[]))-set(b.get('handles',[])))}"
        verdict(f"board column {col}: same creators before/after", same, diff)

    # 6. output sanity: emails + delivery dates came out in the right shape
    out = co.CsvSheet(AUDIT_SHEET).rows
    emails = [r["email"] for r in out if r["email"]]
    verdict(f"{len(emails)} emails written, all valid addresses", emails and all(co.EMAIL_RE.match(e) for e in emails),
            ", ".join(e for e in emails if not co.EMAIL_RE.match(e)))
    dates = [r["delivered_at"] for r in out if r["delivered_at"]]
    verdict(f"{len(dates)} delivery dates written, all in '5 Nov, 10:48AM' format",
            all(re.match(r"^\d{1,2} [A-Z][a-z]{2}, \d{1,2}:\d{2}(AM|PM)$", d) for d in dates))
    verdict("every delivery date links to a glootnu tracking page",
            all(r["track_url"].startswith("https://glootnu.com/a/track/") for r in out if r["delivered_at"]))

    print(f"\n{sum(results)}/{len(results)} checks passed")
    (HERE / "audit_log.json").write_text(json.dumps({"events": events, "requests": requests,
        "py_actions": py_actions, "before": before, "after": after}, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
