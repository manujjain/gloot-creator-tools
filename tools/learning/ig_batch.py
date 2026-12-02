"""Read-only: for each thread in output/stage_batch.json, save the creator's latest posts (date, link, caption)
to output/ig/<position>.json. Navigation by URL only - no clicks, likes, follows or comments.
Uses the saved Instagram session (tools/order_status/ig_session.json)."""
import html, json, pathlib, re, sys
HERE = pathlib.Path(__file__).parent
OUT = HERE / "output"; IG = OUT / "ig"; IG.mkdir(exist_ok=True)
SESSION = HERE.parent / "order_status" / "ig_session.json"
from playwright.sync_api import sync_playwright

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
batch = json.loads((OUT / (sys.argv[2] if len(sys.argv) > 2 else "stage_batch.json")).read_text(encoding="utf-8"))
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(storage_state=str(SESSION), viewport={"width": 1300, "height": 900})
    pg = ctx.new_page()
    for t in batch["threads"]:
        f = IG / f"{t['position']:03d}.json"
        h = t.get("instagram")
        if f.exists() or not h:
            continue
        rec = {"handle": h, "bio": "", "posts": [], "error": None}
        try:
            pg.goto(f"https://www.instagram.com/{h}/", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(4000)
            if "accounts/login" in pg.url:
                raise RuntimeError("Instagram session expired")
            rec["bio"] = html.unescape(pg.locator('meta[name="description"]').get_attribute("content") or "")[:400]
            links = []
            for a in pg.locator('a[href*="/p/"], a[href*="/reel/"]').all():
                u = re.sub(r"^/[^/]+/(?=(p|reel)/)", "/", a.get_attribute("href") or "")
                if u and u not in links:
                    links.append(u)
            for u in links[:N]:
                pg.goto("https://www.instagram.com" + u, wait_until="domcontentloaded", timeout=60000)
                pg.wait_for_timeout(2500)
                cap = pg.locator('meta[property="og:title"]').get_attribute("content") or pg.locator('meta[property="og:description"]').get_attribute("content") or ""
                tm = pg.locator("time").first
                rec["posts"].append({"link": "https://www.instagram.com" + u, "date": (tm.get_attribute("datetime") or "")[:10] if tm.count() else "",
                                     "caption": html.unescape(cap)[:700]})
        except Exception as e:
            rec["error"] = str(e).splitlines()[0][:150]
            if "expired" in rec["error"]:
                f.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8"); print("STOP:", rec["error"]); break
        f.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"#{t['position']} @{h}: {len(rec['posts'])} posts" + (f" ERROR {rec['error']}" if rec["error"] else ""), flush=True)
    b.close()
