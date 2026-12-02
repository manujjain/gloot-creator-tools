"""Offline tests for the story tracker speed-ups + completeness guarantees (18 Nov).
No Instagram, no network, no Drive: fakes only; every file goes to a temp folder.
Run: python tools/order_status/test_story_pipeline.py"""
import sys, json, time, shutil, pathlib, tempfile, threading, subprocess, types, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import story_check as sc
import check_orders as co

passed = failed = 0
TMP = pathlib.Path(tempfile.mkdtemp(prefix="story_pipe_test_"))


def check(name, got, expect=True):
    global passed, failed
    ok = got == expect
    passed += ok
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> got {got!r}, expected {expect!r}"))


# every path the code writes -> temp (the real tools/order_status files are never touched)
sc.PROOF_DIR = TMP / "story_proof"
sc.READY_DIR = TMP / "review_ready"
sc.RUN_LOCK = sc.READY_DIR / "_collector_running.json"
sc.QUEUE = sc.READY_DIR / "_queued_decisions.jsonl"
sc.DECIDE_LOCK = sc.READY_DIR / "_decide.lock"
sc.SEEN = TMP / "story_seen.json"
sc.REVIEW = TMP / "story_review.json"
sc.RUN_REPORT = TMP / "story_run_report.json"
sc.ORDERS_CSV = TMP / "orders.csv"
sc.HERE = TMP
sc.DRIVE_TOKEN = TMP / "no_drive_token.json"

UTC = dt.timezone.utc
DELIVERED = dt.datetime(2026, 11, 10, 8, 0, tzinfo=sc.SAST)
QUIET = lambda *a, **k: None


def item(sid, hours_after=5, mentions=(), video=True, url="u", reshare=None, links=(), hints=()):
    return {"id": sid, "posted": DELIVERED + dt.timedelta(hours=hours_after), "mentions": set(mentions),
            "video": video, "reshare": reshare, "url": (f"https://cdn/{sid}" if url else None),
            "ext": ".mp4" if video else ".jpg", "links": list(links), "hints": list(hints), "feed_code": None}


def reel(*its):
    return {it["id"]: it for it in its}


class FakeFetch:
    """CDN fake: per-url list of outcomes ('ok' / 'fail'); tracks max parallel downloads."""
    def __init__(self, plan=None, delay=0.05):
        self.plan, self.delay, self.calls = plan or {}, delay, []
        self.active = self.max_active = 0
        self.lock = threading.Lock()

    def __call__(self, url):
        with self.lock:
            self.calls.append(url)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            time.sleep(self.delay)
            outcomes = self.plan.get(url, ["ok"])
            n = sum(1 for c in self.calls if c == url) - 1
            if outcomes[min(n, len(outcomes) - 1)] == "fail":
                raise IOError("CDN 403")
            return b"x" * 5000
        finally:
            with self.lock:
                self.active -= 1


def shooter(plan=None, log=None):
    """shoot_fn fake: writes a PNG-ish file; plan[sid] = list of 'ok'/'blank'/'error' per call."""
    plan, calls = plan or {}, {}

    def f(sid, out):
        n = calls.get(sid, 0)
        calls[sid] = n + 1
        if log is not None:
            log.append(("shoot", sid))
        what = (plan.get(sid) or ["ok"])[min(n, len(plan.get(sid) or ["ok"]) - 1)]
        if what == "error":
            raise co.Flag(f"could not open story {sid}")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"png")
        return what == "ok"
    f.calls = calls
    return f


def run_one(its, *, known=(), seen=None, review=None, fetch=None, shoot=None, fallback=None, load=None):
    seen = {} if seen is None else seen
    review = {} if review is None else review
    dl = sc.Downloader(fetch or FakeFetch())
    res = sc.check_one("cre8tor", 5, "C123", DELIVERED, set(known), seen, review,
                       load=load or (lambda: reel(*its)), shoot_fn=shoot or shooter(),
                       dl=dl, fallback=fallback or (lambda it, base: None), log=QUIET)
    return res, seen, review, dl.close()


# ============================================================ 1. parallel downloads
fetch = FakeFetch(delay=0.2)
log = []
its = [item(f"10000000000000000{i}", video=i % 2 == 0) for i in range(6)]
res, seen, review, st = run_one(its, fetch=fetch, shoot=shooter(log=log))
check("downloads ran in parallel (more than 1 at a time)", fetch.max_active > 1)
check("downloads never more than DL_WORKERS at once", fetch.max_active <= sc.DL_WORKERS)
check("every download finished: submitted == finished", (st["submitted"], st["finished"], st["all_finished"]), (6, 6, True))
check("every story recorded with its original file on disk",
      all(seen[i["id"]].get("orig") and pathlib.Path(seen[i["id"]]["orig"]).exists() for i in its))
check("no .part files left behind", list(sc.PROOF_DIR.rglob("*.part")), [])
check("all 6 recorded, none flagged", (len(res["recorded"]), res["flagged"]), (6, {}))
check("screenshots strictly one per story, in order", [s for _, s in log], [i["id"] for i in its])

