"""Read-only, human-paced: open shortlisted posts by CLICKING the tile on the creator's profile (popup viewer, like a
person does), screenshot the photo / several video frames, close with Escape. Never clicks like/follow/comment.
Usage: python ig_look.py shortlist.json   ->  output/ig/look/<pos>_<n>_<k>.png  +  look_index.json"""
import json, pathlib, random, re, sys, time, glob
HERE = pathlib.Path(__file__).parent
OUT = HERE / "output"; LOOK = OUT / "ig" / (sys.argv[2] if len(sys.argv) > 2 else "look"); LOOK.mkdir(parents=True, exist_ok=True)
SESSION = HERE.parent / "order_status" / "ig_session.json"
from playwright.sync_api import sync_playwright
short = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
handles = {}
for f in glob.glob(str(OUT / "stage_batch*.json")):
    for t in json.loads(pathlib.Path(f).read_text(encoding="utf-8"))["threads"]:
        handles[str(t["position"])] = t.get("instagram")
def pause(a, b): time.sleep(random.uniform(a, b))
index = {}
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(storage_state=str(SESSION), viewport={"width": 1300, "height": 950})
    pg = ctx.new_page()
    for k, (pos, items) in enumerate(short.items()):
        h = handles.get(pos)
        if not h: continue
        if k: pause(40, 80)
        pg.goto(f"https://www.instagram.com/{h}/", wait_until="domcontentloaded", timeout=60000); pause(5, 9)
        if "accounts/login" in pg.url: print("STOP: session expired"); break
        index[pos] = []
        for n, it in enumerate(items):
            code = re.search(r"/(?:p|reel)/([^/]+)", it["link"]).group(1)
            tile = pg.locator(f'a[href*="/{code}/"]').first
            for _ in range(6):
                if tile.count(): break
                pg.mouse.wheel(0, random.randint(600, 900)); pause(2, 4)
            if not tile.count():
                print(f"#{pos} tile not found {code}"); continue
            pause(4, 10)
            tile.scroll_into_view_if_needed(); pause(1, 2)
            tile.click(); pause(3, 5)
            dlg = pg.locator('div[role="dialog"]').last
            shots = []
            vid = dlg.locator("video").first
            if vid.count():
                try: pg.evaluate("v=>{v.muted=true; v.play()}", vid.element_handle())
                except Exception: pass
                for j, wait in enumerate([1, 3, 4, 5, 6]):
                    time.sleep(wait)
                    f = LOOK / f"{pos}_{n}_{j}.png"; dlg.screenshot(path=str(f)); shots.append(str(f))
            else:
                f = LOOK / f"{pos}_{n}_0.png"; dlg.screenshot(path=str(f)); shots.append(str(f))
            index[pos].append({"link": it["link"], "why": it.get("why", ""), "video": bool(vid.count()), "shots": shots})
            print(f"#{pos} post {n+1}: {'video' if vid.count() else 'photo'} {len(shots)} shots", flush=True)
            pg.keyboard.press("Escape"); pause(3, 7)
    b.close()
(LOOK / f"look_index_{pathlib.Path(sys.argv[1]).stem}.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
print("done")
