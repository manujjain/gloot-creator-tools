"""Read-only, human-paced Instagram reader: one profile at a time, scrolls the grid like a person,
reads up to N posts from the GRID ONLY (img alt = caption, no post pages opened), 40-90s between profiles, stops at the first block.
Usage: python ig_slow.py N pos1 pos2 ...   (thread data from output/stage_batch*.json)"""
import html, json, pathlib, random, re, sys, time, glob
HERE = pathlib.Path(__file__).parent
OUT = HERE / "output"; IG = OUT / "ig"; IG.mkdir(exist_ok=True)
SESSION = HERE.parent / "order_status" / "ig_session.json"
from playwright.sync_api import sync_playwright
N = int(sys.argv[1]); want = [int(x) for x in sys.argv[2:]]
threads = {}
for f in glob.glob(str(OUT / "stage_batch*.json")):
    for t in json.loads(pathlib.Path(f).read_text(encoding="utf-8"))["threads"]:
        threads[t["position"]] = t
def pause(a, b): time.sleep(random.uniform(a, b))
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(storage_state=str(SESSION), viewport={"width": 1300, "height": 900})
    pg = ctx.new_page()
    for k, pos in enumerate(want):
        t = threads.get(pos); h = (t or {}).get("instagram")
        if not h: print(f"#{pos}: no handle"); continue
        if k: pause(40, 90)
        rec = {"handle": h, "bio": "", "posts": [], "error": None}
        try:
            pg.goto(f"https://www.instagram.com/{h}/", wait_until="domcontentloaded", timeout=60000); pause(4, 8)
            if "accounts/login" in pg.url: raise RuntimeError("Instagram session expired")
            rec["bio"] = html.unescape(pg.locator('meta[name="description"]').get_attribute("content") or "")[:400]
            for _ in range(2): pg.mouse.wheel(0, random.randint(500, 900)); pause(2, 4)
            seen = set()
            for _ in range(3):
                for a in pg.locator('a[href*="/p/"], a[href*="/reel/"]').all():
                    href = a.get_attribute("href") or ""
                    u = re.sub(r"^/[^/]+/(?=(p|reel)/)", "/", href)
                    if not u or u in seen: continue
                    seen.add(u)
                    img = a.locator("img").first
                    alt = (img.get_attribute("alt") if img.count() else "") or ""
                    rec["posts"].append({"link": "https://www.instagram.com" + u, "date": "", "caption": html.unescape(alt)[:700],
                                         "other_account": not href.startswith("/" + h + "/")})
                    if len(rec["posts"]) >= N: break
                if len(rec["posts"]) >= N: break
                pg.mouse.wheel(0, random.randint(600, 1000)); pause(3, 6)
        except Exception as e:
            rec["error"] = str(e).splitlines()[0][:150]
        (IG / f"{pos:03d}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"#{pos} @{h}: {len(rec['posts'])} posts" + (f" ERROR {rec['error']}" if rec["error"] else ""), flush=True)
        if rec["error"]:
            print("STOP: blocked or failed, backing off"); break
    b.close()