# failure -> retry once -> fine
sid = "200000000000000001"
fetch = FakeFetch(plan={f"https://cdn/{sid}": ["fail", "ok"]})
res, seen, review, st = run_one([item(sid)], fetch=fetch)
check("failed download retried once then recorded clean", (res["recorded"], fetch.calls.count(f"https://cdn/{sid}")), ([sid], 2))

# failure twice -> browser fallback -> still fails -> FLAGGED (but screenshot kept, story in review)
sid = "200000000000000002"
fb_calls = []
fetch = FakeFetch(plan={f"https://cdn/{sid}": ["fail", "fail"]})
res, seen, review, st = run_one([item(sid)], fetch=fetch, fallback=lambda it, base: fb_calls.append(it["id"]))
check("2 failed tries -> browser fallback tried", fb_calls, [sid])
check("original missing -> story FLAGGED with reason", "original: download failed" in res["flagged"].get(sid, ""))
check("flagged story still kept for review (never lost)", (sid in review, seen[sid]["decision"]), (True, "pending"))
check("flag stored on the record", any("original" in f for f in review[sid]["flags"]))
check("flagged story is NOT counted as cleanly recorded", res["recorded"], [])

# failure twice -> browser fallback succeeds -> clean
sid = "200000000000000003"
res, seen, review, st = run_one([item(sid)], fetch=FakeFetch(plan={f"https://cdn/{sid}": ["fail"]}),
                                fallback=lambda it, base: str(base.with_suffix(".mp4")))
check("browser fallback rescues the original", (res["recorded"], res["flagged"]), ([sid], {}))

# Instagram gave no URL -> flagged
res, seen, review, st = run_one([item("300000000000000001", url=False)])
check("no media URL -> flagged, not silently recorded", "no photo/video URL" in res["flagged"].get("300000000000000001", ""))
check("no URL -> nothing submitted", st["submitted"], 0)

# downloads are all waited for before anything is recorded
order = []


class SlowFetch(FakeFetch):
    def __call__(self, url):
        r = super().__call__(url)
        order.append(("downloaded", url))
        return r


class SpySeen(dict):
    def __setitem__(self, k, v):
        order.append(("recorded", k))
        super().__setitem__(k, v)


its = [item(f"40000000000000000{i}") for i in range(3)]
run_one(its, fetch=SlowFetch(delay=0.3), seen=SpySeen())
first_rec = next(i for i, x in enumerate(order) if x[0] == "recorded")
check("all downloads finished before the first story was recorded",
      sum(1 for x in order[:first_rec] if x[0] == "downloaded"), 3)

# ============================================================ 4. blank screenshots
sid = "500000000000000001"
sh = shooter({sid: ["blank", "ok"]})
res, *_ = run_one([item(sid)], shoot=sh)
check("media not loaded -> retried once -> fine", (sh.calls[sid], res["recorded"]), (2, [sid]))
sh = shooter({sid: ["blank", "blank"]})
res, seen, review, _ = run_one([item(sid)], shoot=sh)
check("still blank after retry -> FLAGGED (never saved silently)",
      (sh.calls[sid], "never loaded" in res["flagged"].get(sid, "")), (2, True))
check("blank-flagged story kept in review with its flag", any("never loaded" in f for f in review[sid]["flags"]))

# story can't be opened -> flagged, not recorded; 2 in a row -> rest flagged 'not attempted'
ids = [f"60000000000000000{i}" for i in range(4)]
sh = shooter({ids[0]: ["error"], ids[1]: ["error"]})
res, seen, review, st = run_one([item(i) for i in ids], shoot=sh)
check("screenshot error -> flagged, not in seen (retried next run)", (ids[0] in res["flagged"], ids[0] in seen), (True, False))
check("after 2 failures in a row the rest are flagged, not skipped silently",
      all("not attempted" in res["flagged"][i] for i in ids[2:]))
check("downloads of failed stories still all finished", st["all_finished"], True)
check("reconciled even with failures", res["reconciled"], True)

# ============================================================ 1. per-creator reconciliation
lines = []
its = [item("700000000000000001"), item("700000000000000002"), item("700000000000000003", hours_after=-30),
       item("700000000000000004"), item("700000000000000005", url=False)]
seen0 = {"700000000000000002": {"decision": "not_gloot"}}
dl = sc.Downloader(FakeFetch())
res = sc.check_one("cre8tor", 5, "C123", DELIVERED, {"700000000000000004"}, seen0, {},
                   load=lambda: reel(*its), shoot_fn=shooter(), dl=dl, fallback=lambda *a: None, log=lines.append)
dl.close()
check("buckets: recorded / already / before delivery / flagged",
      (res["recorded"], sorted(res["already"]), res["before_delivery"], list(res["flagged"])),
      (["700000000000000001"], ["700000000000000002", "700000000000000004"], ["700000000000000003"], ["700000000000000005"]))
