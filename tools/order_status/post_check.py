"""
Gloot post tracker (reels, videos, photos and carousels on the profile grid).

For every creator whose order is Delivered (main tab), open their Instagram profile and
look at their latest 9 grid posts (pinned posts included if they are among the 9 newest).
Only posts made AFTER delivery can be about the gifted product; older ones are skipped.

Is it Gloot?  (from Instagram's own data: caption, tagged people incl. carousel slides,
collab co-authors, paid-partnership sponsor)
  - anything containing "gloot" (glootgirl, gloot_girl, glootnu, #gloot, "Gloot") -> counted
    "tagged" when it is an @mention / photo tag / collab / sponsor, else "not tagged"
  - 1 letter off "glootgirl" (glotgirl, glootgril)                          -> counted (tagged)
  - 2 letters off (could be "glowgirl")  -> review queue, marked "possible misspelt tag"
  - no Gloot words at all               -> review queue (screenshot + original saved)
Decisions: python tools/order_status/post_check.py --review | --approve CODE.. | --reject CODE..
Rejected (no Gloot) files are MOVED to reports/story_proof/_rejected/<handle>/, local only; deleted on the user's 'delete rejected' (media_rules.py). Gloot-but-not-counted posts: use --exclude (kept + counted off).

Sheet tab "Creator posts" (same row as the main tab):
  A Profile | B IG | C Delivered (SA) | D Posts | E Tagged | F Not tagged | G Reels/videos |
  H Photos/carousels | I Likes | J Last post (IST) | K Last checked (IST) | L.. one cell per post
  cell: =HYPERLINK(<instagram post url>, "09 Nov 2026, 3:10PM IST | DfC3l1_CHUK | reel | tagged")
Screenshot + original file(s) are saved locally (reports/story_proof/<handle>/) and in Drive.

Browser actions on Instagram: open profile and post pages only. No clicks, likes, follows, DMs.

"Checked up to" watermark (the user 19 Nov): tools/order_status/post_checked_upto.json (creator_id -> time); later runs
only look at her posts after it. Pending posts hold it back; >N new posts since -> FLAG, watermark kept.

Usage:
  python tools/order_status/post_check.py              # check + write sheet
  python tools/order_status/post_check.py --dry-run    # check, don't write sheet/Drive
  python tools/order_status/post_check.py --only HANDLE [HANDLE..]
  python tools/order_status/post_check.py --tagged-only   # TEMPORARY (the user 24 Nov, BFCM week): latest 12 posts; only posts
      with Gloot in Instagram's data (tag/collab/sponsor/@/#/caption) are downloaded + counted (proof = original /
      first frame, no post page opened); the rest are skipped and LISTED in post_skipped_untagged.json (28 Nov), so the
      watermark moves on; a later full review works from that list

Data ownership (hard rule): knowledge/rules/data-ownership.md - write only this tool's own tab/columns, never
delete/sort/insert rows, never rename headers; creators are identified by Creator ID / email, never by handle.
After a real run the local data/ files and the app page are refreshed (refresh_local.py).
"""
import sys, re, json, argparse, pathlib, datetime as dt
from playwright.sync_api import sync_playwright, Page, TimeoutError as PlaywrightTimeout

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_orders as co
import story_check as sc
import local_tab

HERE = co.HERE
SEEN = HERE / "post_seen.json"        # post code -> {"decision": "gloot"|"not_gloot"|"pending"|"before_delivery", ...}
REVIEW = HERE / "post_review.json"    # pending posts for the user
UPTO = HERE / "post_checked_upto.json"  # creator_id -> {"upto": iso time her posts are fully checked up to, ...}
                                        # (the user 19 Nov). This tool is its ONLY writer (data-ownership.md).
HANDLED = ("gloot", "not_gloot", "before_delivery", "skipped_untagged")   # decisions that let the watermark move past a post
# The user 28 Nov: tagged-only runs LIST the posts they skip (no Gloot in the data) here instead of leaving them
# unrecorded, so the watermark moves on (before: it froze at ~23 Nov, every run re-read the same ~500 posts and busy
# creators got "more than N new posts" flags = posts never seen). Kept out of post_seen.json on purpose: nothing is
# decided about them; a later full review can go through this list (code, url, handle, creator_id, posted, caption).
SKIPPED = HERE / "post_skipped_untagged.json"
LATEST = 9
POST_TAB = "Creator posts"
POST_HEAD = ["Profile link", "IG link", "Delivered (SA)", "Posts", "Tagged", "Not tagged", "Reels/videos",
             "Photos/carousels", "Likes", "Last post (IST)", "Last checked (IST)", "Posts ->"]