check("reconciled live 5 = 1 + 2 + 1 + 1", res["reconciled"])
check("prints 'live N = new X + seen Y + ...'", lines[0].strip(), "@cre8tor: live 5 = new 1 + seen 2 + before delivery 1 + flagged 1")

# ============================================================ 2. creator outcomes
def boom():
    raise co.Flag("@x has a story viewer but no story data was found")


res, *_ = run_one([], load=boom)
check("load failure -> creator FLAGGED with reason", (res["outcome"], "no story data" in res["reason"]), ("flagged", True))
res, *_ = run_one([], load=lambda: (_ for _ in ()).throw(sc.SessionLost("Instagram login wall")))
check("login wall -> flagged + session_lost", (res["outcome"], res.get("session_lost")), ("flagged", True))
res, *_ = run_one([], load=lambda: {})
check("no live stories outcome", res["outcome"], "no_live_stories")


class FakePage:
    """Instagram profile page fake: page.evaluate(PROFILE_JS) returns what the page shows (title is always
    'Instagram', like the real site)."""
    def __init__(self, url, header="", og_url="", og_title="", json_user=False, body="", login_form=False,
                 ready_after=0, scripts=None):
        self.url, self.t, self.ready_after = url, 0, ready_after
        self.info = dict(header=header, og_url=og_url, og_title=og_title, json_user=json_user, body=body,
                         login_form=login_form)
        self.scripts, self.gone_to = scripts or [], []

    def wait_for_timeout(self, ms):
        self.t += ms

    def title(self):
        return "Instagram"

    def evaluate(self, js, arg=None):
        return dict(self.info) if self.t >= self.ready_after else {}

    def goto(self, url, wait_until=None):
        self.gone_to.append(url)
        self.url = url


class FakeCol:
    def __init__(self, blobs=None, page_blobs=None):
        self.blobs, self.page_blobs = list(blobs or []), list(page_blobs or [])

    def add_page_scripts(self, page):
        self.blobs += self.page_blobs


def profile(page, col=None):
    try:
        r = sc.check_profile(page, "cre8tor", col)
        return "ok"
    except sc.SessionLost as e:
        return "session_lost"
    except co.Flag as e:
        return "flag: " + str(e)


PURL = "https://www.instagram.com/cre8tor/"
check("title 'Instagram' + username in header -> profile verified (no live stories)",
      profile(FakePage(PURL, header="cre8tor\nFollow\n120 posts")), "ok")
check("og:url of her profile -> verified", profile(FakePage(PURL, og_url="https://www.instagram.com/cre8tor/")), "ok")
check("og:title (@handle) -> verified", profile(FakePage(PURL, og_title="Cre (@cre8tor) • Instagram photos")), "ok")
check("profile JSON with her username -> verified", profile(FakePage(PURL, json_user=True)), "ok")
check("look-alike handle in header is NOT her (cre8tor.x)", profile(FakePage(PURL, header="cre8tor.x")).startswith(
    "flag: profile page did not load"))
check("nothing about her on the page -> flagged", profile(FakePage(PURL)).startswith("flag: profile page did not load"))
check("signals arrive late -> still verified", profile(FakePage(PURL, header="cre8tor", ready_after=1500)), "ok")
check("login URL -> SessionLost", profile(FakePage("https://www.instagram.com/accounts/login/?next=x")), "session_lost")
check("login form on her profile -> SessionLost", profile(FakePage(PURL, login_form=True)), "session_lost")
check("private account -> flagged", profile(FakePage(PURL, header="cre8tor", body="This account is private")).startswith(
    "flag: private"))
check("page not available -> flagged", profile(FakePage(PURL, body="Sorry, this page isn't available.")).startswith(
    "flag: page not available"))
check("redirected elsewhere -> flagged", profile(FakePage("https://www.instagram.com/")).startswith("flag: no story viewer"))
now_ts = int(time.time())
user = lambda lr: {"data": {"user": {"username": "cre8tor", "latest_reel_media": lr}}}
check("profile data says a story is live but the story page redirected -> flagged",
      profile(FakePage(PURL, header="cre8tor"), FakeCol(page_blobs=[user(now_ts - 3600)])).startswith("flag: her profile data shows a live story"))
check("profile data: newest story older than 24 h -> verified no live stories",
      profile(FakePage(PURL, header="cre8tor"), FakeCol(page_blobs=[user(now_ts - 30 * 3600)])), "ok")

# story viewer opened but no story items (@danike.vandenberg / @simply_neo.m on 18 Nov)
def no_items(page, col):
    try:
        return sc.no_items_check(page, col, "cre8tor")
    except sc.SessionLost:
        return "session_lost"
    except co.Flag as e:
        return "flag: " + str(e)


empty_reel = {"reels_media": [{"user": {"username": "cre8tor"}, "items": []}]}
check("viewer + Instagram sent her reel with 0 items -> verified no live stories",
      no_items(FakePage("https://www.instagram.com/stories/cre8tor/"), FakeCol(blobs=[empty_reel])), {})
pg = FakePage(PURL, header="cre8tor")
check("viewer + no data -> her profile says no story in 24 h -> verified no live stories",
      no_items(pg, FakeCol(page_blobs=[user(0)])), {})
check("  ...and it opened her profile to check", pg.gone_to, [PURL])
check("viewer + no data + profile can't confirm -> flagged (never 'no stories')",
      no_items(FakePage(PURL, header="cre8tor"), FakeCol()).startswith("flag: @cre8tor: story viewer opened but no story data"))
check("viewer + no data + profile unavailable (deactivated) -> flagged with reason",
      no_items(FakePage(PURL, body="Sorry, this page isn't available."), FakeCol()), "flag: page not available")
check("viewer + no data + profile shows a live story -> flagged",
      no_items(FakePage(PURL, header="cre8tor"), FakeCol(page_blobs=[user(now_ts - 60)])).startswith("flag: her profile data shows a live story"))

# ============================================================ grid covers the whole video
HAVE_FF = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
vids = TMP / "vids"
vids.mkdir()


def make_video(name, secs):
    p = vids / name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration={secs}:size=180x320:rate=4",
                    "-pix_fmt", "yuv420p", str(p)], check=True)
    return p


if HAVE_FF:
    v75 = make_video("v75.mp4", 75)
    g = sc.build_grid(v75, "900000000000000075", TMP / "grid_test")
    labels = [lab for _, lab in g["frames"]]
    check("75 s video: complete grid", (g["complete"], g["error"]), (True, None))
    check("75 s video: a frame for every second 0..74", [f"{s}s" for s in range(75)] == labels[:75])
    check("75 s video: last frame included", labels[-1], "END")
    check("75 s video: 3 grid pages (6x5 per page)", len(g["grid"]), 3)
    from PIL import Image
    with Image.open(g["frames"][0][0]) as im:
        check("tiles are 180 px wide", im.width, 180)
    v4 = make_video("v4.mp4", 4)
    g4 = sc.build_grid(v4, "900000000000000004", TMP / "grid_test")
    check("4 s video: 4 frames + END, one page, complete",
          ([lab for _, lab in g4["frames"]], len(g4["grid"]), g4["complete"]), (["0s", "1s", "2s", "3s", "END"], 1, True))
    # still/photo story with music: 1 fps picture stream (9 s) shorter than the sound (9.6 s) - 18 Nov fault
    still = vids / "still.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=9:size=180x320:rate=1",
                    "-f", "lavfi", "-i", "sine=duration=9.6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "1",
                    "-c:a", "aac", str(still)], check=True)
    gs = sc.build_grid(still, "900000000000000009", TMP / "grid_test")
    check("still-image video (picture 9 s, sound 9.6 s): complete with END", (gs["complete"], gs["error"],
          gs["frames"][-1][1]), (True, None, "END"))
    check("still-image video: every picture second covered", [l for _, l in gs["frames"][:9]], [f"{i}s" for i in range(9)])
    check("still-image video: labelled as still picture", "last picture stays on screen" in (gs["note"] or ""))
    # 0.45 s picture inside a 3.4 s file (the 0-frame case, 4032476888793405108)
    short = vids / "short.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=0.45:size=180x320:rate=20",
                    "-f", "lavfi", "-i", "sine=duration=3.4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(short)], check=True)
    gsh = sc.build_grid(short, "900000000000000045", TMP / "grid_test")
    check("0.45 s picture + 3.4 s sound: frames found + END, complete",
          (len(gsh["frames"]) >= 2, gsh["frames"][-1][1], gsh["complete"]), (True, "END", True))
    # shared reel: the story only holds ~60 s of it -> never complete, clearly labelled
    v61 = make_video("v61.mp4", 61)
    gr = sc.build_grid(v61, "900000000000000061", TMP / "grid_test", reshare="shared post")
    check("shared reel story clip >= 59 s -> NOT complete, labelled 'story clip shorter than shared reel'",
          (gr["complete"], "story clip shorter than shared reel" in gr["error"]), (False, True))
    check("own 61 s video is complete", sc.build_grid(v61, "900000000000000062", TMP / "grid_test")["complete"], True)
    gm = sc.build_grid(TMP / "nope.mp4", "900000000000000000", TMP / "grid_test")
    check("missing original -> grid incomplete with reason", (gm["complete"], gm["error"]), (False, "original video file missing"))
else:
    print("SKIP grid tests: ffmpeg/ffprobe not found")

# ============================================================ ready marker
sc.ORDERS_CSV.write_text("creator_id,products\nC123,\"Loaded Water Collagen, Gummies Burn\"\n", encoding="utf-8")
check("products from data/orders.csv by creator_id", sc.products_for("C123", "sheet value"), "Loaded Water Collagen, Gummies Burn")
check("products fallback to Sheet1 value", sc.products_for("C999", "sheet value"), "sheet value")