POST_FIRST = 12
P_DELIV, P_COUNT, P_TAGGED, P_UNTAGGED, P_VIDEO, P_PHOTO, P_LIKES, P_LAST, P_CHECKED = 3, 4, 5, 6, 7, 8, 9, 10, 11
POST_CELL_RE = re.compile(r"(\d{2} \w{3} \d{4}, \d{1,2}:\d{2}[AP]M) IST \| ([A-Za-z0-9_-]{6,}) \| "
                          r"(reel|video|photo|carousel) \| (tagged|not tagged)( \| not counted)?")
IST, SAST = sc.IST, sc.SAST
TARGETS = ("glootgirl", "glootnu")


# ----------------------------------------------------------------------------- Gloot matching

def lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower()).replace("0", "o")     # gl00tgirl -> glootgirl


def word_match(t: str) -> str | None:
    """'yes' = clearly Gloot, 'maybe' = 2 letters off glootgirl/glootnu, None = no."""
    n = norm(t)
    if len(n) < 4:
        return None
    if "gloot" in n:
        return "yes"
    if len(n) >= 6:
        d = min(lev(n, x) for x in TARGETS)
        if d <= 1:
            return "yes"
        if d == 2:
            return "maybe"
    return None


def gloot_check(post: dict) -> dict:
    """-> {"gloot": "yes"|"maybe"|None, "tagged": bool, "hits": [why]} from caption + tags."""
    hits, best, tagged = [], None, False

    def note(kind, word, at):
        nonlocal best, tagged
        m = word_match(word)
        if not m:
            return
        hits.append(f"{kind}:{word}{'' if m == 'yes' else ' (possible misspelt tag)'}")
        if m == "yes":
            best = "yes"
            tagged = tagged or at
        elif best is None:
            best = "maybe"

    for u in post["usertags"]:
        note("photo tag", u, True)
    for u in post["coauthors"]:
        note("collab", u, True)
    for u in post["sponsors"]:
        note("paid partnership", u, True)
    cap = post["caption"] or ""
    for m in re.finditer(r"@([\w.]+)", cap):
        note("caption @", m.group(1), True)
    for m in re.finditer(r"#(\w+)", cap):
        note("hashtag", m.group(1), False)
    words = re.sub(r"[@#][\w.]+", " ", cap)
    for w in re.findall(r"[A-Za-z][\w.]*", words):
        note("caption", w, False)
    # "gloot girl" written as two words
    if re.search(r"\bgl[o0]{1,3}t\s+girl", cap, re.I):
        note("caption", "glootgirl", False)
    return {"gloot": best, "tagged": tagged, "hits": hits}


# ----------------------------------------------------------------------------- "checked up to" watermark
# The user 19 Nov: per creator (creator_id) we keep the time up to which her posts are fully checked. Next runs only
# look at posts AFTER that time (and on/after her delivery date, SA date). Rules:
#  - the watermark only moves past posts that are fully handled (counted / rejected / excluded / before delivery);
#    a PENDING (or failed) post stops it, so that post is seen again next time
#  - posted time decides, never grid order (pinned posts can sit at the top of the grid at any age)
#  - if all of the latest-N non-pinned posts are newer than the watermark (she may have posted more than N since),
#    the creator is FLAGGED and the watermark is kept, so nothing older is ever skipped silently
#  - no watermark yet = the old behaviour (latest N posts after delivery)

def _sa_date(t: dt.datetime) -> dt.date:
    return t.astimezone(SAST).date()


def to_consider(posts: list[dict], prev: dt.datetime | None, delivered: dt.date) -> list[dict]:
    """Posts worth looking at: on/after the delivery date (SA) and newer than the watermark."""
    return [x for x in posts if _sa_date(x["posted"]) >= delivered and (prev is None or x["posted"] > prev)]


def gap_flag(posts: list[dict], prev: dt.datetime | None, delivered: dt.date, latest: int) -> str | None:
    """'more than N new posts' when the window is full and even its oldest non-pinned post is newer than the
    watermark (and on/after delivery; otherwise the unseen gap is all before delivery and doesn't matter)."""
    if prev is None or len(posts) < latest:
        return None
    own = [x for x in posts if not x.get("pinned")]
    if not own:
        return None
    oldest = min(x["posted"] for x in own)
    if oldest > prev and _sa_date(oldest) >= delivered:
        return (f"more than {latest} new posts since last check ({sc.fmt_ist(prev.astimezone(IST))}) - "
                f"older ones not seen; watermark kept (re-run with --latest 24 --only <handle>)")
    return None