posted = (DELIVERED + dt.timedelta(hours=3)).isoformat()
recs = {
    "800000000000000001": {"handle": "cre8tor", "row": 5, "creator_id": "C123", "id": "800000000000000001",
                           "posted": posted, "mentions": [], "video": False, "shot": "a.png", "orig": "a.jpg"},
    "800000000000000002": {"handle": "cre8tor", "row": 5, "creator_id": "C123", "id": "800000000000000002",
                           "posted": posted, "mentions": ["glootenergy"], "video": True, "shot": "b.png",
                           "orig": str(v75) if HAVE_FF else "b.mp4", "reshare": None},
    "800000000000000003": {"handle": "cre8tor", "row": 5, "creator_id": "C123", "id": "800000000000000003",
                           "posted": posted, "mentions": [], "video": True, "shot": "c.png", "orig": None,
                           "flags": ["original: download failed"]},
    "800000000000000004": {"handle": "cre8tor", "row": 5, "creator_id": "C123", "id": "800000000000000004",
                           "posted": posted, "mentions": [], "video": False, "shot": "d.png", "orig": "d.jpg",
                           "reshare": "shared post"},
}
fake_grid = lambda v, sid: {"grid": [f"{sid}_grid_1.jpg"], "frames": [], "complete": True, "duration": 12.0, "error": None}
mp = sc.write_ready_marker("C123", "cre8tor", 5, recs, sc.products_for("C123"), grid_fn=fake_grid)
m = json.loads(mp.read_text(encoding="utf-8"))
check("marker file named by creator_id", mp.name, "C123.json")
check("marker lists every pending id", sorted(i["id"] for i in m["items"]), sorted(recs))
check("marker header fields", (m["creator_id"], m["handle"], m["row"], m["status"], m["pending_count"], m["products"]),
      ("C123", "cre8tor", 5, "ready", 4, "Loaded Water Collagen, Gummies Burn"))
it2 = next(i for i in m["items"] if i["id"] == "800000000000000002")
check("video item has grid, shot, original, posted, mentions",
      (it2["grid"], it2["shot"], bool(it2["orig"]), bool(it2["posted_ist"]), it2["mentions"], it2["grid_complete"]),
      (["800000000000000002_grid_1.jpg"], "b.png", True, True, ["glootenergy"], True))
it3 = next(i for i in m["items"] if i["id"] == "800000000000000003")
check("video without original -> grid_complete False + reason, flags carried",
      (it3["grid_complete"], it3["grid_error"], it3["flags"]), (False, "original video missing", ["original: download failed"]))
check("photo item has no grid", next(i for i in m["items"] if i["id"] == "800000000000000001")["grid"], [])
check("no marker for a creator with nothing pending", sc.write_ready_marker("C9", "x", 9, {}, ""), None)

# ============================================================ review sheet ordering + completeness
rv = {k: dict(v) for k, v in recs.items()}
rv["800000000000000005"] = {"handle": "cre8tor", "row": 5, "creator_id": "C123", "id": "800000000000000005",
                            "posted": posted, "mentions": [], "video": False, "shot": "e.png", "orig": "e.jpg",
                            "links": ["https://glootnu.com/products/x"]}      # pending AFTER the marker was written
rv["899999999999999999"] = {"handle": "other", "row": 6, "creator_id": "C777", "id": "899999999999999999", "posted": posted}
if HAVE_FF:
    sc.write_ready_marker("C123", "cre8tor", 5, recs, "Loaded Water Collagen")   # real grids this time
    def no_rebuild(v, sid):
        raise AssertionError("grid rebuilt")
    sc.write_ready_marker("C123", "cre8tor", 5, recs, "Loaded Water Collagen", grid_fn=no_rebuild)
    m2 = json.loads((sc.READY_DIR / "C123.json").read_text(encoding="utf-8"))
    check("next run reuses a complete grid (no rebuild), keeps history",
          (next(i for i in m2["items"] if i["id"] == "800000000000000002")["grid_complete"], len(m2["history"]) >= 1),
          (True, True))
rv["800000000000000001"]["hints"] = []
r = sc.build_review_sheet("C123", review=rv)
order_ids = [i["id"] for i in r["items"]]
check("review sheet has EVERY pending id of hers (incl. one added after the marker), none of others",
      sorted(order_ids), sorted(k for k in rv if k.startswith("8000")))
check("likely-Gloot first (mention / link sticker / shared post), then the rest",
      set(order_ids[:3]), {"800000000000000002", "800000000000000004", "800000000000000005"})
check("unlikely items still on the sheet (sorting never drops)", set(order_ids[3:]), {"800000000000000001", "800000000000000003"})
check("sheet pages written", all(pathlib.Path(p).exists() for p in r["pages"]) and len(r["pages"]) >= 1)
from PIL import Image
with Image.open(r["pages"][0]) as im:
    check("sheet page small enough to read without shrinking tiles (<=1300 x 1700)", im.width <= 1300 and im.height <= 1700)
if HAVE_FF:
    check("75 s video split over several sheet pages", len(r["pages"]) >= 3)
m = json.loads((sc.READY_DIR / "C123.json").read_text(encoding="utf-8"))
check("marker records which ids were on the sheet", sorted(m["sheet_ids"]), sorted(order_ids))
check("sort helper keeps every item", len(sc.sort_pending([{"posted": "b"}, {"posted": "a", "mentions": ["glootx"]}])), 2)

# ============================================================ 5. marker done only when every id is decided
seen5 = {k: {"decision": "pending"} for k in order_ids}
ok, msg = sc.marker_done("C123", seen=seen5, review=rv)
check("marker NOT done while ids undecided", (ok, "no decision yet" in msg), (False, True))
for k in order_ids[:-1]:
    seen5[k] = {"decision": "not_gloot"}
rv_left = {k: v for k, v in rv.items() if k == order_ids[-1] or k.startswith("8999")}
rv_left[order_ids[-1]] = {**rv_left[order_ids[-1]], "unsure": True}
ok, msg = sc.marker_done("C123", seen=seen5, review=rv_left)
check("marker done when all decided or explicitly 'unsure -> the user'", ok, True)
check("done summary counts", json.loads((sc.READY_DIR / "C123.json").read_text(encoding="utf-8"))["summary"],
      {"not_gloot": 4, "unsure -> the user": 1})
rv_new = dict(rv_left)
rv_new["800000000000000009"] = {"handle": "cre8tor", "row": 5, "creator_id": "C123", "id": "800000000000000009", "posted": posted}
ok, msg = sc.marker_done("C123", seen=seen5, review=rv_new)
check("marker NOT done if a pending id never made it onto her sheet", (ok, "not on her review sheet" in msg), (False, True))

# reject guard: a video can't be rejected without its whole-video grid
okv, why = sc.video_reviewable("1", {"video": True, "orig": None})
check("video with no original can't be rejected (stays for the user)", (okv, "original missing" in why), (False, True))
check("photo can be rejected from its screenshot", sc.video_reviewable("1", {"video": False, "orig": None})[0], True)
check("video whose marker has a complete grid can be rejected", sc.video_reviewable("800000000000000002", recs["800000000000000002"])[0], True)

# ============================================================ sheet built DURING a run (18 Nov snag)
recs_run = {f"81000000000000000{i}": {"handle": "dur", "row": 7, "creator_id": "C555", "id": f"81000000000000000{i}",
                                      "posted": posted, "mentions": [], "video": False, "shot": "x.png", "orig": "x.jpg"}
            for i in range(3)}
sc.write_ready_marker("C555", "dur", 7, recs_run, "Gummies")
ids_run = sorted(recs_run)
sc.queue_decisions(types.SimpleNamespace(approve=None, reject=[ids_run[0]], not_counted=None, unsure=None,
                                         note=None, by_user=False))
r = sc.build_review_sheet("C555", review={}, seen={})   # run going: story_review.json / story_seen.json not saved yet
check("sheet during the run shows every marker story (review file not saved yet)", sorted(i["id"] for i in r["items"]), ids_run)
check("queued decision shown on the sheet, story still listed", next(i for i in r["items"] if i["id"] == ids_run[0])["queued"],
      "reject")
sc.QUEUE.unlink()                                        # the run ended and applied the queue:
seen_after = {ids_run[0]: {"decision": "not_gloot"}, ids_run[1]: {"decision": "gloot"}, ids_run[2]: {"decision": "pending"}}
review_after = {ids_run[2]: {**recs_run[ids_run[2]], "unsure": True}}
ok, msg = sc.marker_done("C555", seen=seen_after, review=review_after)
check("marker done after the run without rebuilding the sheet (decided + unsure)", (ok, msg[:4]), (True, "done"))
review_new = {**review_after, "810000000000000009": {"handle": "dur", "row": 7, "creator_id": "C555",
                                                     "id": "810000000000000009", "posted": posted}}
ok, msg = sc.marker_done("C555", seen=seen_after, review=review_new)
check("but a NEW open story not on the sheet still blocks done", (ok, "not on her review sheet" in msg), (False, True))

# ============================================================ --rebuild-grids (offline)
if HAVE_FF:
    rv_rb = {"820000000000000001": {"id": "820000000000000001", "creator_id": "C556", "row": 8, "posted": posted,
                                    "video": True, "orig": str(still), "shot": "s.png"},
             "820000000000000002": {"id": "820000000000000002", "creator_id": "C556", "row": 8, "posted": posted,
                                    "video": True, "orig": None, "shot": "s.png"},
             "820000000000000003": {"id": "820000000000000003", "creator_id": "C556", "row": 8, "posted": posted,
                                    "video": False, "orig": "p.jpg", "shot": "s.png"}}
    broken = lambda v, sid: {"grid": [], "frames": [], "complete": False, "duration": 9.1, "error": "end frame missing"}
    sc.write_ready_marker("C556", "rb", 8, rv_rb, "", grid_fn=broken)
    rb = sc.rebuild_grids(None, review=rv_rb)
    check("rebuild-grids: all pending videos (photos skipped)", rb["videos"], 2)
    check("rebuild-grids: still video now complete, missing original stays incomplete with reason",
          (rb["complete"], list(rb["incomplete"])), (1, ["original video missing"]))
    mrb = json.loads((sc.READY_DIR / "C556.json").read_text(encoding="utf-8"))
    check("rebuild-grids: marker updated", next(i for i in mrb["items"] if i["id"] == "820000000000000001")["grid_complete"], True)
    check("rebuild-grids by id", sc.rebuild_grids(["820000000000000001", "1"], review=rv_rb)["not_found"], ["1"])