def advance_upto(posts: list[dict], decision_of, prev: dt.datetime | None, delivered: dt.date,
                 flagged: bool) -> dt.datetime | None:
    """New watermark: the posted time of the newest post such that every post above the old watermark up to it
    is handled. decision_of(code) -> decision or None. Never moves backwards; flagged -> unchanged."""
    if flagged:
        return prev
    upto = prev
    for x in sorted((x for x in posts if prev is None or x["posted"] > prev), key=lambda x: x["posted"]):
        if _sa_date(x["posted"]) < delivered or decision_of(x["code"]) in HANDLED:
            upto = x["posted"]
        else:
            break                                       # pending / not processed: stop here, re-seen next run
    return upto


# ----------------------------------------------------------------------------- Instagram data

def _walk(o, out):
    if isinstance(o, dict):
        if o.get("code") and o.get("taken_at") and isinstance(o.get("user"), dict):
            out.append(o)
        for v in o.values():
            _walk(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk(v, out)


def kind_of(o: dict) -> str:
    if o.get("media_type") == 8 or o.get("product_type") == "carousel_container":
        return "carousel"
    if o.get("product_type") == "clips":
        return "reel"
    if o.get("media_type") == 2:
        return "video"
    return "photo"


def _media(o: dict) -> list[tuple]:
    """Original file(s): every slide of a carousel, else the post itself."""
    parts = o.get("carousel_media") or [o]
    out = []
    for p in parts:
        url, ext = sc.media_url(p)
        if url:
            out.append((url, ext))
    return out


def grid_posts(blobs: list, handle: str) -> list[dict]:
    """The creator's own profile-grid posts, newest first (ads/suggested posts excluded)."""
    raw = []
    for b in blobs:
        _walk(b, raw)
    by = {}
    for o in raw:
        if (o["user"].get("username") or "").lower() != handle or o.get("product_type") == "ad":
            continue
        cur = by.get(o["code"])      # note: is_in_profile_grid is False even for grid posts - don't filter on it
        if cur is None or len(o) > len(cur):          # keep the richest copy
            by[o["code"]] = o
    posts = []
    for code, o in by.items():
        cap = o.get("caption")
        cap = (cap or {}).get("text") if isinstance(cap, dict) else (cap or "")
        tags = [((t or {}).get("user") or {}).get("username") for t in ((o.get("usertags") or {}).get("in") or [])]
        for c in o.get("carousel_media") or []:
            tags += [((t or {}).get("user") or {}).get("username") for t in ((c.get("usertags") or {}).get("in") or [])]
        posts.append({
            "code": code,
            "posted": dt.datetime.fromtimestamp(int(o["taken_at"]), dt.timezone.utc),
            "kind": kind_of(o),
            "pinned": bool(o.get("timeline_pinned_user_ids")),
            "caption": cap or "",
            "usertags": sorted({t for t in tags if t}),
            "coauthors": sorted({(c or {}).get("username") for c in o.get("coauthor_producers") or [] if (c or {}).get("username")}),
            "sponsors": sorted({((s or {}).get("sponsor") or {}).get("username") for s in o.get("sponsor_tags") or []
                                if ((s or {}).get("sponsor") or {}).get("username")}),
            "paid": bool(o.get("is_paid_partnership")),
            "likes": o.get("like_count"),
            "comments": o.get("comment_count"),
            "media": _media(o),
        })
    posts.sort(key=lambda p: p["posted"], reverse=True)
    return posts


def post_url(code: str) -> str:
    return f"https://www.instagram.com/p/{code}/"


def load_profile(page: Page, col: sc.Collector, handle: str) -> list[dict]:
    col.blobs.clear()
    page.goto(f"https://www.instagram.com/{handle}/", wait_until="domcontentloaded")
    page.wait_for_timeout(3000)       # fixed 3s (the user 16 Nov; was 4s - data arrives in ~1.6s)
    if "accounts/login" in page.url:
        raise co.StopRun("Instagram session expired - run ig_login.py")
    col.add_page_scripts(page)
    posts = grid_posts(col.blobs, handle)
    if not posts:
        page.wait_for_timeout(3000)
        col.add_page_scripts(page)
        posts = grid_posts(col.blobs, handle)
    if not posts:
        txt = page.locator("body").inner_text()[:2000].lower()
        if "this account is private" in txt:
            raise co.Flag("private account")
        if "isn't available" in txt or "not available" in txt:
            raise co.Flag("profile not available")
        if re.search(r"\b0\s+posts\b", txt):
            return []
        raise co.Flag("profile opened but no post data was found")
    # The user 28 Nov: the profile page hands over only its first ~12 posts; when more are asked for (--latest 24),
    # scroll so Instagram loads the next pages (before: --latest 24 still gave 12 and the gap check went quiet)
    tries = 0
    while len(posts) < LATEST and tries < 6:
        before = len(posts)
        page.mouse.wheel(0, 6000)
        page.wait_for_timeout(2000)
        col.add_page_scripts(page)
        posts = grid_posts(col.blobs, handle)
        tries = tries + 1 if len(posts) == before else 0
        if len(posts) == before and tries >= 2:
            break
    return posts[:LATEST]


POST_CARD_JS = r"""
() => {
  const a = document.querySelector('article') || document.querySelector('main');
  if (!a) return {rect: null, ready: false};
  const r = a.getBoundingClientRect();
  const media = [...a.querySelectorAll('video, img')].filter(m => m.getBoundingClientRect().height > 200);
  const ready = media.some(m => m.tagName === 'IMG' ? m.complete && m.naturalWidth > 0 : m.readyState >= 2);
  return {rect: {x: Math.max(r.x, 0), y: Math.max(r.y, 0), width: r.width, height: Math.min(r.height, window.innerHeight)}, ready};
}
"""


def shoot_post(page: Page, code: str, out: pathlib.Path):
    page.goto(post_url(code), wait_until="domcontentloaded")
    info = None
    for _ in range(20):
        page.wait_for_timeout(400)
        info = page.evaluate(POST_CARD_JS)
        if info["ready"]:
            break
    if code not in page.url:
        raise co.Flag(f"could not open post {code} (now on {page.url})")
    out.parent.mkdir(parents=True, exist_ok=True)
    clip = (info or {}).get("rect")
    page.screenshot(path=str(out), clip=clip) if clip and clip["width"] > 100 else page.screenshot(path=str(out))


def save_originals(ctx, post: dict, base: pathlib.Path) -> list[str]:
    files = []
    many = len(post["media"]) > 1
    for i, (url, ext) in enumerate(post["media"], 1):
        # keep a real suffix on the path: save_original() swaps it for .mp4/.jpg, and handles
        # with dots (_iiam.kay.x) would otherwise lose part of the name
        target = base.with_name(base.stem + (f"_{i}" if many else "") + ".png")
        got = sc.save_original(ctx, {"url": url, "ext": ext}, target)
        if got:
            files.append(got)
    return files


def frame_strip(files: list[str], out: pathlib.Path) -> str | None:
    """One frame every 2s from each video (and each photo) tiled into a single image, so a
    product shown mid-reel is visible at a glance. Needs ffmpeg + Pillow; skipped if missing."""
    import shutil, subprocess, tempfile
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    ff = shutil.which("ffmpeg")
    thumbs = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, f in enumerate(files):
            if f.endswith(".mp4") and ff:
                subprocess.run([ff, "-loglevel", "error", "-i", f, "-vf", "fps=1/2,scale=200:-2,format=yuvj420p",
                                f"{tmp}/{k:02d}_%03d.jpg"], timeout=180)
            elif f.endswith(".jpg"):
                im = Image.open(f).convert("RGB")
                im.thumbnail((200, 356))
                im.save(f"{tmp}/{k:02d}_000.jpg")
        names = sorted(pathlib.Path(tmp).glob("*.jpg"))[:60]
        if not names:
            return None
        cols, w, h = 10, 200, 356
        sheet = Image.new("RGB", (cols * w, ((len(names) + cols - 1) // cols) * h), "white")
        d = ImageDraw.Draw(sheet)
        for i, n in enumerate(names):
            im = Image.open(n)
            im.thumbnail((w, h))
            x, y = (i % cols) * w, (i // cols) * h
            sheet.paste(im, (x, y))
            k, t = n.stem.split("_")
            d.rectangle([x, y, x + 64, y + 16], fill="black")
            d.text((x + 3, y + 2), f"#{int(k) + 1} {int(t) * 2 - 2 if int(t) else 0}s", fill="yellow")
        out.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out, quality=82)
    return str(out)


# ----------------------------------------------------------------------------- sheet

class PostTab:
    """The "Creator posts" tab, kept LOCALLY in data/posts_tab.csv (local_tab.py; row N = Sheet1 row N).
    The user 16 Nov: trackers write locally only; the online tab is written only by tools/registry/publish_sheet.py,
    when he says so. This class never writes the sheet (main is only kept for the call signature)."""
    def __init__(self, main: co.GoogleSheet, dry: bool):
        self.dry = dry
        self.values, _ = local_tab.load(POST_TAB, POST_HEAD)
        if not self.values:
            self.values = [list(POST_HEAD)]
        self.updates = []

    def row(self, r: int) -> list[str]:
        return [str(x) for x in self.values[r - 1]] if len(self.values) >= r else []

    def set(self, r: int, c: int, value):
        import gspread.utils as gu
        self.updates.append({"range": gu.rowcol_to_a1(r, c), "values": [[value]]})
        while len(self.values) < r:
            self.values.append([])
        while len(self.values[r - 1]) < c:
            self.values[r - 1].append("")
        self.values[r - 1][c - 1] = value

    def cells(self, r: int) -> list[str]:
        return [x for x in self.row(r)[POST_FIRST - 1:] if str(x).strip()]

    def save(self):
        if not self.dry and self.updates:
            local_tab.save(POST_TAB, self.values)        # local file only: never the online sheet


def post_label(rec: dict, tagged: bool | None = None) -> str:
    t = rec["tagged"] if tagged is None else tagged
    return (f"{sc.fmt_ist(dt.datetime.fromisoformat(rec['posted']))} | {rec['code']} | {rec['kind']} | "
            f"{'tagged' if t else 'not tagged'}{' | not counted' if rec.get('excluded') else ''}")


def parse_post_cells(cells: list[str]) -> list[dict]:
    out = []
    for c in cells:
        m = POST_CELL_RE.search(co.label_from_cell(c) or c)
        if m:
            out.append({"posted": sc.parse_ist(m.group(1)), "code": m.group(2), "kind": m.group(3), "tag": m.group(4),
                        "counted": not m.group(5)})
    return out


def set_counted(args):
    """--exclude / --include: keep the post in the sheet and gallery, but leave it out of
    (or put it back into) every count. The cell gets / loses the label '| not counted'."""
    seen = sc.load_json(SEEN, {})
    tab = PostTab(co.GoogleSheet(json.loads(co.CONFIG.read_text())), False)
    for codes, excl in ((args.exclude or [], True), (args.include or [], False)):
        for code in codes:
            rec = seen.get(code)
            if not rec or rec.get("decision") != "gloot":
                print(f"? {code} is not a counted Gloot post")
                continue
            rec["excluded"] = excl
            cells = tab.row(rec["row"])
            for c in range(POST_FIRST - 1, len(cells)):
                if code in str(cells[c]):
                    tab.set(rec["row"], c + 1, co.hyperlink(post_url(code), post_label(rec)))
                    break
            print(("- not counted: " if excl else "+ counted again: ") + f"@{rec['handle']} {code}")
    recount(tab, seen)
    tab.save()
    sc.save_json(SEEN, seen)


def add_post(tab: PostTab, rec: dict, store, tagged: bool | None = None):
    row = rec["row"]
    cells = tab.cells(row)
    if any(rec["code"] in c for c in cells):
        return
    for f in [rec.get("shot")] + list(rec.get("orig") or []):
        if f:
            store(pathlib.Path(f), rec["handle"])            # backup copy in Drive
    tab.set(row, POST_FIRST + len(cells), co.hyperlink(post_url(rec["code"]), post_label(rec, tagged)))


def recount(tab: PostTab, seen: dict):
    likes = {}
    for r in seen.values():
        if r.get("decision") == "gloot":
            likes[r["code"]] = r.get("likes") or 0
    for r in range(2, len(tab.values) + 1):
        cells = parse_post_cells(tab.cells(r))
        if not cells and len(tab.row(r)) < P_COUNT:
            continue
        ps = [p for p in cells if p["counted"]]          # "not counted" posts stay visible, never counted
        tagged = sum(p["tag"] == "tagged" for p in ps)
        video = sum(p["kind"] in ("reel", "video") for p in ps)
        for c, v in ((P_COUNT, len(ps)), (P_TAGGED, tagged), (P_UNTAGGED, len(ps) - tagged), (P_VIDEO, video),
                     (P_PHOTO, len(ps) - video), (P_LIKES, sum(likes.get(p["code"], 0) for p in ps)),
                     (P_LAST, sc.fmt_ist(max(p["posted"] for p in ps)) if ps else "")):
            tab.set(r, c, v)


# ----------------------------------------------------------------------------- run

def run(args):
    now = dt.datetime.now(SAST)
    cfg = json.loads(co.CONFIG.read_text())
    main = co.GoogleSheet(cfg)
    tab = PostTab(main, args.dry_run)
    seen, review = sc.load_json(SEEN, {}), sc.load_json(REVIEW, {})
    drive = sc.Drive() if (not args.dry_run and sc.DRIVE_TOKEN.exists()) else None

    # Drive uploads on ONE background thread (the user 16 Nov speed-up): a Gloot post's files start uploading
    # while the browser moves on; store() returns the link (waiting if needed); every upload ends before saving.
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=1) if drive else None
    jobs = {}

    def prefetch(path, sub: str):
        if pool and path:
            key = (str(pathlib.Path(path).resolve()), sub)
            if key not in jobs:
                jobs[key] = pool.submit(drive.upload, pathlib.Path(path), sub)

    def store(path: pathlib.Path, sub: str) -> str:
        if not drive:
            return path.resolve().as_uri()
        prefetch(path, sub)
        return jobs[(str(pathlib.Path(path).resolve()), sub)].result()

    creators = {}
    for r in main.rows:
        row, h = r["row"], co.handle_from_ig(r["ig_url"])
        if not h:
            continue
        prof = co.hyperlink(r["profile_url"], r.get("name") or "Open in Saral") if r["profile_url"] else ""
        ig = co.hyperlink(r["ig_url"], "@" + h)
        cur = tab.row(row)
        if not cur or cur[0] != prof:
            tab.set(row, 1, prof)
        if len(cur) < 2 or cur[1] != ig:
            tab.set(row, 2, ig)
        d = sc.parse_delivery(r.get("delivered_at", ""), now) if r["status"] == "Delivered" else None
        if d:
            tab.set(row, P_DELIV, "'" + sc.fmt_sa(d))
            creators[h] = (row, d, r.get("creator_id") or "")
    if args.only:
        only = {h.lstrip("@").lower() for h in args.only}
        creators = {h: v for h, v in creators.items() if h in only}
    print(f"Checking latest {LATEST} posts of {len(creators)} delivered creator(s)")

    new, flags, skipped = [], [], []
    upto_all = sc.load_json(UPTO, {})
    skipped_rec = sc.load_json(SKIPPED, {})
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=not args.headed)
        ctx = browser.new_context(storage_state=str(sc.IG_SESSION), viewport={"width": 1400, "height": 900},
                                  timezone_id="Asia/Kolkata")
        page = ctx.new_page()
        page.goto("https://www.instagram.com/")
        page.wait_for_timeout(2000)
        if "accounts/login" in page.url:
            raise co.StopRun("Instagram session expired - run ig_login.py")
        col = sc.Collector(page)

        for h, (row, delivered, cid) in creators.items():
            known = {c["code"] for c in parse_post_cells(tab.cells(row))}
            wm = upto_all.get(cid) if cid else None
            prev = dt.datetime.fromisoformat(wm["upto"]) if wm and wm.get("upto") else None
            dday = delivered.astimezone(SAST).date()
            try:
                posts = load_profile(page, col, h)
                # posted on the delivery DATE or later, in SA time like the delivery date (the user 16 Nov;
                # before this it compared exact times, so a post earlier on the delivery day was skipped)
                # and newer than her "checked up to" watermark (the user 19 Nov)
                after = to_consider(posts, prev, dday)
                # fewer loaded than asked (Instagram stopped giving more) -> judge the gap on what DID load
                gap = gap_flag(posts, prev, dday, LATEST if len(posts) >= LATEST or len(posts) < 12 else len(posts))
                if gap:
                    flags.append(f"@{h} ({cid}): {gap}")
                    print(f"  FLAG @{h}: {gap}")
                todo = [x for x in after if x["code"] not in known
                        and seen.get(x["code"], {}).get("decision") not in ("gloot", "not_gloot", "pending")]
                print(f"  @{h}: {len(posts)} checked, {len(after)} after delivery"
                      f"{' and watermark' if prev else ''}, {len(todo)} new")
                for x in posts:                       # keep likes fresh on counted posts
                    if seen.get(x["code"], {}).get("decision") == "gloot":
                        seen[x["code"]]["likes"], seen[x["code"]]["comments"] = x["likes"], x["comments"]
                for x in todo:
                    g = gloot_check(x)
                    base = sc.PROOF_DIR / h / f"{h}_{x['posted'].astimezone(IST):%Y-%m-%d_%I%M%p}_{x['code']}_post.png"
                    if args.tagged_only and g["gloot"] != "yes":
                        # TEMPORARY (the user 24 Nov, BFCM): no Gloot in the post's data -> skipped, nothing downloaded,
                        # NOT recorded (no seen/review entry), so the watermark stops here and a full run sees it later
                        skipped.append(f"@{h} {x['code']}")
                        skipped_rec.setdefault(x["code"], {
                            "handle": h, "creator_id": cid, "posted": x["posted"].isoformat(), "kind": x["kind"],
                            "url": post_url(x["code"]), "caption": (x["caption"] or "")[:300],
                            "skipped_at": dt.datetime.now(IST).isoformat(timespec="seconds")})
                        continue
                    if not args.tagged_only:
                        shoot_post(page, x["code"], base)
                    rec = {"handle": h, "row": row, "code": x["code"], "id": x["code"], "posted": x["posted"].isoformat(),
                           "kind": x["kind"], "pinned": x["pinned"], "tagged": g["tagged"], "hits": g["hits"],
                           "caption": x["caption"][:500], "likes": x["likes"], "comments": x["comments"],
                           "url": post_url(x["code"]), "shot": str(base), "orig": save_originals(ctx, x, base)}
                    if args.tagged_only:                    # no post page opened: proof = original / its first frame
                        rec["shot"] = (sc.proof_from_original(rec["orig"][0], base) if rec["orig"] else "")
                        rec["proof"] = "tagged-only: no screenshot; proof = original / its first frame"
                        if not rec["shot"]:
                            flags.append(f"@{h} {x['code']}: Gloot post but the original could not be downloaded - not recorded")
                            print(f"    FLAG {x['code']}: original not downloaded - not recorded (next run retries)")
                            continue
                    if g["gloot"] == "yes":
                        seen[x["code"]] = {"decision": "gloot", **rec}
                        new.append(rec)
                        if not args.dry_run:                # same files add_post uploads later, started now
                            for f in [rec["shot"]] + list(rec["orig"] or []):
                                prefetch(f, h)
                        print(f"    GLOOT {x['kind']} {x['code']} ({'tagged' if g['tagged'] else 'not tagged'}): {', '.join(g['hits'][:3])}")
                    else:
                        rec["frames"] = frame_strip(rec["orig"], base.with_name(base.stem + "_frames.jpg"))
                        seen[x["code"]] = {"decision": "pending", **rec}
                        review[x["code"]] = rec
                if cid:                                  # only after every post of hers was processed
                    dec = lambda c: "gloot" if c in known else (seen.get(c, {}).get("decision")
                                                                 or ("skipped_untagged" if c in skipped_rec else None))
                    nu = advance_upto(posts, dec, prev, dday, bool(gap))
                    if nu:
                        rec_wm = dict(wm or {})
                        rec_wm.update({"upto": nu.isoformat(), "handle": h,
                                       "last_checked": dt.datetime.now(IST).isoformat(timespec="seconds")})
                        if gap:
                            rec_wm["flag"] = gap
                        else:
                            rec_wm.pop("flag", None)
                        upto_all[cid] = rec_wm
                else:
                    print(f"  note @{h}: no Creator ID on Sheet1 row {row} - no watermark kept")
            except (co.Flag, PlaywrightTimeout) as e:
                flags.append(f"@{h}: {e}")
                print(f"  FLAG @{h}: {e}")
            tab.set(row, P_CHECKED, sc.fmt_ist(dt.datetime.now(IST)))
        ctx.storage_state(path=str(sc.IG_SESSION))
        browser.close()

    if not args.dry_run:
        for rec in new:
            add_post(tab, rec, store)
    if pool:
        for f in list(jobs.values()):
            f.result()                                   # every upload finished (raises if one failed)
        pool.shutdown(wait=True)
    recount(tab, seen)
    tab.save()
    if not args.dry_run:
        sc.save_json(SEEN, seen)
        sc.save_json(REVIEW, review)
        sc.save_json(SKIPPED, skipped_rec)               # before UPTO: the list is never behind the watermark
        sc.save_json(UPTO, upto_all)                     # after seen/review: never ahead of the decisions
    else:
        sc.save_json(HERE / "post_dry_run.json", {"gloot": new, "review": review})
    print(f"\nNew Gloot posts: {len(new)}  Waiting for review: {len(review)}")
    if args.tagged_only:
        print(f"Tagged-only: {len(skipped)} post(s) without Gloot in their data skipped "
              f"(listed in {SKIPPED.name} for a later full review; watermark moves past them)")
    for f in flags:
        print("FLAG", f)


def decide(args):
    seen, review = sc.load_json(SEEN, {}), sc.load_json(REVIEW, {})
    cfg = json.loads(co.CONFIG.read_text())
    tab = PostTab(co.GoogleSheet(cfg), False)
    drive = sc.Drive() if sc.DRIVE_TOKEN.exists() else None
    store = (lambda p, sub: drive.upload(p, sub)) if drive else (lambda p, sub: p.resolve().as_uri())
    for code in args.approve or []:
        rec = review.pop(code, None)
        if not rec:
            print(f"? {code} not in review queue")
            continue
        add_post(tab, rec, store)
        seen[code] = {**seen.get(code, {}), **rec, "decision": "gloot"}
        print(f"+ @{rec['handle']} {code}: counted ({'tagged' if rec['tagged'] else 'not tagged'})")
    for code in args.reject or []:
        rec = review.pop(code, None)
        if rec:
            import media_rules as mr       # no Gloot: local _rejected only (the user 15 Nov), no Drive upload
            moved = mr.move_rejected([rec.get("shot")] + list(rec.get("orig") or []))
            rec["shot"], rec["orig"] = (moved[0] if moved else rec.get("shot")), moved[1:]
        seen[code] = {**seen.get(code, {}), **(rec or {}), "decision": "not_gloot"}
        print(f"- not Gloot: {code}")
    recount(tab, seen)
    tab.save()
    sc.save_json(SEEN, seen)
    sc.save_json(REVIEW, review)


def refresh_weekly():
    """The Weekly report is a story-tracker tab: the post tracker no longer writes it (the user 16 Nov: trackers write
    locally only). It picks up the new post counts on the next story-tracker run / publish."""
    print("Weekly report: not written by the post tracker (local-only); it updates with the story tracker")


def _refresh_local(tool):
    """After a real run: rebuild the local data/ files + the app page (tools/learning/reply_queue/refresh_local.py).
    Never fails this tool's run."""
    try:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "learning" / "reply_queue"))
        import refresh_local
        refresh_local.after_run(tool)
    except Exception as e:
        print(f"LOCAL_REFRESH INCOMPLETE after {tool} | {str(e)[:160]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--approve", nargs="*")
    ap.add_argument("--reject", nargs="*")
    ap.add_argument("--exclude", nargs="*", help="keep these posts visible but don't count them")
    ap.add_argument("--include", nargs="*", help="count these posts again")
    ap.add_argument("--latest", type=int, default=None, help="how many newest grid posts to check (default 9; 12 with --tagged-only)")
    ap.add_argument("--tagged-only", action="store_true",
                    help="TEMPORARY (the user 24 Nov, BFCM): only posts with Gloot in their data; no post pages, no review queue")
    a = ap.parse_args()
    LATEST = a.latest or (12 if a.tagged_only else LATEST)
    if a.exclude is not None or a.include is not None:
        set_counted(a)
        refresh_weekly()
        sc.refresh_gallery()
        _refresh_local("posts")
    elif a.review:
        for code, rec in sc.load_json(REVIEW, {}).items():
            why = "; ".join(rec.get("hits") or []) or "no Gloot words"
            print(f"{code}  @{rec['handle']}  {sc.fmt_ist(dt.datetime.fromisoformat(rec['posted']))}  {rec['kind']}  [{why}]  {rec['shot']}")
    elif a.approve is not None or a.reject is not None:
        decide(a)
        refresh_weekly()
        sc.refresh_gallery()
        _refresh_local("posts")
    else:
        try:
            run(a)
        except co.StopRun as e:
            print("STOPPED:", e)
            sys.exit(2)
        if not a.dry_run:
            refresh_weekly()
            sc.refresh_gallery()
            _refresh_local("posts")