# ============================================================ run lock + queued decisions
check("no lock -> collector not running", sc.collector_running(), False)
sc.save_json(sc.RUN_LOCK, {"pid": 999999})
check("lock of a dead process is ignored", sc.collector_running(), False)
import os
sc.save_json(sc.RUN_LOCK, {"pid": os.getpid()})
check("lock of a live process -> running", sc.collector_running(), True)
sc.queue_decisions(types.SimpleNamespace(approve=["1"], reject=None, not_counted=None, unsure=["2"], note="hmm", by_user=False))
ok, msg = sc.marker_done("C123", seen=seen5, review=rv_left)
check("marker can't be done while a run is going / decisions queued", ok, False)
sc.RUN_LOCK.unlink()
applied = []
n = sc.apply_queue(decide_fn=lambda a: applied.append((a.approve, a.reject, a.unsure, a.note)))
check("queued decisions applied after the run, through decide()", (n, applied), (1, [(["1"], None, ["2"], "hmm")]))
check("queue emptied (never applied twice)", sc.queued_entries(), [])
with sc.DecideMutex(wait_s=1):
    check("decide mutex held", sc.DECIDE_LOCK.exists())
check("decide mutex released", sc.DECIDE_LOCK.exists(), False)

# ============================================================ 6. whole run (fake browser) -> run report
class FakeCtx:
    def new_page(self): return types.SimpleNamespace(goto=QUIET, wait_for_timeout=QUIET, url="https://www.instagram.com/",
                                                     evaluate=lambda js: "UA", on=QUIET)
    def storage_state(self, path=None): pass


class FakePW:
    def __enter__(self):
        b = types.SimpleNamespace(new_context=lambda **k: FakeCtx(), close=QUIET)
        return types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **k: b))
    def __exit__(self, *a): return False


class FakeSheet:
    def __init__(self, cfg):
        def row(n, h, cid):
            return {"row": n, "ig_url": f"https://www.instagram.com/{h}/", "profile_url": "", "name": h,
                    "status": "Delivered", "delivered_at": "10 Nov, 8:00AM", "products": "Gummies", "creator_id": cid}
        self.rows = [row(2, "alpha", "C001"), row(3, "bravo", "C002"), row(4, "charlie", "C003")]


class RunTabs(sc.Tabs):
    def __init__(self, main, dry):
        self.dry, self.post_values = True, []
        self.values = {sc.STORY_TAB: [sc.STORY_HEAD], sc.REPOST_TAB: [sc.REPOST_HEAD], sc.WEEK_TAB: [sc.WEEK_HEAD]}
        self.updates = {k: [] for k in self.values}


REELS = {"alpha": reel(item("110000000000000001", mentions=["glootgirl"]), item("110000000000000002")),
         "charlie": {}, "glootgirl": reel()}


def fake_load(page, col, h):
    if h == "bravo":
        raise co.Flag("@bravo has a story viewer but no story data was found")
    return REELS[h]


saved = dict(sync_playwright=sc.sync_playwright, GoogleSheet=co.GoogleSheet, Tabs=sc.Tabs, load_reel=sc.load_reel,
             shoot=sc.shoot, Collector=sc.Collector, http_get=sc.http_get, CONFIG=co.CONFIG, recount=sc.recount)
sc.sync_playwright, co.GoogleSheet, sc.Tabs, sc.load_reel = FakePW, FakeSheet, RunTabs, fake_load
sc.shoot = lambda page, h, sid, out: (out.parent.mkdir(parents=True, exist_ok=True), out.write_bytes(b"p"), True)[2]
sc.Collector = lambda page: None
sc.http_get = lambda url, ua, timeout=60: b"y" * 4000
sc.recount = lambda tabs: None
co.CONFIG = TMP / "config.json"
co.CONFIG.write_text("{}")
sc.save_json(sc.SEEN, {})
sc.save_json(sc.REVIEW, {})
args = types.SimpleNamespace(dry_run=False, headed=False, only=None, all_delivered=True)
now_real = dt.datetime
rep = sc.run(args)
check("run lock released after the run", sc.RUN_LOCK.exists(), False)
check("run report written", sc.RUN_REPORT.exists())
rep = json.loads(sc.RUN_REPORT.read_text(encoding="utf-8"))
check("every watched creator accounted for: 3 = 1 opened + 1 no stories + 1 flagged",
      (rep["totals"]["creators_watched"], rep["totals"]["opened"], rep["totals"]["no_live_stories"],
       rep["totals"]["flagged_creators"]), (3, 1, 1, 1))
check("flagged creator listed for recheck", rep["recheck_handles"], ["bravo"])
check("run ok (all counts add up)", (rep["ok"], rep["problems"]), (True, []))
check("downloads submitted == finished", (rep["downloads"]["submitted"], rep["downloads"]["all_finished"]), (2, True))
check("untagged story -> ready marker for her creator_id", pathlib.Path(rep["ready_markers"]["alpha"]).name, "C001.json")
check("review queue saved", list(json.loads(sc.REVIEW.read_text(encoding="utf-8"))), ["110000000000000002"])
check("tagged story counted", rep["totals"]["new_tagged"], 1)

# a run report with a broken reconciliation is NOT ok
bad = sc.run_report(dt.datetime.now(sc.IST), args, {"a": 2, "b": 3},
                    [{**sc.creator_result("a", 2, "C1", "opened"), "reconciled": False, "live": 3}], {}, {"all_finished": False},
                    {}, [], {}, [], [])
check("report not ok: missing creator, bad reconcile, dropped download", (bad["ok"], len(bad["problems"])), (False, 3))

# ============================================================ --tagged-only (TEMPORARY, the user 24 Nov)
its = [item("800000000000000001", mentions=[sc.BRAND]), item("800000000000000002"),
       item("800000000000000003", mentions=["glootenergy"]), item("800000000000000004", hours_after=-30),
       item("800000000000000005")]
seen_t, review_t, lines, shot_log = {"800000000000000005": {"decision": "pending"}}, {}, [], []
fetch = FakeFetch()
dl = sc.Downloader(fetch)
res = sc.check_one("cre8tor", 5, "C123", DELIVERED, set(), seen_t, review_t, load=lambda: reel(*its),
                   shoot_fn=shooter(log=shot_log), dl=dl, fallback=lambda *a: None, log=lines.append, tagged_only=True)
dl.close()
check("tagged-only: tagged recorded, untagged skipped (incl. @glootenergy)",
      (res["recorded"], sorted(res["untagged_skipped"]), res["already"], res["before_delivery"]),
      (["800000000000000001"], ["800000000000000002", "800000000000000003"], ["800000000000000005"], ["800000000000000004"]))
check("tagged-only: no screenshot at all, only the tagged story downloaded",
      (shot_log, fetch.calls), ([], ["https://cdn/800000000000000001"]))
rec8 = seen_t["800000000000000001"]
check("tagged-only: proof = original (photo) / first frame (video), counted as tagged",
      (rec8["decision"], rec8["tagged"], pathlib.Path(rec8["orig"]).exists(), bool(rec8.get("proof")),
       res["tagged_recs"][0]["id"]), ("gloot", True, True, True, "800000000000000001"))
dl = sc.Downloader(FakeFetch(plan={"https://cdn/800000000000000009": ["fail"]}))
seen_f = {}
res_f = sc.check_one("cre8tor", 5, "C123", DELIVERED, set(), seen_f, {},
                     load=lambda: reel(item("800000000000000009", mentions=[sc.BRAND])), shoot_fn=shooter(),
                     dl=dl, fallback=lambda *a: None, log=QUIET, tagged_only=True)
dl.close()
check("tagged-only: original failed -> flagged, NOT recorded (next run retries)",
      ("800000000000000009" in res_f["flagged"], seen_f, res_f["tagged_recs"], res_f["reconciled"]),
      (True, {}, [], True))
check("tagged-only: untagged not in seen/review", (sorted(seen_t), review_t),
      (["800000000000000001", "800000000000000005"], {}))
check("tagged-only: reconciled + line shows untagged skipped",
      (res["reconciled"], "+ untagged skipped 2" in lines[0]), (True, True))
shot_log = []
dl = sc.Downloader(FakeFetch())
res = sc.check_one("cre8tor", 5, "C123", DELIVERED, set(), {}, {}, load=lambda: reel(item("800000000000000006")),
                   shoot_fn=shooter(log=shot_log), dl=dl, fallback=lambda *a: None, log=QUIET, tagged_only=True)
check("tagged-only: zero tagged -> no screenshot, no download", (shot_log, dl.close()["submitted"]), ([], 0))
lines = []
dl = sc.Downloader(FakeFetch())
sc.check_one("cre8tor", 5, "C123", DELIVERED, set(), {}, {}, load=lambda: reel(item("800000000000000007")),
             shoot_fn=shooter(), dl=dl, fallback=lambda *a: None, log=lines.append)
dl.close()
check("default run: reconcile line unchanged (no untagged bucket)", "untagged" in lines[0], False)

for k, v in saved.items():
    setattr(co if k in ("GoogleSheet", "CONFIG") else sc, k, v)
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
