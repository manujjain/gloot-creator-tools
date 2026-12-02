"""
Gloot story tracker.

For every creator whose order is Delivered (main tab) and who is inside the watch
window (delivery date, South Africa time, + WATCH_DAYS days), open their Instagram
stories, record each story that shows Gloot, and save a screenshot as proof.
Also checks @glootgirl's stories for reposts of those creators.

Sheet tabs it maintains (same row as the main tab):
  "Creator stories"   A Profile link | B IG link | C Delivered (SA) | D Watch until (SA) |
                      E Status | F Story count | G Tagged | H Not tagged |
                      I Last story (IST) | J Last checked (IST) | K.. one cell per story
  "Glootgirl reposts" A Profile link | B IG link | C Repost count | D Last repost (IST) |
                      E Last checked (IST) | F.. one cell per repost
  "Weekly report"     one row per Friday-Thursday week (IST)
Story cell: =HYPERLINK(<screenshot>, "05 Nov 2026, 2:15PM IST | <story id> | tagged")
A story id already in the row is never added again.

Is it Gloot?
  - story mentions @glootgirl  -> counted (tagged)
  - no mention                 -> goes to the review queue (review.json + screenshot);
    Claude/the user decide, then:  python story_check.py --approve ID [ID..] --reject ID [ID..]
  Decisions are remembered in seen.json so a story is never reviewed twice.

Browser actions on Instagram: click "View story", ArrowLeft/ArrowRight to move between
stories. Nothing else (no likes, replies, follows, DMs).

Usage:
  python tools/order_status/story_check.py --all-delivered   # STANDARD RUN (the user 18 Nov): every Delivered creator
  python tools/order_status/story_check.py            # only creators inside the 4-day watch window
  python tools/order_status/story_check.py --dry-run  # check, don't write tabs/seen/review/Drive. NOT write-free:
                                                      # saves screenshots/originals and overwrites ig_session.json
  python tools/order_status/story_check.py --all-delivered --tagged-only   # TEMPORARY (the user 24 Nov, BFCM week):
                                                      # untagged stories not screenshotted/downloaded/recorded,
                                                      # only counted as "untagged skipped"; drop the flag to undo
  python tools/order_status/story_check.py --inspect HANDLE   # dump story DOM (debug)
  python tools/order_status/story_check.py --review   # list pending untagged stories
  python tools/order_status/story_check.py --review-sheet CREATOR_ID   # one review sheet per creator (reviewer)
  python tools/order_status/story_check.py --approve ID.. [--reject ID..] [--not-counted ID..]
  python tools/order_status/story_check.py --unsure ID.. --note "why"  # stays pending for the user
  python tools/order_status/story_check.py --marker-done CREATOR_ID    # reviewer finished her ready marker
  python tools/order_status/story_check.py --apply-queued  # apply decisions queued while a run was going
  python tools/order_status/story_check.py --rebuild-grids [ID.. | all-pending]   # offline: rebuild video grids

Speed-ups (the user 18 Nov), quality unchanged:
  1. Originals of a creator's NEW stories download in parallel (DL_WORKERS threads, CDN only) while the screenshots
     are taken one by one; every download is waited for before her stories are recorded; a failed download is retried
     once, then tried once more through the browser, then the story is FLAGGED (never silently recorded without it).
     Instagram page actions stay strictly sequential.
  2. Collector -> reviewer pipeline: when a creator is done, a background thread builds a whole-video frame grid
     (1 frame/second + the last frame, every second covered) for each pending untagged video and writes
     review_ready/<creator_id>.json. A reviewer agent works through those markers while the run continues
     (tools/order_status/REVIEWER.md). Decisions made while the run is going are QUEUED and applied when it ends.
Completeness (18 Nov, no story may be missed): every live story id ends as recorded / already decided /
before delivery / FLAGGED with a reason (checked per creator), every watched creator ends as opened / no live
stories / FLAGGED, and the run writes story_run_report.json with all counts (ok=false if anything doesn't add up).

Data ownership (hard rule): knowledge/rules/data-ownership.md - write only this tool's own tab/columns, never
delete/sort/insert rows, never rename headers; creators are identified by Creator ID / email, never by handle.
After a real run the local data/ files and the app page are refreshed (refresh_local.py).
"""
import sys, re, os, json, math, time, argparse, pathlib, threading, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright, Page, TimeoutError as PlaywrightTimeout, Error as PlaywrightError

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_orders as co

HERE = co.HERE
IG_SESSION = HERE / "ig_session.json"
PROOF_DIR = HERE.parent.parent / "reports" / "story_proof"     # local copy of every screenshot
SEEN = HERE / "story_seen.json"       # story id -> {"decision": "gloot"|"not_gloot"|"pending", ...}
REVIEW = HERE / "story_review.json"   # pending untagged candidates
DRIVE_TOKEN = HERE / "drive_token.json"
DRIVE_ROOT = "Gloot Story Proof"

READY_DIR = HERE / "review_ready"     # per-creator ready markers + review grids/sheets (local only, gitignored)
RUN_LOCK = READY_DIR / "_collector_running.json"
QUEUE = READY_DIR / "_queued_decisions.jsonl"
DECIDE_LOCK = READY_DIR / "_decide.lock"
RUN_REPORT = HERE / "story_run_report.json"
ORDERS_CSV = HERE.parent.parent / "data" / "orders.csv"
DL_WORKERS = 4                        # parallel CDN downloads of originals (never Instagram page actions)
DONE_DECISIONS = ("gloot", "not_gloot", "pending", "gloot_not_counted", "removed")   # removed = the user took it out (29 Nov): never re-added, never shown

BRAND = "glootgirl"
WATCH_DAYS = 4
IST = co.IST
SAST = dt.timezone(dt.timedelta(hours=2))
STORY_TAB, REPOST_TAB, WEEK_TAB = "Creator stories", "Glootgirl reposts", "Weekly report"
STORY_HEAD = ["Profile link", "IG link", "Delivered (SA)", "Watch until (SA)", "Status",
              "Story count", "Tagged", "Not tagged", "Reshares", "Last story (IST)", "Last checked (IST)", "Stories ->"]
REPOST_HEAD = ["Profile link", "IG link", "Repost count", "Last repost (IST)", "Last checked (IST)", "Reposts ->"]
WEEK_HEAD = ["Week (Fri-Thu, IST)", "Stories live", "Tagged", "Not tagged", "Creators who posted (stories)", "Glootgirl reposts",
             "Reshares (not counted)", "Feed posts", "Feed posts tagged", "Reels/videos", "Creators who posted (feed)",
             "Creators who posted (total)"]
POST_TAB = "Creator posts"          # written by post_check.py; read here for the weekly report
STORY_FIRST, REPOST_FIRST = 12, 6       # 1-based column where story cells start
# Creator stories columns (1-based)
C_COUNT, C_TAGGED, C_UNTAGGED, C_RESHARES, C_LAST, C_CHECKED = 6, 7, 8, 9, 10, 11
ID_RE = re.compile(r"\b(\d{15,22})\b")
CELL_RE = re.compile(r"(\d{2} \w{3} \d{4}, \d{1,2}:\d{2}[AP]M) IST \| (\d{15,22})(?: \| (tagged|not tagged|reshare|not counted))?")


# ----------------------------------------------------------------------------- helpers

def fmt_ist(d: dt.datetime) -> str:
    d = d.astimezone(IST)
    return d.strftime("%d %b %Y, ") + d.strftime("%I:%M%p").lstrip("0") + " IST"


def parse_ist(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%d %b %Y, %I:%M%p").replace(tzinfo=IST)


def week_start(d: dt.datetime) -> dt.date:
    day = d.astimezone(IST).date()
    return day - dt.timedelta(days=(day.weekday() - 4) % 7)   # Friday = 4


def week_label(start: dt.date) -> str:
    end = start + dt.timedelta(days=6)
    return f"{start.day} {start:%b} - {end.day} {end:%b %Y}"


def parse_delivery(s: str, now: dt.datetime) -> dt.datetime | None:
    """'5 Nov, 10:48AM' (South Africa time, no year) -> aware datetime."""
    try:
        d = dt.datetime.strptime(s.strip(), "%d %b, %I:%M%p")
    except ValueError:
        return None
    d = d.replace(year=now.year, tzinfo=SAST)
    if d > now + dt.timedelta(days=1):
        d = d.replace(year=now.year - 1)
    return d


def fmt_sa(d: dt.datetime) -> str:
    return f"{d.day} {d:%b}, " + d.strftime("%I:%M%p").lstrip("0")


def load_json(p: pathlib.Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save_json(p: pathlib.Path, data):
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


# ----------------------------------------------------------------------------- Drive

class Drive:
    def __init__(self):
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        creds = Credentials.from_authorized_user_file(str(DRIVE_TOKEN))
        if not creds.valid and creds.refresh_token:
            from google.auth.transport.requests import Request
            creds.refresh(Request())
            DRIVE_TOKEN.write_text(creds.to_json(), encoding="utf-8")
        self.svc = build("drive", "v3", credentials=creds)
        self.folders = {}

    def folder(self, name: str, parent: str | None = None) -> str:
        key = (name, parent)
        if key in self.folders:
            return self.folders[key]
        q = f"name = '{name}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        if parent:
            q += f" and '{parent}' in parents"
        hit = self.svc.files().list(q=q, fields="files(id)").execute().get("files", [])
        if hit:
            fid = hit[0]["id"]
        else:
            meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
            if parent:
                meta["parents"] = [parent]
            fid = self.svc.files().create(body=meta, fields="id").execute()["id"]
        self.folders[key] = fid
        return fid

    def upload(self, path: pathlib.Path, subfolder: str) -> str:
        from googleapiclient.http import MediaFileUpload
        parent = self.folder(subfolder, self.folder(DRIVE_ROOT))
        hit = self.svc.files().list(q=f"name = '{path.name}' and '{parent}' in parents and trashed = false",
                                    fields="files(id, webViewLink)").execute().get("files", [])
        if hit:
            return hit[0]["webViewLink"]
        f = self.svc.files().create(body={"name": path.name, "parents": [parent]},
                                    media_body=MediaFileUpload(str(path), mimetype=MIME.get(path.suffix.lower(), "application/octet-stream")),
                                    fields="id, webViewLink").execute()
        return f["webViewLink"]


# ----------------------------------------------------------------------------- Instagram

MIME = {".png": "image/png", ".jpg": "image/jpeg", ".mp4": "video/mp4"}

STORY_URL = "https://www.instagram.com/stories/{h}/"
STORY_ID_RE = r"/stories/{h}/(\d+)"
VIEW_STORY = re.compile(r"^\s*View story\s*$", re.I)

# Visible story card (for the screenshot) and whether its photo/video has loaded.
CARD_JS = r"""
() => {
  const vh = window.innerHeight;
  const t = [...document.querySelectorAll('time[datetime]')].find(x => x.getBoundingClientRect().width > 0);
  let card = t;
  while (card && card.parentElement) {
    const r = card.getBoundingClientRect();
    if (r.height > vh * 0.8 && r.width < 700) break;
    card = card.parentElement;
  }
  const rect = card ? card.getBoundingClientRect() : null;
  const media = card ? [...card.querySelectorAll('video, img')].filter(m => m.getBoundingClientRect().height > vh * 0.4) : [];
  const ready = media.some(m => m.tagName === 'IMG' ? m.complete && m.naturalWidth > 0 : m.readyState >= 2);
  return {rect: rect ? {x: rect.x, y: rect.y, width: rect.width, height: rect.height} : null, ready};
}
"""


class Collector:
    """Keeps every JSON blob Instagram loads, so story data (ids, times, @mention stickers)
    is read from Instagram's own data instead of guessed from the page."""
    def __init__(self, page: Page):
        self.blobs = []
        page.on("response", self._on)

    def _on(self, r):
        ct = r.headers.get("content-type") or ""
        if "json" in ct or "graphql" in r.url:
            try:
                self.blobs.append(r.json())
            except Exception:
                pass

    def add_page_scripts(self, page: Page):
        for s in page.locator("script[type='application/json']").all():
            try:
                self.blobs.append(json.loads(s.inner_text()))
            except Exception:
                pass


def _walk(o, out):
    if isinstance(o, dict):
        if isinstance(o.get("items"), list) and isinstance(o.get("user"), dict) and o["user"].get("username"):
            out.append(o)
        for v in o.values():
            _walk(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk(v, out)


def mentions(item: dict) -> set[str]:
    out = {((m or {}).get("user") or {}).get("username") for m in item.get("reel_mentions") or []}
    for st in item.get("story_bloks_stickers") or []:
        out.add((((st or {}).get("bloks_sticker") or {}).get("sticker_data") or {}).get("ig_mention", {}).get("username"))
    return {m.lower() for m in out if m}


def reshare_kind(item: dict) -> str | None:
    """Is this story a reshare of someone else's content? (None = the creator's own story)
    - Instagram labels reshared stories (reshared_story_media_author) and shared posts (story_feed_media)
    - resharing @glootgirl's repost shows up as a @glootgirl mention sticker with Instagram's
      placeholder box: centred (0.5, 0.5) and half the screen (0.5 x 0.5). A mention the
      creator places herself has a real position."""
    a = (item.get("reshared_story_media_author") or {}).get("username")
    if a:
        return f"story of @{a.lower()}"
    if item.get("story_feed_media"):
        return "shared post"
    for st in item.get("story_bloks_stickers") or []:
        u = ((((st or {}).get("bloks_sticker") or {}).get("sticker_data") or {}).get("ig_mention") or {}).get("username")
        box = [st.get(k) for k in ("x", "y", "width", "height")]
        if (u or "").lower() == BRAND and all(isinstance(v, (int, float)) and abs(v - 0.5) < 0.01 for v in box):
            return f"story of @{BRAND}"
    return None


def media_url(item: dict) -> tuple:
    """Original file Instagram plays/shows: best video for video stories, largest image otherwise."""
    if item.get("media_type") == 2 and item.get("video_versions"):
        vv = item["video_versions"]
        best = max(range(len(vv)), key=lambda i: ((vv[i].get("width") or 0) * (vv[i].get("height") or 0), -i))
        return vv[best].get("url"), ".mp4"
    cands = (item.get("image_versions2") or {}).get("candidates") or []
    if cands:
        return max(cands, key=lambda c: (c.get("width") or 0) * (c.get("height") or 0)).get("url"), ".jpg"
    return None, ""


def link_urls(item: dict) -> list[str]:
    """Link stickers on the story (e.g. a glootnu.com link)."""
    out = []
    for st in item.get("story_link_stickers") or []:
        lk = (st or {}).get("story_link") or {}
        u = lk.get("url") or lk.get("display_url")
        if u:
            out.append(str(u))
    return out


def gloot_hints(item: dict, limit: int = 5) -> list[str]:
    """Any text in Instagram's data for this story that contains 'gloot' (stickers, captions, links...).
    Used ONLY to sort the review sheet (likely-Gloot first); never to decide or reject anything."""
    found = []

    def walk(o):
        if len(found) >= limit:
            return
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and "gloot" in o.lower() and o[:80] not in found:
            found.append(o[:80])
    walk(item)
    return found


def hashtags(item: dict) -> list[str]:
    """#hashtag stickers on the story."""
    out = []
    for st in item.get("story_hashtags") or []:
        n = (((st or {}).get("hashtag") or {}).get("name") or "").strip().lower()
        if n:
            out.append(n)
    return out


def gloot_signal(it: dict) -> str:
    """The user 28 Nov: a Gloot tag that is not @glootgirl still counts as tagged: an @gloot... mention (e.g. @glootnu),
    a link sticker to a gloot site (glootnu.com), or a #gloot... hashtag sticker. '' = none. Plain 'gloot' text found
    elsewhere in the data (hints) is NOT a tag: such a story goes to review, never counted on its own."""
    m = sorted(x for x in it.get("mentions") or () if "gloot" in x and x != BRAND)
    if m:
        return "mention @" + m[0]
    if any("gloot" in (u or "").lower() for u in it.get("links") or []):
        return "gloot link sticker"
    h = [x for x in it.get("hashtags") or [] if "gloot" in x]
    if h:
        return "#" + h[0]
    return ""


def reel_items(blobs: list, handle: str) -> dict:
    """story id -> {id, posted (aware dt), mentions, video, reshare, url, ext} for @handle's live stories."""
    reels = []
    for b in blobs:
        _walk(b, reels)
    out = {}
    for reel in reels:
        if reel["user"]["username"].lower() != handle:
            continue
        for it in reel["items"]:
            if not isinstance(it, dict) or not it.get("taken_at"):
                continue
            sid = str(it.get("pk") or it.get("id") or "").split("_")[0]
            if not sid.isdigit():
                continue
            url, ext = media_url(it)
            out[sid] = {"id": sid, "posted": dt.datetime.fromtimestamp(int(it["taken_at"]), dt.timezone.utc),
                        "mentions": mentions(it), "video": it.get("media_type") == 2,
                        "reshare": reshare_kind(it), "url": url, "ext": ext,
                        "links": link_urls(it), "hints": gloot_hints(it), "hashtags": hashtags(it),
                        "alt": str(it.get("accessibility_caption") or "")[:400],   # Instagram's own image description (28 Nov test)
                        "feed_code": ((it.get("story_feed_media") or [{}])[0] or {}).get("media_code")}
    return dict(sorted(out.items(), key=lambda kv: kv[1]["posted"]))


def feed_owner(page: Page, col: Collector, code: str) -> str | None:
    """Who posted the reel/post that a story shares (story_feed_media only gives its code).
    Opens instagram.com/p/<code>/ and reads the owner from Instagram's data. Read-only."""
    col.blobs.clear()
    page.goto(f"https://www.instagram.com/p/{code}/", wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    col.add_page_scripts(page)
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("code") == code and isinstance(o.get("user"), dict) and o["user"].get("username"):
                found.append(o["user"]["username"].lower())
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for b in col.blobs:
        walk(b)
    return found[0] if found else None


def story_id(page: Page, handle: str) -> str | None:
    m = re.search(STORY_ID_RE.format(h=re.escape(handle)), page.url, re.I)
    return m.group(1) if m else None


def click_view_story(page: Page):
    btn = page.get_by_role("button", name=VIEW_STORY)
    n = btn.count()
    if n == 1:
        btn.click()
    elif n > 1:
        raise co.Flag(f"{n} 'View story' buttons on {page.url}")


def wait_until(page: Page, ok, max_ms: int, step: int = 100) -> bool:
    """Poll ok() and return as soon as it is true; max_ms is the old fixed wait, kept as the fallback
    (speed-up approved by the user 15 Nov: wait for the data, not a timer)."""
    waited = 0
    while waited < max_ms:
        if ok():
            return True
        page.wait_for_timeout(step)
        waited += step
    return ok()


def view_btn_ready(page: Page) -> bool:
    try:
        return page.get_by_role("button", name=VIEW_STORY).count() == 1
    except Exception:
        return False


class SessionLost(co.Flag):
    """Instagram showed a login wall / challenge: every creator after this one is flagged 'not checked'."""


LOGIN_RE = re.compile(r"/accounts/login|/challenge/|/accounts/suspended|/auth_platform/", re.I)
PROBLEM_TEXT = [("This account is private", "private account: stories not visible"),
                ("Sorry, this page isn't available", "page not available"),
                ("Profile isn't available", "profile not available")]


# Signals that @handle's own profile has loaded (Instagram's <title> is just "Instagram", so it is NOT used):
# her username in the page header, in the og:url / og:title meta tags, or in the profile JSON the page loads.
PROFILE_JS = r"""
(h) => {
  const meta = n => ((document.querySelector(`meta[property="${n}"]`) || {}).content || '');
  const header = [...document.querySelectorAll('header')].map(x => x.innerText || '').join(' ');
  const body = (document.body && document.body.innerText) || '';
  const html = document.documentElement.innerHTML.toLowerCase();
  const pw = document.querySelector('input[name="password"]');
  return {og_url: meta('og:url'), og_title: meta('og:title'), header: header.slice(0, 2000),
          json_user: html.includes('"username":"' + h + '"'), body: body.slice(0, 3000),
          login_form: !!(pw && pw.getBoundingClientRect().width > 0)};
}
"""


def profile_evidence(info: dict, handle: str) -> list[str]:
    """Which signals say the page is @handle's own profile."""
    h = handle.lower()
    out = []
    if re.search(r"(^|[^\w.])" + re.escape(h) + r"($|[^\w.])", (info.get("header") or "").lower()):
        out.append("username in page header")
    from urllib.parse import urlparse
    if urlparse(info.get("og_url") or "").path.strip("/").lower() == h:
        out.append("og:url")
    if f"@{h})" in (info.get("og_title") or "").lower() or f"@{h} " in (info.get("og_title") or "").lower():
        out.append("og:title")
    if info.get("json_user"):
        out.append("profile data")
    return out


def profile_problem(info: dict) -> str | None:
    body = info.get("body") or ""
    for text, why in PROBLEM_TEXT:
        if text.lower() in body.lower():
            return why
    return None


def latest_reel(blobs: list, handle: str):
    """latest_reel_media (unix time of her newest live story, 0 = none) from Instagram's profile data, or None."""
    found = []

    def walk(o):
        if isinstance(o, dict):
            if str(o.get("username") or "").lower() == handle and "latest_reel_media" in o:
                found.append(o.get("latest_reel_media") or 0)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for b in blobs:
        walk(b)
    return max(found) if found else None


def story_live(ts) -> bool:
    return bool(ts) and time.time() - int(ts) < 24 * 3600


def check_profile(page, handle: str, col=None) -> dict:
    """No story viewer: make sure we really are on @handle's own loaded, public profile before saying 'no live
    stories'. Login wall -> SessionLost; private / not available / other page / page not loaded -> co.Flag.
    Returns {"evidence": [...], "latest_reel": ts|None}."""
    if LOGIN_RE.search(page.url):
        raise SessionLost(f"Instagram login wall ({page.url})")
    from urllib.parse import urlparse
    path = urlparse(page.url).path.strip("/").lower()
    if path != handle.lower():
        raise co.Flag(f"no story viewer and not on her profile (now on {page.url})")
    state = {"info": {}}

    def look():
        try:
            state["info"] = page.evaluate(PROFILE_JS, handle.lower()) or {}
        except Exception:
            state["info"] = {}
        i = state["info"]
        return bool(i.get("login_form") or profile_problem(i) or profile_evidence(i, handle))
    wait_until(page, look, 4000, step=250)
    info = state["info"]
    if info.get("login_form") or LOGIN_RE.search(page.url):
        raise SessionLost(f"Instagram login wall on @{handle}'s profile")
    why = profile_problem(info)
    ev = profile_evidence(info, handle)
    if why is None and ev:
        wait_until(page, lambda: look() and profile_problem(state["info"]) is not None, 800)   # "private" renders late
        why = profile_problem(state["info"])
    if why:
        raise co.Flag(why)
    if not ev:
        raise co.Flag("profile page did not load (no sign of @" + handle + " in header, meta tags or profile data)")
    lr = None
    if col is not None:
        col.add_page_scripts(page)
        lr = latest_reel(col.blobs, handle.lower())
        if story_live(lr):
            raise co.Flag(f"her profile data shows a live story (latest {dt.datetime.fromtimestamp(int(lr), IST):%d %b %I:%M%p} IST) "
                          "but the story page sent none - recheck")
    return {"evidence": ev, "latest_reel": lr}


def load_reel(page: Page, col: Collector, handle: str) -> dict:
    """Open @handle's stories once and read the full list from Instagram's data.
    {} only after a VERIFIED check that she has no live stories; anything unclear raises co.Flag."""
    col.blobs.clear()
    page.goto(STORY_URL.format(h=handle), wait_until="domcontentloaded")
    # was a fixed 2.5s: now moves on once Instagram redirects (no stories) or shows "View story"
    wait_until(page, lambda: "/stories/" not in page.url or view_btn_ready(page), 2500)
    if "/stories/" not in page.url:
        check_profile(page, handle, col)               # login wall / private / not loaded -> Flag (never "no stories")
        return {}                                      # redirected to her loaded profile: no live stories
    col.add_page_scripts(page)
    click_view_story(page)
    # was a fixed 3s: now moves on once the story list is in Instagram's data AND has stopped
    # changing for 0.8s (so a list that arrives in parts is never cut short); 3s cap as before
    state = {"ids": None, "since": 0}

    def settled():
        ids = frozenset(reel_items(col.blobs, handle))
        if ids != state["ids"]:
            state["ids"], state["since"] = ids, 0
            return False
        state["since"] += 200
        return bool(ids) and state["since"] >= 800
    wait_until(page, settled, 3000, step=200)
    col.add_page_scripts(page)
    items = reel_items(col.blobs, handle)
    if not items:
        return no_items_check(page, col, handle)
    return items


def reel_present(blobs: list, handle: str) -> bool:
    """Instagram's data holds @handle's reel object (with an empty item list)."""
    reels = []
    for b in blobs:
        _walk(b, reels)
    return any(r["user"]["username"].lower() == handle.lower() for r in reels)


def no_items_check(page, col, handle: str) -> dict:
    """The story viewer opened but no story items came (seen 18 Nov: @danike.vandenberg, @simply_neo.m).
    'No live stories' only when verified: Instagram's own data has her reel with 0 items, or her loaded profile's
    data says her newest story is older than 24 h / none. Otherwise flag (private, unavailable, login, unclear)."""
    if reel_present(col.blobs, handle):
        return {}                                      # Instagram sent her reel with no items: verified empty
    col.blobs.clear()
    page.goto(f"https://www.instagram.com/{handle}/", wait_until="domcontentloaded")
    res = check_profile(page, handle, col)            # raises on login wall / private / not available / not loaded
    if res["latest_reel"] is None:
        wait_until(page, lambda: (col.add_page_scripts(page) or True) and latest_reel(col.blobs, handle) is not None,
                   2500, step=250)
        res["latest_reel"] = latest_reel(col.blobs, handle)
    lr = res["latest_reel"]
    if lr is not None and not story_live(lr):
        return {}                                      # verified on her profile: no story in the last 24 h
    raise co.Flag(f"@{handle}: story viewer opened but no story data, and her profile could not confirm 'no live "
                  f"stories' (latest_reel_media={lr}) - check manually")


def shoot(page: Page, handle: str, sid: str, out: pathlib.Path) -> bool:
    """Open one story by its id and save a screenshot of the story card.
    Returns True if the photo/video had loaded when the shot was taken, False if the poll gave up
    (the caller retries once and then FLAGS the story: a blank screenshot is never saved silently)."""
    page.goto(STORY_URL.format(h=handle) + sid + "/", wait_until="domcontentloaded")
    wait_until(page, lambda: view_btn_ready(page), 1500)   # was a fixed 1.5s; the ready-check below still guards the shot
    click_view_story(page)
    info = None
    for _ in range(20):
        if story_id(page, handle) == sid:
            info = page.evaluate(CARD_JS)
            if info["ready"]:
                break
        page.wait_for_timeout(400)
    if story_id(page, handle) != sid:
        raise co.Flag(f"could not open story {sid} of @{handle} (now on {page.url})")
    out.parent.mkdir(parents=True, exist_ok=True)
    clip = (info or {}).get("rect")
    page.screenshot(path=str(out), clip=clip) if clip else page.screenshot(path=str(out))
    return bool(info and info.get("ready"))


def shoot_checked(shoot_fn, sid: str, out: pathlib.Path) -> str | None:
    """Screenshot with one retry when the media never loaded. Returns None if fine, else the flag reason.
    Raises co.Flag / PlaywrightTimeout if the story can't be opened at all."""
    if shoot_fn(sid, out):
        return None
    if shoot_fn(sid, out):                       # retry once (reloads the story)
        return None
    return "screenshot: photo/video never loaded (retried once) - screenshot may be blank, check the original"


def save_original(ctx, it: dict, base: pathlib.Path):
    """Download the story's original photo/video next to its screenshot. Returns the path or None."""
    if not it.get("url"):
        return None
    out = base.with_suffix(it["ext"])
    if out.exists() and out.stat().st_size > 0:
        return str(out)
    try:
        r = ctx.request.get(it["url"], timeout=60000)
        body = r.body()
        if not r.ok or len(body) < 1000:
            return None
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        return str(out)
    except Exception:
        return None


# ----------------------------------------------------------------------------- parallel original downloads

def http_get(url: str, ua: str, timeout: int = 60) -> bytes:
    """Plain HTTP GET of a signed Instagram CDN URL (thread-safe; Playwright objects are NOT used from threads)."""
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": ua or "Mozilla/5.0", "Accept": "*/*",
                                               "Referer": "https://www.instagram.com/"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if getattr(r, "status", 200) != 200:
            raise IOError(f"HTTP {r.status}")
        return r.read()


class Downloader:
    """Downloads story originals on a small thread pool (CDN only). Each job tries twice; the result says which
    path was saved or why it failed. submitted/finished are counted so the run can prove none was dropped."""
    def __init__(self, fetch, workers: int = DL_WORKERS):
        self.fetch = fetch                      # url -> bytes (raises on failure)
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.lock = threading.Lock()
        self.submitted = self.finished = self.ok = self.failed = 0

    def _job(self, url: str, out: pathlib.Path) -> dict:
        err = None
        try:
            for attempt in (1, 2):              # first try + one retry
                try:
                    if out.exists() and out.stat().st_size > 0:
                        return {"path": str(out), "attempts": attempt, "error": None}
                    body = self.fetch(url)
                    if not body or len(body) < 1000:
                        raise IOError(f"file too small ({len(body or b'')} bytes)")
                    out.parent.mkdir(parents=True, exist_ok=True)
                    tmp = out.with_name(out.name + ".part")
                    tmp.write_bytes(body)
                    os.replace(tmp, out)        # never leaves a half-written original
                    return {"path": str(out), "attempts": attempt, "error": None}
                except Exception as e:
                    err = f"{type(e).__name__}: {str(e)[:120]}"
            return {"path": None, "attempts": 2, "error": err}
        finally:
            with self.lock:
                self.finished += 1

    def submit(self, it: dict, base: pathlib.Path):
        """Start downloading story `it` next to screenshot path `base`. None if Instagram gave no URL."""
        if not it.get("url"):
            return None
        with self.lock:
            self.submitted += 1
        return self.pool.submit(self._job, it["url"], base.with_suffix(it["ext"]))

    def close(self) -> dict:
        self.pool.shutdown(wait=True)
        return {"submitted": self.submitted, "finished": self.finished,
                "all_finished": self.submitted == self.finished}


def proof_from_original(orig: str, out: pathlib.Path) -> str:
    """--tagged-only (TEMPORARY, the user 24 Nov): no story viewer, so no screenshot. The proof image is the original
    itself (photo) or its first frame as PNG via ffmpeg (video, no drawtext). If ffmpeg fails, the original video."""
    import shutil, subprocess
    if pathlib.Path(orig).suffix.lower() != ".mp4":
        return orig
    if out.exists() and out.stat().st_size > 0:
        return str(out)
    ff = shutil.which("ffmpeg")
    if ff:
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([ff, "-y", "-v", "error", "-i", str(orig), "-frames:v", "1", str(out)],
                           check=True, timeout=60, capture_output=True)
            if out.exists() and out.stat().st_size > 0:
                return str(out)
        except Exception:
            pass
    return orig


# ----------------------------------------------------------------------------- one creator (testable core)

def creator_result(h, row, cid, outcome, reason=""):
    return {"handle": h, "row": row, "creator_id": cid, "outcome": outcome, "reason": reason, "live": 0,
            "recorded": [], "already": [], "before_delivery": [], "flagged": {}, "tagged_recs": [],
            "pending_ids": [], "untagged_skipped": [], "reconciled": True, "items": {}}


def check_one(h, row, cid, since, known, seen, review, *, load, shoot_fn, dl, fallback, log=print,
              tagged_only=False, proof_fn=proof_from_original) -> dict:
    """Check one creator. load() -> her live story items (raises co.Flag/timeout). shoot_fn(sid, path) -> media loaded?
    dl = Downloader. fallback(it, base) -> path|None (one more download through the browser, main thread).
    Every live story id ends in exactly one bucket: recorded / already (decided or in the tab) / before_delivery /
    flagged (with reason). Mutates seen + review exactly like the old loop did.
    tagged_only (TEMPORARY, the user 24 Nov, BFCM week): a new untagged story (no @glootgirl mention, decided from
    Instagram's story data before any screenshot/download) goes to the extra bucket untagged_skipped: no screenshot,
    no download, not written to seen/review, so a later normal run still finds it while it is live.
    A tagged story is NOT opened in the viewer either: its original is downloaded from the URL in the story data
    and the proof image is the original (photo) or its first frame (video) - proof_fn. No original = flagged and
    not recorded (picked up again on the next run)."""
    res = creator_result(h, row, cid, "opened")
    try:
        items = load()
    except SessionLost as e:
        res.update(outcome="flagged", reason=str(e), session_lost=True)
        return res
    except (co.Flag, PlaywrightTimeout, PlaywrightError) as e:
        res.update(outcome="flagged", reason=f"could not load her stories: {str(e)[:200]}")
        return res
    res["items"] = items
    res["live"] = len(items)
    if not items:
        res["outcome"] = "no_live_stories"
        return res
    todo = []
    for it in items.values():
        sid = it["id"]
        if sid in known or seen.get(sid, {}).get("decision") in DONE_DECISIONS:
            res["already"].append(sid)
        elif it["posted"] < since:              # only stories after delivery can be about the product
            res["before_delivery"].append(sid)
        elif tagged_only and BRAND not in it["mentions"] and not gloot_signal(it) and not it.get("hints"):
            # 28 Nov: skipped only when the story data has NO Gloot at all (no @glootgirl, no other Gloot tag, no 'gloot' text)
            res["untagged_skipped"].append(sid)
        else:
            todo.append(it)

    shots = {}
    for it in todo:
        kind = "reshare" if it["reshare"] else "own"
        shots[it["id"]] = PROOF_DIR / h / f"{h}_{it['posted'].astimezone(IST):%Y-%m-%d_%I%M%p}_{it['id']}_{kind}.png"
    futs = {it["id"]: dl.submit(it, shots[it["id"]]) for it in todo}     # downloads start BEFORE the screenshots

    shot_flag, fails_in_row = {}, 0
    for it in todo:                              # Instagram page actions: strictly one at a time
        sid = it["id"]
        if tagged_only:                          # no viewer, no screenshot: the original is the proof
            shot_flag[sid] = None
            continue
        if fails_in_row >= 2:
            res["flagged"][sid] = "not attempted: the 2 screenshots before it failed - recheck this creator"
            continue
        try:
            shot_flag[sid] = shoot_checked(shoot_fn, sid, shots[sid])
            fails_in_row = 0
        except (co.Flag, PlaywrightTimeout, PlaywrightError) as e:
            res["flagged"][sid] = f"screenshot failed: {str(e)[:160]}"
            fails_in_row += 1

    results = {sid: (f.result() if f else None) for sid, f in futs.items()}   # wait for EVERY download first
    for it in todo:
        sid = it["id"]
        if sid not in shot_flag:                 # no screenshot -> not recorded (retried on the next run)
            continue
        shot = shots[sid]
        r = results.get(sid)
        orig, reasons = (r or {}).get("path"), []
        if not it.get("url"):
            reasons.append("original: no photo/video URL in Instagram's data")
        elif not orig:
            orig = fallback(it, shot)            # third try, through the browser
            if not orig:
                reasons.append(f"original: download failed (2 tries + browser retry; {(r or {}).get('error')})")
        if tagged_only:
            if not orig:                         # no screenshot and no original = no proof: not recorded
                res["flagged"][sid] = "; ".join(reasons) + " (tagged-only: no proof, not recorded - next run retries)"
                continue
            shot = pathlib.Path(proof_fn(orig, shot))
        if shot_flag[sid]:
            reasons.append(shot_flag[sid])
        sig = gloot_signal(it)
        tagged = BRAND in it["mentions"] or bool(sig)
        rec = {"handle": h, "row": row, "creator_id": cid, "id": sid, "posted": it["posted"].isoformat(),
               "tagged": tagged, "mentions": sorted(it["mentions"]), "shot": str(shot), "orig": orig,
               "reshare": it["reshare"], "video": bool(it.get("video")), "links": it.get("links") or [],
               "hints": it.get("hints") or [], "hashtags": it.get("hashtags") or [], "alt": it.get("alt") or ""}
        if sig and BRAND not in it["mentions"]:
            rec["tagged_via"] = sig                  # counted through another Gloot tag (28 Nov)
        if tagged_only:
            rec["proof"] = "tagged-only: no screenshot; proof = original / its first frame"
        if reasons:
            rec["flags"] = reasons
            res["flagged"][sid] = "; ".join(reasons)
        else:
            res["recorded"].append(sid)
        if tagged:
            seen[sid] = {"decision": "gloot", **rec}
            res["tagged_recs"].append(rec)
        else:
            seen[sid] = {"decision": "pending", **rec}
            review[sid] = rec
            res["pending_ids"].append(sid)

    buckets = [set(res["recorded"]), set(res["already"]), set(res["before_delivery"]), set(res["flagged"]),
               set(res["untagged_skipped"])]
    union = set().union(*buckets)
    res["reconciled"] = sum(len(b) for b in buckets) == len(items) and union == set(items)
    log(f"  @{h}: live {len(items)} = new {len(res['recorded'])} + seen {len(res['already'])} + "
        f"before delivery {len(res['before_delivery'])} + flagged {len(res['flagged'])}"
        + (f" + untagged skipped {len(res['untagged_skipped'])}" if tagged_only else "")
        + ("" if res["reconciled"] else "   <<< RECONCILE FAIL: counts don't add up"))
    for sid, why in res["flagged"].items():
        log(f"    FLAG story {sid}: {why}")
    return res


# ----------------------------------------------------------------------------- whole-video frame grids

GRID_COLS, GRID_ROWS, TILE_W = 6, 5, 180


STORY_CLIP_MAX = 59.0                  # a shared reel in a story plays at most ~60 s


def probe_durations(video) -> tuple:
    """(picture-stream duration, whole-file duration) in seconds. They differ for still/photo stories with music:
    the picture stream (e.g. 1 fps, or one 0.45 s clip) ends before the sound, and the last picture stays on screen."""
    import shutil, subprocess
    fp = shutil.which("ffprobe")
    if not fp:
        return None, None
    try:
        out = subprocess.run([fp, "-v", "error", "-show_entries", "stream=codec_type,duration:format=duration",
                              "-of", "json", str(video)], capture_output=True, text=True, timeout=60).stdout
        info = json.loads(out or "{}")
    except Exception:
        return None, None
    fdur = info.get("format", {}).get("duration")
    vdur = next((s.get("duration") for s in info.get("streams") or [] if s.get("codec_type") == "video"), None)
    f = lambda x: float(x) if x not in (None, "N/A") else None
    return f(vdur), f(fdur)


def video_duration(video) -> float | None:
    return probe_durations(video)[1]


def build_grid(video, sid: str, base: pathlib.Path | None = None, reshare: str | None = None) -> dict:
    """1 frame per second of the WHOLE picture stream + a guaranteed last frame (END), tiled 6x5 per page
    (180 px wide tiles); longer videos get extra pages, so every second is covered. Never a single frame.
    Still/photo stories with music are covered whole too (their picture ends early and stays on screen).
    Returns {grid: [pages], frames: [(tile, label)], duration, video_duration, complete, error, note}."""
    import shutil, subprocess
    base = base or READY_DIR
    fdir, gdir = base / "frames" / sid, base / "grids"
    res = {"grid": [], "frames": [], "duration": None, "video_duration": None, "complete": False, "error": None,
           "note": None}
    ff = shutil.which("ffmpeg")
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        res["error"] = "Pillow missing"
        return res
    if not ff:
        res["error"] = "ffmpeg missing"
        return res
    if not video or not pathlib.Path(video).exists():
        res["error"] = "original video file missing"
        return res
    vdur, fdur = probe_durations(video)
    res["duration"], res["video_duration"] = fdur or vdur, vdur
    dur = vdur or fdur
    if fdir.exists():
        shutil.rmtree(fdir, ignore_errors=True)
    fdir.mkdir(parents=True, exist_ok=True)
    vf = f"scale={TILE_W}:-2,format=yuvj420p"
    end = fdir / "z_end.jpg"

    def ffrun(args, timeout=600):
        try:
            subprocess.run([ff, "-loglevel", "error", "-y"] + args, timeout=timeout, capture_output=True)
        except Exception:
            pass
    ffrun(["-i", str(video), "-vf", "fps=1," + vf, str(fdir / "f_%04d.jpg")])
    if not list(fdir.glob("f_*.jpg")):                 # very short picture stream: fps=1 can give 0 frames
        ffrun(["-i", str(video), "-frames:v", "1", "-vf", vf, str(fdir / "f_0001.jpg")])
    # END = the last picture that is shown: decode the last 3 s and keep the final frame; if that finds nothing
    # (seek past the picture stream's end), decode the whole video and keep its final frame
    ffrun(["-sseof", "-3", "-i", str(video), "-update", "1", "-vf", vf, str(end)], timeout=120)
    if not end.exists() or end.stat().st_size == 0:
        ffrun(["-i", str(video), "-update", "1", "-vf", vf, str(end)])
    frames = sorted(fdir.glob("f_*.jpg"))
    tiles = [(f, f"{int(f.stem[2:]) - 1}s") for f in frames]
    if end.exists() and end.stat().st_size > 0:
        tiles.append((end, "END"))
    res["frames"] = [(str(f), lab) for f, lab in tiles]
    has_end = bool(tiles) and tiles[-1][1] == "END"
    need = max(1, math.floor(dur + 0.05)) if dur else None
    res["complete"] = bool(dur and len(frames) >= need and has_end)
    if vdur and fdur and fdur - vdur > 0.5:
        res["note"] = f"still/short picture: video {vdur:.1f}s, sound {fdur:.1f}s (last picture stays on screen)"
    if not dur:
        res["error"] = "could not read the video's length"
    elif not res["complete"]:
        res["error"] = f"only {len(frames)} frames for {dur:.1f}s (end frame {'ok' if has_end else 'missing'})"
    if reshare == "shared post" and (fdur or 0) >= STORY_CLIP_MAX:
        res["complete"] = False                        # the story only holds the first ~60 s of the shared reel
        res["error"] = "story clip shorter than shared reel (story shows only ~60 s of it) - rest not seen"
    if not tiles:
        return res
    gdir.mkdir(parents=True, exist_ok=True)
    per = GRID_COLS * GRID_ROWS
    for p in range(0, len(tiles), per):
        chunk = tiles[p:p + per]
        ims = [Image.open(f) for f, _ in chunk]
        th = max(im.height for im in ims)
        rows = (len(chunk) + GRID_COLS - 1) // GRID_COLS
        sheet = Image.new("RGB", (GRID_COLS * (TILE_W + 4), rows * (th + 4)), "white")
        d = ImageDraw.Draw(sheet)
        for i, (im, (_, lab)) in enumerate(zip(ims, chunk)):
            x, y = (i % GRID_COLS) * (TILE_W + 4), (i // GRID_COLS) * (th + 4)
            sheet.paste(im, (x, y))
            d.rectangle([x, y, x + 46, y + 16], fill="black")
            d.text((x + 3, y + 2), lab, fill="yellow")
            im.close()
        out = gdir / f"{sid}_grid_{p // per + 1}.jpg"
        sheet.save(out, quality=85)
        res["grid"].append(str(out))
    return res


# ----------------------------------------------------------------------------- ready markers (collector -> reviewer)

def products_for(cid: str, fallback: str = "") -> str:
    """Her shipped products from data/orders.csv (by creator_id), else the Sheet1 Product name."""
    import csv
    try:
        with open(ORDERS_CSV, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if cid and r.get("creator_id") == cid:
                    return r.get("products") or fallback
    except OSError:
        pass
    return fallback


def is_video(rec: dict) -> bool:
    return bool(rec.get("video")) or str(rec.get("orig") or "").lower().endswith(".mp4")


def likely_reasons(rec: dict) -> list[str]:
    """Why a pending story might be Gloot. ONLY used to put it first on the sheet; never to decide/reject."""
    r = []
    ms = [m for m in rec.get("mentions") or [] if "gloot" in m.lower()]
    if ms:
        r.append("mentions " + ", ".join("@" + m for m in ms))
    if any("gloot" in (u or "").lower() for u in rec.get("links") or []):
        r.append("gloot link sticker")
    if rec.get("reshare") == "shared post":
        r.append("shared post")
    if rec.get("hints") and not ms:
        r.append("'gloot' in story data")
    return r


def sort_pending(recs: list[dict]) -> list[dict]:
    """Likely-Gloot first (more signals first), then by time. Keeps EVERY item."""
    return sorted(recs, key=lambda r: (0 if likely_reasons(r) else 1, -len(likely_reasons(r)), r.get("posted") or ""))


def marker_key(cid: str, row) -> str:
    return cid if cid else f"NOID_row{row}"


def her_pending(review: dict, cid: str, row) -> dict:
    return {sid: r for sid, r in review.items()
            if (cid and r.get("creator_id") == cid) or (not r.get("creator_id") and r.get("row") == row)}


def grid_fields(g: dict) -> dict:
    """The grid part of a marker item."""
    return {"grid": g.get("grid") or [], "frames": g.get("frames") or [], "grid_complete": g.get("complete"),
            "grid_error": g.get("error"), "grid_note": g.get("note"), "duration": g.get("duration")}


def grid_for(rec: dict, sid: str, ready_dir: pathlib.Path | None = None) -> dict:
    if not is_video(rec):
        return {"grid": [], "complete": None, "duration": None, "error": None}
    if not rec.get("orig"):
        return {"grid": [], "complete": False, "duration": None, "error": "original video missing"}
    return build_grid(rec["orig"], sid, ready_dir or READY_DIR, reshare=rec.get("reshare"))


def write_ready_marker(cid, h, row, recs: dict, products: str, ready_dir: pathlib.Path | None = None,
                       grid_fn=None) -> pathlib.Path | None:
    """Build whole-video grids for her pending untagged videos, then write review_ready/<creator_id>.json.
    recs = {sid: review record} (all her pending stories, old + new). Runs on the background grid thread."""
    ready_dir = ready_dir or READY_DIR
    if not recs:
        return None
    path = ready_dir / f"{marker_key(cid, row)}.json"
    old = load_json(path, {})
    prev = {it["id"]: it for it in old.get("items") or []}
    items = []
    for sid, rec in recs.items():
        g = {"grid": [], "complete": None, "duration": None, "error": None}
        p = prev.get(sid) or {}
        reuse = (is_video(rec) and p.get("grid_complete") and p.get("grid") and p.get("frames")
                 and p.get("orig") == rec.get("orig")
                 and all(pathlib.Path(x).exists() for x in p["grid"])
                 and all(pathlib.Path(f).exists() for f, _ in p["frames"]))
        if reuse:
            g = {"grid": p["grid"], "frames": p.get("frames"), "complete": True, "duration": p.get("duration"),
                 "error": None, "note": p.get("grid_note")}      # whole-video grid already built on an earlier run
        elif is_video(rec):
            g = grid_fn(rec.get("orig"), sid) if grid_fn and rec.get("orig") else grid_for(rec, sid, ready_dir)
        items.append(marker_item(sid, rec, g))
    marker = {"creator_id": cid, "handle": h, "row": row, "products": products, "status": "ready",
              "written_at": dt.datetime.now(IST).isoformat(timespec="seconds"),
              "pending_count": len(items), "items": sort_pending(items),
              "history": (old.get("history") or []) + ([{k: old.get(k) for k in ("status", "written_at", "done_at")}]
                                                       if old else [])}
    if not cid:
        marker["warning"] = "no Creator ID on her Sheet1 row - report to the user"
    ready_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(marker, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)                        # the reviewer never sees a half-written marker
    return path


def marker_item(sid: str, rec: dict, g: dict) -> dict:
    return {"id": sid, "posted": rec.get("posted"),
            "posted_ist": fmt_ist(dt.datetime.fromisoformat(rec["posted"])) if rec.get("posted") else "",
            "video": is_video(rec), "shot": rec.get("shot"), "orig": rec.get("orig"), **grid_fields(g),
            "mentions": rec.get("mentions") or [], "links": rec.get("links") or [], "hints": rec.get("hints") or [],
            "reshare": rec.get("reshare"), "flags": rec.get("flags") or [], "likely": likely_reasons(rec),
            "decision": "unsure -> the user" if rec.get("unsure") else None, "note": rec.get("note")}


FINAL_DECISIONS = ("gloot", "not_gloot", "gloot_not_counted", "removed")


def rebuild_grids(ids=None, ready_dir: pathlib.Path | None = None, review: dict | None = None) -> dict:
    """--rebuild-grids: rebuild the whole-video grids of pending video stories (given ids, or every pending one) from
    the saved originals and update every ready marker that lists them. Offline: no Instagram. Never decides anything."""
    ready_dir = ready_dir or READY_DIR
    review = load_json(REVIEW, {}) if review is None else review
    markers = {p: load_json(p, {}) for p in ready_dir.glob("*.json") if not p.name.startswith("_")} \
        if ready_dir.exists() else {}
    from_markers = {it["id"]: it for m in markers.values() for it in m.get("items") or []}
    want = [i for i in ids if i != "all-pending"] if ids else []
    targets = {}
    for sid in (want or list(review)):
        rec = review.get(sid) or from_markers.get(sid)
        if rec and is_video(rec):
            targets[sid] = rec
    results = {sid: grid_for(rec, sid, ready_dir) for sid, rec in targets.items()}
    for p, m in markers.items():
        hit = False
        for it in m.get("items") or []:
            if it["id"] in results:
                it.update(grid_fields(results[it["id"]]))
                hit = True
        if hit:
            tmp = p.with_name(p.name + ".part")
            tmp.write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
    reasons = {}
    for sid, g in results.items():
        if not g.get("complete"):
            key = re.sub(r"\d+(\.\d+)?", "N", str(g.get("error")))
            reasons.setdefault(key, []).append(sid)
    return {"videos": len(results), "complete": sum(bool(g.get("complete")) for g in results.values()),
            "incomplete": {k: v for k, v in reasons.items()}, "not_found": [i for i in want if i not in targets],
            "results": results}


def queued_actions(queue: pathlib.Path | None = None) -> dict:
    """story id -> the decision waiting in the queue (applied when the collector run ends)."""
    out = {}
    for e in queued_entries(queue):
        for k in DECISION_KEYS:
            for sid in e.get(k) or []:
                out[sid] = k
    return out


def open_ids(m: dict, review: dict, seen: dict) -> set:
    """Her stories still waiting for a final decision. The marker counts as well as story_review.json: during a
    run the review/seen files on disk are not saved yet, so the marker is the up-to-date list (18 Nov fix)."""
    ids = {it["id"] for it in m.get("items") or []} | set(her_pending(review, m.get("creator_id"), m.get("row")))
    return {s for s in ids if not (seen.get(s, {}).get("decision") in FINAL_DECISIONS and s not in review)}


# ----------------------------------------------------------------------------- review sheet (one per creator)

SHEET_COLS, SHEET_MAX_H, BAND_H = 7, 1700, 44


def build_review_sheet(key: str, ready_dir: pathlib.Path | None = None, review: dict | None = None,
                       seen: dict | None = None) -> dict:
    """ONE review sheet per creator (split into pages if too big): her products, then every pending story,
    likely-Gloot first; videos as their whole-video frames (>=180 px tiles), photos as the screenshot.
    Asserts that every pending id of hers is on it."""
    from PIL import Image, ImageDraw
    ready_dir = ready_dir or READY_DIR
    path = ready_dir / f"{key}.json"
    m = load_json(path, None)
    if not m:
        raise SystemExit(f"no ready marker {path}")
    review = load_json(REVIEW, {}) if review is None else review
    seen = load_json(SEEN, {}) if seen is None else seen
    want = open_ids(m, review, seen)
    queued = queued_actions()
    by_id = {it["id"]: it for it in m["items"]}
    for sid, rec in her_pending(review, m.get("creator_id"), m.get("row")).items():
        if sid not in by_id:                     # pending since the marker was written: add (grid built now)
            by_id[sid] = marker_item(sid, rec, grid_for(rec, sid, ready_dir))
    for sid in want:
        by_id[sid]["queued"] = queued.get(sid)   # decided but not applied yet: still shown, labelled
    items = sort_pending([it for sid, it in by_id.items() if sid in want])
    assert {it["id"] for it in items} == want and len(items) == len(want), "review sheet is missing a pending story"

    tile_h = int(TILE_W * 16 / 9)
    W = SHEET_COLS * (TILE_W + 4)
    pages, cur, y = [], None, 0

    def new_page(title):
        nonlocal cur, y
        cur = Image.new("RGB", (W, SHEET_MAX_H), "white")
        pages.append(cur)
        ImageDraw.Draw(cur).text((4, 4), title, fill="black")
        y = 24

    def fit(im):
        im = im.convert("RGB")
        im.thumbnail((TILE_W, tile_h))
        return im
    head = f"@{m.get('handle')} {m.get('creator_id')} | shipped: {m.get('products') or '?'} | {len(items)} pending"
    new_page(head)
    for n, it in enumerate(items, 1):
        tiles = []
        if it.get("shot") and pathlib.Path(it["shot"]).exists():
            tiles.append((it["shot"], "SHOT"))
        if it.get("video"):
            tiles += [(f, lab) for f, lab in it.get("frames") or []]
        elif it.get("orig") and str(it["orig"]).lower().endswith(".jpg") and (it.get("flags") or not tiles):
            tiles.append((it["orig"], "ORIGINAL"))
        kind = f"VIDEO {it.get('duration') or 0:.0f}s" if it.get("video") else "PHOTO"
        line1 = f"#{n} {it['id']} {kind} {it.get('posted_ist') or it.get('posted') or ''}"
        bits = []
        if it.get("likely"):
            bits.append("likely: " + ", ".join(it["likely"]))
        if it.get("reshare"):
            bits.append("reshare: " + it["reshare"])
        if it.get("queued"):
            bits.append("QUEUED: " + it["queued"])
        if it.get("video") and not it.get("grid_complete"):
            bits.append("GRID INCOMPLETE: " + str(it.get("grid_error")) + " -> leave pending for the user")
        elif it.get("grid_note"):
            bits.append(it["grid_note"])
        if it.get("flags"):
            bits.append("FLAG: " + "; ".join(it["flags"]))
        rows = max(1, (len(tiles) + SHEET_COLS - 1) // SHEET_COLS)
        for r in range(rows):
            need = (BAND_H if r == 0 else 0) + tile_h + 4
            if y + need > SHEET_MAX_H:
                new_page(head + " (cont.)")
            if r == 0:
                d = ImageDraw.Draw(cur)
                d.rectangle([0, y, W, y + BAND_H - 4], fill="#222")
                d.text((4, y + 3), line1, fill="yellow")
                d.text((4, y + 21), " | ".join(bits)[:190], fill="white")
                y += BAND_H
            for c, (f, lab) in enumerate(tiles[r * SHEET_COLS:(r + 1) * SHEET_COLS]):
                x = c * (TILE_W + 4)
                try:
                    with Image.open(f) as im:
                        cur.paste(fit(im), (x, y))
                except Exception:
                    ImageDraw.Draw(cur).text((x + 4, y + 4), "missing", fill="red")
                d = ImageDraw.Draw(cur)
                d.rectangle([x, y, x + 52, y + 16], fill="black")
                d.text((x + 3, y + 2), f"#{n} {lab}", fill="yellow")
            y += tile_h + 4
        if not tiles:
            ImageDraw.Draw(cur).text((4, y - tile_h), "NO IMAGE SAVED - leave pending for the user", fill="red")
    out_dir = ready_dir / "sheets"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{key}_p*.jpg"):
        old.unlink()
    paths = []
    for i, pg in enumerate(pages, 1):
        last = pg.getbbox()
        pg = pg.crop((0, 0, W, min(SHEET_MAX_H, (last[3] if last else 100) + 8)))
        p = out_dir / f"{key}_p{i}.jpg"
        pg.save(p, quality=85)
        paths.append(str(p))
    m.update(items=items if not (set(by_id) - want) else items + [it for sid, it in by_id.items() if sid not in want],
             sheet=paths, sheet_ids=[it["id"] for it in items], sheet_built_at=dt.datetime.now(IST).isoformat(
                 timespec="seconds"), status="in_review" if m.get("status") == "ready" else m.get("status"))
    path.write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"pages": paths, "items": items, "marker": m}


# ----------------------------------------------------------------------------- run lock + decision queue

def pid_alive(pid: int) -> bool:
    if not pid:
        return False
    if os.name == "nt":                            # never os.kill(pid, 0) on Windows (that sends Ctrl+C)
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259                  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def collector_running(lock: pathlib.Path | None = None) -> bool:
    lock = lock or RUN_LOCK
    info = load_json(lock, None) if lock.exists() else None
    return bool(info and pid_alive(info.get("pid")))


class DecideMutex:
    """Only one process applies decisions at a time (reviewer + end of the collector run)."""
    def __init__(self, path: pathlib.Path | None = None, wait_s: int = 120, stale_s: int = 600):
        self.path, self.wait_s, self.stale_s = path or DECIDE_LOCK, wait_s, stale_s

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        while True:
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    stale = time.time() - self.path.stat().st_mtime > self.stale_s   # stale (crashed holder)
                except FileNotFoundError:
                    continue                                                       # just released: try again
                if stale:
                    self.path.unlink(missing_ok=True)
                    continue
                if time.time() - t0 > self.wait_s:
                    raise SystemExit("another decision command is running - try again")
                time.sleep(0.5)

    def __exit__(self, *a):
        self.path.unlink(missing_ok=True)


DECISION_KEYS = ("approve", "reject", "not_counted", "unsure")


def processing_path(queue: pathlib.Path | None = None) -> pathlib.Path:
    """Lines taken from the queue and being applied. Lines stay here until each one is applied, so a crash or a
    Drive timeout mid-apply never loses them (19 Nov fix: 22 of 126 queued decisions were left behind)."""
    return (queue or QUEUE).with_name("_queued_decisions.processing.jsonl")


class QueueLock(DecideMutex):
    """Short lock around one append to the queue and around taking the queue (no line lost between them)."""
    def __init__(self, queue: pathlib.Path | None = None, wait_s: int = 60):
        super().__init__((queue or QUEUE).with_name("_queue.lock"), wait_s, stale_s=30)


def _replace_retry(src: pathlib.Path, dst: pathlib.Path, tries: int = 50):
    """os.replace, retried: on Windows it fails while another process has the file open for a moment."""
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.1)


def _write_lines(path: pathlib.Path, lines: list[str]):
    """Atomically replace path with these lines (deleted when there are none left)."""
    if not lines:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(x.rstrip("\n") + "\n" for x in lines), encoding="utf-8")
    _replace_retry(tmp, path)


def _read_lines(path: pathlib.Path) -> list[str]:
    if not path.exists():
        return []
    return [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def queue_decisions(a, queue: pathlib.Path | None = None):
    queue = queue or QUEUE
    queue.parent.mkdir(parents=True, exist_ok=True)
    entry = {k: list(getattr(a, k, None) or []) for k in DECISION_KEYS}
    entry.update(note=getattr(a, "note", None), by_user=bool(getattr(a, "by_user", False)),
                 queued_at=dt.datetime.now(IST).isoformat(timespec="seconds"))
    with QueueLock(queue):
        with open(queue, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    return entry


def queued_entries(queue: pathlib.Path | None = None) -> list[dict]:
    """Every decision not applied yet: the lines being applied (processing file) first, then the queue."""
    queue = queue or QUEUE
    out = []
    for x in _read_lines(processing_path(queue)) + _read_lines(queue):
        try:
            out.append(json.loads(x))
        except ValueError:
            out.append({"_bad_line": x})
    return out


def take_queue(queue: pathlib.Path | None = None) -> list[str]:
    """Move every queued line into the processing file (under the queue lock, so a reviewer appending at the same
    moment either lands before the take or in a fresh queue file). Returns all lines waiting in processing."""
    queue = queue or QUEUE
    proc = processing_path(queue)
    with QueueLock(queue):
        new = _read_lines(queue)
        if new:
            _write_lines(proc, _read_lines(proc) + new)
            queue.unlink(missing_ok=True)
    return _read_lines(proc)


def still_to_apply(e: dict, seen: dict, review: dict) -> dict | None:
    """The part of a queued line that is not applied yet (None = all of it is already applied, skip it). Makes a
    re-apply after a crash harmless: no second sheet cell, no second Drive upload for a moved not-counted story."""
    final = {"approve": "gloot", "reject": "not_gloot", "not_counted": "gloot_not_counted"}
    out, left = dict(e), False
    for k in DECISION_KEYS:
        keep = []
        for sid in e.get(k) or []:
            if k == "unsure":
                r = review.get(sid) or {}
                done = bool(r.get("unsure")) and (not e.get("note") or r.get("note") == e.get("note"))
            else:
                done = sid not in review and (seen.get(sid) or {}).get("decision") == final[k]
            if done:
                print(f"  already applied ({k}): {sid}")
            else:
                keep.append(sid)
        out[k] = keep
        left = left or bool(keep)
    return out if left else None


def _touch_decide_lock():
    try:
        if DECIDE_LOCK.exists():
            os.utime(DECIDE_LOCK)                 # a long apply is not a stale (crashed) mutex
    except OSError:
        pass


def drain_queue(decide_fn=None, queue: pathlib.Path | None = None, state_fn=None) -> dict:
    """Apply EVERY queued decision exactly once (call inside DecideMutex). Takes the queue atomically, applies line by
    line (each line leaves the processing file only after it was applied), and loops until no line is left, so
    decisions queued while it applies are picked up too. On an error it stops: the unapplied lines stay queued.
    Returns {queued, applied, already_applied, left, error}; queued = applied + left."""
    import types
    queue = queue or QUEUE
    decide_fn = decide_fn or decide
    state_fn = state_fn or (lambda: (load_json(SEEN, {}), load_json(REVIEW, {})))
    proc = processing_path(queue)
    record = queue.with_name(f"_applied_{dt.datetime.now(IST):%Y%m%d_%H%M%S}.jsonl")   # kept as a record
    c = {"queued": 0, "applied": 0, "already_applied": 0, "left": 0, "error": None}
    try:
        while True:
            lines = take_queue(queue)
            if not lines:
                break
            for i, raw in enumerate(lines):
                e = json.loads(raw)
                seen, review = state_fn()
                todo = still_to_apply(e, seen, review)
                if todo is None:
                    print(f"Already applied, skipped: decisions queued at {e.get('queued_at')}")
                    c["already_applied"] += 1
                else:
                    print(f"Applying decisions queued at {e.get('queued_at')}")
                    decide_fn(types.SimpleNamespace(**{k: todo.get(k) or None for k in DECISION_KEYS},
                                                    note=e.get("note"), by_user=e.get("by_user")))
                c["applied"] += 1
                with open(record, "a", encoding="utf-8") as f:
                    f.write(json.dumps({**e, "applied_at": dt.datetime.now(IST).isoformat(timespec="seconds"),
                                        **({"already_applied": True} if todo is None else {})}) + "\n")
                _write_lines(proc, lines[i + 1:])  # this line is done: it leaves the processing file
                _touch_decide_lock()
    except Exception as ex:                       # never lose a line: everything not applied stays queued
        c["error"] = f"{type(ex).__name__}: {ex}"
        print(f"! queued decision failed: {c['error']}")
    c["left"] = len(queued_entries(queue))
    c["queued"] = c["applied"] + c["left"]
    if c["left"]:
        print(f"QUEUE NOT FULLY APPLIED: {c['left']} left - run --apply-queued")
    return c


def apply_queue(decide_fn=None, queue: pathlib.Path | None = None, state_fn=None) -> int:
    """Apply decisions queued while a collector run was going (call inside DecideMutex). Returns how many lines."""
    return drain_queue(decide_fn, queue, state_fn)["applied"]


def finish_queue(decide_fn=None, queue: pathlib.Path | None = None, state_fn=None) -> dict:
    """drain_queue under DecideMutex; never raises (a failure is returned in the counts)."""
    try:
        with DecideMutex():
            return drain_queue(decide_fn, queue, state_fn)
    except BaseException as ex:                   # incl. SystemExit from DecideMutex ("another decision ...")
        if isinstance(ex, KeyboardInterrupt):
            raise
        left = len(queued_entries(queue))
        print(f"! could not apply the queue: {ex}")
        if left:
            print(f"QUEUE NOT FULLY APPLIED: {left} left - run --apply-queued")
        return {"queued": left, "applied": 0, "already_applied": 0, "left": left, "error": str(ex) or type(ex).__name__}


def merge_queue_counts(a: dict | None, b: dict | None) -> dict:
    if not a:
        return b or {"queued": 0, "applied": 0, "already_applied": 0, "left": 0, "error": None}
    if not b:
        return a
    out = {k: a.get(k, 0) + b.get(k, 0) for k in ("applied", "already_applied")}
    out["left"] = b["left"]
    out["queued"] = out["applied"] + out["left"]
    out["error"] = b.get("error") or (a.get("error") if b["left"] else None)
    return out


def queue_problem(q: dict) -> str | None:
    if q.get("left"):
        return (f"QUEUE NOT FULLY APPLIED: {q['left']} left - run --apply-queued"
                + (f" ({q['error']})" if q.get("error") else ""))
    return None


def update_markers(decisions: dict, ready_dir: pathlib.Path | None = None):
    """Write each decision onto the ready marker that lists that story."""
    ready_dir = ready_dir or READY_DIR
    if not decisions or not ready_dir.exists():
        return
    for p in ready_dir.glob("*.json"):
        if p.name.startswith("_"):
            continue
        m = load_json(p, {})
        hit = False
        for it in m.get("items") or []:
            if it["id"] in decisions:
                it["decision"] = decisions[it["id"]]
                hit = True
        if hit:
            p.write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")


def marker_done(key: str, ready_dir: pathlib.Path | None = None, seen: dict | None = None,
                review: dict | None = None) -> tuple[bool, str]:
    """Mark a creator's ready marker done - ONLY if the sheet showed every pending story and every one has a
    decision (approve / reject / not-counted) or was explicitly left 'unsure -> the user'."""
    ready_dir = ready_dir or READY_DIR
    path = ready_dir / f"{key}.json"
    m = load_json(path, None)
    if not m:
        return False, f"no marker {path}"
    if collector_running() or queued_entries():
        return False, "decisions are still queued (collector run going) - mark done after the run has applied them"
    seen = load_json(SEEN, {}) if seen is None else seen
    review = load_json(REVIEW, {}) if review is None else review
    ids = {it["id"] for it in m.get("items") or []} | set(her_pending(review, m.get("creator_id"), m.get("row")))
    # a story with a final decision (approve / reject / not-counted, incl. applied queued ones) is settled even if
    # the sheet was built before it showed up in story_review.json; anything still open must have been on the sheet
    not_on_sheet = open_ids(m, review, seen) - set(m.get("sheet_ids") or [])
    if not_on_sheet:
        return False, f"not on her review sheet yet (run --review-sheet {key} again): {sorted(not_on_sheet)}"
    open_ = [s for s in sorted(ids) if seen.get(s, {}).get("decision") in (None, "pending")
             and not review.get(s, {}).get("unsure")]
    if open_:
        return False, f"no decision yet for: {open_} (decide, or --unsure ID --note why)"
    summary = {}
    for s in ids:
        d = "unsure -> the user" if review.get(s, {}).get("unsure") else seen.get(s, {}).get("decision")
        summary[d] = summary.get(d, 0) + 1
    m.update(status="done", done_at=dt.datetime.now(IST).isoformat(timespec="seconds"), summary=summary)
    path.write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    return True, f"done: {summary}"


# ----------------------------------------------------------------------------- sheet tabs

class Tabs:
    """The story tracker's tabs (Creator stories, Glootgirl reposts, Weekly report), kept LOCALLY in data/*_tab.csv
    (local_tab.py; stories/reposts: file row N = Sheet1 row N). The user 16 Nov: trackers write locally only; the online
    tabs are written only by tools/registry/publish_sheet.py when the user tells it to. No network, no gspread."""
    def __init__(self, main: co.GoogleSheet, dry: bool):
        import local_tab
        self._lt = local_tab
        self.dry = dry
        self.values = {}
        for name, head in ((STORY_TAB, STORY_HEAD), (REPOST_TAB, REPOST_HEAD), (WEEK_TAB, WEEK_HEAD)):
            vals = local_tab.load(name, head)[0]
            if not vals:
                vals = [list(head)]
            if vals[0][:len(head)] != list(head):        # never overwrite a header: add missing ones at the END only
                for h in head:
                    if h not in vals[0]:
                        vals[0].append(h)
            self.values[name] = [[str(c) for c in r] for r in vals]
        self.ws = {n: None for n in self.values}           # kept for code that checks which tabs exist
        # feed posts (read-only here) so the weekly report shows stories + posts side by side (post tracker's local tab)
        self.post_values = local_tab.load(POST_TAB)[0]
        self.updates = {n: [] for n in self.values}

    def row(self, tab: str, r: int) -> list[str]:
        v = self.values[tab]
        return [str(x) for x in v[r - 1]] if len(v) >= r else []

    def set(self, tab: str, r: int, c: int, value):
        self.updates[tab].append((r, c))
        v = self.values[tab]
        while len(v) < r:
            v.append([])
        while len(v[r - 1]) < c:
            v[r - 1].append("")
        v[r - 1][c - 1] = value

    def cells_from(self, tab: str, r: int, first: int) -> list[str]:
        return [x for x in self.row(tab, r)[first - 1:] if str(x).strip()]

    def save(self):
        if self.dry:
            return
        for tab, data in self.updates.items():
            if data:
                self._lt.save(tab, self.values[tab])   # local file only: never the online sheet


def cell_label(posted: dt.datetime, sid: str, tagged: bool | None = None, reshare: bool = False) -> str:
    s = f"{fmt_ist(posted)} | {sid}"
    if reshare:
        return s + " | reshare"
    return s + (" | tagged" if tagged else " | not tagged") if tagged is not None else s


def relink(tabs, tab: str, row: int, first: int, sid: str, link=None, label=None) -> bool:
    """Point an existing story cell at a new file and/or give it a new label."""
    cells = tabs.row(tab, row)
    for c in range(first - 1, len(cells)):
        if sid in str(cells[c]):
            old = str(cells[c])
            tabs.set(tab, row, c + 1, co.hyperlink(link or co.url_from_cell(old), label or co.label_from_cell(old) or old))
            return True
    return False


def parse_cells(cells: list[str]) -> list[dict]:
    out = []
    for c in cells:
        label = co.label_from_cell(c) or c
        m = CELL_RE.search(label)
        if m:
            out.append({"posted": parse_ist(m.group(1)), "id": m.group(2), "tag": m.group(3)})
    return out


# ----------------------------------------------------------------------------- main run

def run(args):
    """A real run holds review_ready/_collector_running.json: decisions made meanwhile are queued (never lost or
    overwritten by this run's save). When the run ends it applies the WHOLE queue, looping until it is empty, and
    only then releases the lock, so decisions made during the apply are queued and picked up too (19 Nov fix).
    The run report gets the queue counts (queued / applied / left); lines left over make the report not ok."""
    if args.dry_run:
        return _run(args)
    if collector_running():
        raise co.StopRun(f"another story check is running ({RUN_LOCK})")
    READY_DIR.mkdir(parents=True, exist_ok=True)
    save_json(RUN_LOCK, {"pid": os.getpid(), "started": dt.datetime.now(IST).isoformat(timespec="seconds")})
    q = None
    try:
        report = _run(args)
        q = finish_queue()
    finally:
        RUN_LOCK.unlink(missing_ok=True)
    # a reviewer who saw the lock just before it went away may have queued one more line: pick it up (she also
    # applies it herself if she sees the lock gone after her append - one of the two always gets it)
    if not q.get("error") and queued_entries():
        q = merge_queue_counts(q, finish_queue())
    return record_queue(report, q)


def record_queue(report: dict, q: dict, path: pathlib.Path | None = None) -> dict:
    """Queue counts into the run report; a queue not fully applied = run not ok."""
    path = path or RUN_REPORT
    report["queue"] = q
    prob = queue_problem(q)
    if prob:
        report["ok"] = False
        report.setdefault("problems", []).append(prob)
        print("!!! " + prob)
    elif q.get("queued"):
        print(f"Queued reviewer decisions applied: {q['applied']} of {q['queued']} "
              f"({q['already_applied']} were already applied).")
    save_json(path, report)
    return report


def _run(args):
    now = dt.datetime.now(SAST)
    cfg = json.loads(co.CONFIG.read_text())
    main = co.GoogleSheet(cfg)
    tabs = Tabs(main, args.dry_run)
    seen = load_json(SEEN, {})
    review = load_json(REVIEW, {})
    drive = None
    if not args.dry_run:
        if DRIVE_TOKEN.exists():
            drive = Drive()
        else:
            print("! drive_token.json missing - screenshots stay local only (run drive_login.py).")

    # Drive uploads run on ONE background thread (all Drive calls go through it, so the client is
    # never used from two threads). prefetch() starts an upload while the browser moves on; store()
    # returns the link, waiting for that upload if needed. The run waits for every upload before saving.
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=1) if drive else None
    jobs = {}

    def prefetch(path, sub: str):
        if pool and path:
            key = (str(pathlib.Path(path).resolve()), sub)
            if key not in jobs:
                jobs[key] = pool.submit(drive.upload, pathlib.Path(path), sub)

    def store(path: pathlib.Path, sub: str) -> str:
        if drive:
            prefetch(path, sub)
            return jobs[(str(pathlib.Path(path).resolve()), sub)].result()
        return path.resolve().as_uri()

    # 1. mirror every main-tab row (same row number), find who is in the watch window
    watch, since, cids, main_products = {}, {}, {}, {}
    for r in main.rows:
        row, h = r["row"], co.handle_from_ig(r["ig_url"])
        if not h:
            continue
        cids[h], main_products[h] = (r.get("creator_id") or "").strip(), r.get("products") or ""
        prof = co.hyperlink(r["profile_url"], r.get("name") or "Open in Saral") if r["profile_url"] else ""
        ig = co.hyperlink(r["ig_url"], "@" + h)
        for tab in (STORY_TAB, REPOST_TAB):
            cur = tabs.row(tab, row)
            if not cur or cur[0] != prof:
                tabs.set(tab, row, 1, prof)
            if len(cur) < 2 or cur[1] != ig:
                tabs.set(tab, row, 2, ig)
        delivered = parse_delivery(r.get("delivered_at", ""), now) if r["status"] == "Delivered" else None
        if delivered:
            until = delivered + dt.timedelta(days=WATCH_DAYS)
            tabs.set(STORY_TAB, row, 3, "'" + fmt_sa(delivered))
            tabs.set(STORY_TAB, row, 4, "'" + fmt_sa(until))
            status = "Watching" if now <= until else "Done"
            tabs.set(STORY_TAB, row, 5, status)
            if status == "Watching" or getattr(args, "all_delivered", False):   # --all-delivered: also past the window
                watch[h] = row
                since[h] = delivered
        else:
            tabs.set(STORY_TAB, row, 5, "Not delivered" if r["status"] != "Delivered" else "No delivery date")

    if args.only:
        only = {h.lstrip("@").lower() for h in args.only}
        watch = {h: r for h, r in watch.items() if h in only}
    print(f"Watching {len(watch)} creator(s): {', '.join('@' + h for h in watch) or '-'}")

    new_stories, new_reposts, flags, reshares = [], [], [], []
    creators_report, gg, marker_jobs, dl, grid_pool = [], {}, {}, None, None
    started = dt.datetime.now(IST)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=not args.headed)
        ctx = browser.new_context(storage_state=str(IG_SESSION), viewport={"width": 1400, "height": 900},
                                  timezone_id="Asia/Kolkata")
        page = ctx.new_page()
        page.goto("https://www.instagram.com/")
        page.wait_for_timeout(2000)
        if "accounts/login" in page.url:
            raise co.StopRun("Instagram session expired - run ig_login.py")

        col = Collector(page)
        try:
            ua = page.evaluate("navigator.userAgent")
        except Exception:
            ua = ""
        dl = Downloader(lambda url: http_get(url, ua))
        grid_pool = ThreadPoolExecutor(max_workers=1)        # whole-video grids + ready markers, off the browser thread
        marker_jobs = {}
        ready_dir = READY_DIR / "_dry_run" if args.dry_run else READY_DIR
        session_lost = None

        # 2. each watched creator's own stories (list, times and @mentions from Instagram's data)
        for h, row in watch.items():
            known = {c["id"] for c in parse_cells(tabs.cells_from(STORY_TAB, row, STORY_FIRST))}
            cid = cids.get(h, "")
            if session_lost:
                res = creator_result(h, row, cid, "flagged", f"not checked: {session_lost}")
            else:
                res = check_one(h, row, cid, since[h], known, seen, review,
                                load=lambda: load_reel(page, col, h),
                                shoot_fn=lambda sid, out: shoot(page, h, sid, out),
                                dl=dl, fallback=lambda it, base: save_original(ctx, it, base),
                                tagged_only=getattr(args, "tagged_only", False))
                if res.get("session_lost"):
                    session_lost = res["reason"]
            if res["outcome"] == "flagged":
                flags.append(f"@{h}: {res['reason']}")
                print(f"  FLAG @{h}: {res['reason']}")
            elif res["outcome"] == "no_live_stories":
                print(f"  @{h}: no live stories (profile loaded)")
            for sid, why in res["flagged"].items():
                flags.append(f"@{h} story {sid}: {why}")
            creators_report.append({k: v for k, v in res.items() if k not in ("items", "tagged_recs")})
            for rec in res["tagged_recs"]:
                new_stories.append(rec)
                if rec.get("reshare"):
                    reshares.append(rec)
                if not args.dry_run:                    # same files add_story uploads later, started now
                    prefetch(rec["orig"], h)
                    prefetch(pathlib.Path(rec["shot"]), h)
            mine = her_pending(review, cid, row)
            if mine:                                    # collector -> reviewer: grids + ready marker, in the background
                marker_jobs[h] = grid_pool.submit(write_ready_marker, cid, h, row,
                                                  {s: dict(r) for s, r in mine.items()},
                                                  products_for(cid, main_products.get(h, "")), ready_dir)
            items = res["items"]
            try:
                for it in items.values():               # already in the sheet: add original file / reshare label
                    sid = it["id"]
                    if sid not in known or args.dry_run:
                        continue
                    rec = dict(seen.get(sid, {}))
                    label = link = None
                    if it["reshare"] and not rec.get("reshare"):
                        label = cell_label(it["posted"], sid, reshare=True)
                        rec["reshare"] = it["reshare"]
                        reshares.append({"handle": h, "id": sid, "posted": it["posted"].isoformat(), "reshare": it["reshare"]})
                    if not rec.get("orig") and rec.get("shot"):
                        orig = save_original(ctx, it, pathlib.Path(rec["shot"]))
                        if orig:
                            rec["orig"] = orig
                            store(pathlib.Path(orig), h)
                            link = store(pathlib.Path(rec["shot"]), h)   # cell opens Instagram screenshot
                    if label or link:
                        relink(tabs, STORY_TAB, row, STORY_FIRST, sid, link, label)
                        seen[sid] = rec
                        print(f"    updated {sid}:{' original file' if link else ''}{' -> reshare' if label else ''}")
            except (co.Flag, PlaywrightTimeout) as e:
                flags.append(f"@{h}: {e}")
                print(f"  FLAG @{h}: {e}")
            tabs.set(STORY_TAB, row, C_CHECKED, fmt_ist(dt.datetime.now(IST)))

        # 3. @glootgirl reposts: a glootgirl story whose @mention sticker credits a watched creator
        gg = {"outcome": "skipped", "reason": "", "live": 0, "new_reposts": [], "already": [], "not_credited": [],
              "flagged": {}, "reconciled": True}
        if watch and session_lost:
            gg.update(outcome="flagged", reason=f"not checked: {session_lost}")
            flags.append(f"@{BRAND}: {gg['reason']}")
        elif watch:
            try:
                items = load_reel(page, col, BRAND)
                gg.update(outcome="opened" if items else "no_live_stories", live=len(items))
            except (co.Flag, PlaywrightTimeout) as e:
                items = {}
                gg.update(outcome="flagged", reason=str(e))
                flags.append(f"@{BRAND}: {e}")
                print(f"  FLAG @{BRAND}: {e}")
            print(f"  @{BRAND}: {len(items)} live stories")
            fails_in_row = 0
            for it in items.values():
                sid = it["id"]
                try:
                    credited = [m for m in it["mentions"] if m in watch]
                    if not credited and it.get("feed_code") and seen.get(sid, {}).get("decision") != "repost":
                        # glootgirl shared a creator's reel/post without a mention sticker (missed on 13 Nov)
                        try:
                            owner = feed_owner(page, col, it["feed_code"])
                        except PlaywrightTimeout:
                            owner = None
                            gg["flagged"][sid] = f"shared post {it['feed_code']}: could not open it to see whose it is"
                            continue
                        if owner in watch:
                            credited = [owner]
                            print(f"    shared reel of @{owner}: {sid}")
                    if not credited and seen.get(sid, {}).get("decision") == "repost":
                        gg["already"].append(sid)          # recorded before (shared reel found via its owner)
                        continue
                    if not credited:
                        gg["not_credited"].append(sid)
                        continue
                    h = credited[0]
                    known = {c["id"] for c in parse_cells(tabs.cells_from(REPOST_TAB, watch[h], REPOST_FIRST))}
                    if sid in known or seen.get(sid, {}).get("decision") == "repost":
                        gg["already"].append(sid)
                        rec = dict(seen.get(sid, {}))
                        if sid in known and not rec.get("orig") and rec.get("shot") and not args.dry_run:
                            orig = save_original(ctx, it, pathlib.Path(rec["shot"]))
                            if orig:
                                rec["orig"] = orig
                                store(pathlib.Path(orig), "_glootgirl reposts")
                                relink(tabs, REPOST_TAB, watch[h], REPOST_FIRST, sid,
                                       store(pathlib.Path(rec["shot"]), "_glootgirl reposts"))
                                seen[sid] = rec
                                print(f"    repost {sid}: original file added")
                        continue
                    if fails_in_row >= 2:
                        gg["flagged"][sid] = f"repost of @{h}: not attempted, the 2 screenshots before it failed"
                        continue
                    shot = PROOF_DIR / h / f"{h}_{it['posted'].astimezone(IST):%Y-%m-%d_%I%M%p}_{sid}_glootgirl.png"
                    fut = dl.submit(it, shot)
                    shot_flag = shoot_checked(lambda s, o: shoot(page, BRAND, s, o), sid, shot)
                    fails_in_row = 0
                    r = fut.result() if fut else None
                    orig = (r or {}).get("path") or (save_original(ctx, it, shot) if it.get("url") else None)
                    reasons = [x for x in [shot_flag, None if orig else
                               ("original: no URL in Instagram's data" if not it.get("url") else
                                f"original: download failed ({(r or {}).get('error')})")] if x]
                    rec = {"handle": h, "row": watch[h], "creator_id": cids.get(h, ""), "id": sid,
                           "posted": it["posted"].isoformat(), "shot": str(shot), "orig": orig}
                    if reasons:
                        rec["flags"] = reasons
                        gg["flagged"][sid] = f"repost of @{h}: " + "; ".join(reasons)
                    else:
                        gg["new_reposts"].append(sid)
                    seen[sid] = {"decision": "repost", **rec}
                    new_reposts.append(rec)
                    if not args.dry_run:
                        prefetch(rec["orig"], "_glootgirl reposts")
                        prefetch(shot, "_glootgirl reposts")
                    print(f"    repost of @{h}: {sid}")
                except (co.Flag, PlaywrightTimeout, PlaywrightError) as e:
                    fails_in_row += 1
                    gg["flagged"][sid] = f"screenshot failed: {str(e)[:160]}"
            b = [set(gg["new_reposts"]), set(gg["already"]), set(gg["not_credited"]), set(gg["flagged"])]
            gg["reconciled"] = sum(map(len, b)) == len(items) and set().union(*b) == set(items)
            print(f"  @{BRAND}: live {len(items)} = new reposts {len(b[0])} + seen {len(b[1])} + "
                  f"not our creators {len(b[2])} + flagged {len(b[3])}"
                  + ("" if gg["reconciled"] else "   <<< RECONCILE FAIL"))
            for sid, why in gg["flagged"].items():
                flags.append(f"@{BRAND} story {sid}: {why}")
        ctx.storage_state(path=str(IG_SESSION))
        browser.close()

    # every original download and every grid/marker job finished (nothing dropped by the threads)
    dl_stats = dl.close() if dl else {"submitted": 0, "finished": 0, "all_finished": True}
    marker_files = {}
    for h, f in marker_jobs.items():
        try:
            marker_files[h] = str(f.result())
        except Exception as e:                       # grid problem: the review queue still has her stories
            marker_files[h] = None
            flags.append(f"@{h}: ready marker/grid failed: {str(e)[:160]} - review her stories with --review")
    if grid_pool:
        grid_pool.shutdown(wait=True)
    if not dl_stats["all_finished"]:
        flags.append(f"downloads: {dl_stats['submitted']} submitted but {dl_stats['finished']} finished")

    # 4. write new cells
    if not args.dry_run:
        for rec in new_stories:
            add_story(tabs, rec, store)
        for rec in new_reposts:
            add_repost(tabs, rec, store)
    for row in watch.values():
        tabs.set(REPOST_TAB, row, 5, fmt_ist(dt.datetime.now(IST)))
    if pool:
        for f in list(jobs.values()):
            f.result()                                   # every upload finished (raises if one failed)
        pool.shutdown(wait=True)
    recount(tabs)
    tabs.save()
    if not args.dry_run:
        save_json(SEEN, seen)
        save_json(REVIEW, review)
    else:
        save_json(HERE / "story_dry_run.json", {"stories": new_stories, "reposts": new_reposts, "review": review})
    print(f"\nNew tagged stories: {len(new_stories)}  New glootgirl reposts: {len(new_reposts)}  "
          f"Untagged waiting for review: {len(review)}")
    if getattr(args, "tagged_only", False):
        print(f"TAGGED ONLY (tagged_only: true): untagged skipped (not downloaded/recorded): "
              f"{sum(len(c.get('untagged_skipped', [])) for c in creators_report)}")
    for r in reshares:
        print(f"RESHARE (shown, not counted) @{r['handle']} {r['id']} "
              f"{fmt_ist(dt.datetime.fromisoformat(r['posted']))}: {r['reshare']}")
    for f in flags:
        print("FLAG", f)
    if review:
        print("Review with: python tools/order_status/story_check.py --review")
    report = run_report(started, args, watch, creators_report, gg, dl_stats, marker_files, flags, review,
                        new_stories, new_reposts)
    path = HERE / "story_run_report_dry_run.json" if args.dry_run else RUN_REPORT
    save_json(path, report)
    print(f"\nRun report: {path}  ok={report['ok']}  creators {report['totals']['creators_watched']} = opened "
          f"{report['totals']['opened']} + no live stories {report['totals']['no_live_stories']} + flagged "
          f"{report['totals']['flagged_creators']}")
    if report["recheck_handles"]:
        print("RECHECK: python tools/order_status/story_check.py --all-delivered --only "
              + " ".join(report["recheck_handles"]))
    if not report["ok"]:
        print("!!! RUN NOT COMPLETE - see problems in", path)
        for x in report["problems"]:
            print("  PROBLEM", x)
    return report


def run_report(started, args, watch, creators, gg, dl_stats, marker_files, flags, review, new_stories, new_reposts):
    """Completeness report: every watched creator and every live story is accounted for (the user 18 Nov)."""
    problems = []
    seen_h = [c["handle"] for c in creators]
    missing = [h for h in watch if h not in seen_h]
    if missing or len(seen_h) != len(watch):
        problems.append(f"creators not accounted for: {missing}")
    for c in creators:
        if c["outcome"] not in ("opened", "no_live_stories", "flagged"):
            problems.append(f"@{c['handle']}: unknown outcome {c['outcome']}")
        if not c.get("reconciled", True):
            problems.append(f"@{c['handle']}: live stories don't add up (live {c['live']})")
    if gg and not gg.get("reconciled", True):
        problems.append(f"@{BRAND}: live stories don't add up")
    if not dl_stats.get("all_finished", True):
        problems.append(f"downloads: {dl_stats}")
    for c in creators:
        if c["pending_ids"] and not marker_files.get(c["handle"]) and not getattr(args, "dry_run", False):
            problems.append(f"@{c['handle']}: pending stories but no ready marker")
    recheck = sorted({c["handle"] for c in creators if c["outcome"] == "flagged" or c["flagged"]}
                     | ({BRAND} if gg and (gg.get("outcome") == "flagged" or gg.get("flagged")) else set()))
    tot = lambda k: sum(len(c[k]) for c in creators)
    return {"started": started.isoformat(timespec="seconds"),
            "finished": dt.datetime.now(IST).isoformat(timespec="seconds"),
            "mode": {"all_delivered": bool(getattr(args, "all_delivered", False)), "only": getattr(args, "only", None),
                     "dry_run": bool(getattr(args, "dry_run", False)),
                     "tagged_only": bool(getattr(args, "tagged_only", False))},
            "ok": not problems, "problems": problems,
            "totals": {"creators_watched": len(watch),
                       "opened": sum(c["outcome"] == "opened" for c in creators),
                       "no_live_stories": sum(c["outcome"] == "no_live_stories" for c in creators),
                       "flagged_creators": sum(c["outcome"] == "flagged" for c in creators),
                       "live_stories": sum(c["live"] for c in creators), "new_recorded": tot("recorded"),
                       "already_seen": tot("already"), "before_delivery": tot("before_delivery"),
                       "flagged_stories": tot("flagged"), "new_tagged": len(new_stories),
                       "new_pending_review": tot("pending_ids"), "pending_review_total": len(review),
                       "new_glootgirl_reposts": len(new_reposts),
                       "untagged_skipped": sum(len(c.get("untagged_skipped", [])) for c in creators)},
            "downloads": dl_stats, "ready_markers": marker_files, "glootgirl": gg,
            "recheck_handles": recheck, "flags": flags, "creators": creators}


def add_story(tabs: Tabs, rec: dict, store, tagged: bool | None = None):
    row, sid = rec["row"], rec["id"]
    cells = tabs.cells_from(STORY_TAB, row, STORY_FIRST)
    if any(sid in c for c in cells):
        return
    posted = dt.datetime.fromisoformat(rec["posted"])
    if rec.get("orig"):
        store(pathlib.Path(rec["orig"]), rec["handle"])             # original photo/video, same folder
    link = store(pathlib.Path(rec["shot"]), rec["handle"])          # cell opens Instagram screenshot (shows who posted)
    tag = rec["tagged"] if tagged is None else tagged
    tabs.set(STORY_TAB, row, STORY_FIRST + len(cells),
             co.hyperlink(link, cell_label(posted, sid, tag, reshare=bool(rec.get("reshare")))))


def add_repost(tabs: Tabs, rec: dict, store):
    row, sid = rec["row"], rec["id"]
    cells = tabs.cells_from(REPOST_TAB, row, REPOST_FIRST)
    if any(sid in c for c in cells):
        return
    posted = dt.datetime.fromisoformat(rec["posted"])
    if rec.get("orig"):
        store(pathlib.Path(rec["orig"]), "_glootgirl reposts")
    link = store(pathlib.Path(rec["shot"]), "_glootgirl reposts")
    tabs.set(REPOST_TAB, row, REPOST_FIRST + len(cells), co.hyperlink(link, cell_label(posted, sid)))


def recount(tabs: Tabs):
    """Counts per row + the weekly report, from the story/repost cells."""
    weeks = {}

    def wk(d):
        return weeks.setdefault(week_start(d), {"stories": 0, "tagged": 0, "creators": set(), "reposts": 0, "reshares": 0,
                                                "posts": 0, "ptagged": 0, "pvideo": 0, "pcreators": set()})
    for r in range(2, len(tabs.values[STORY_TAB]) + 1):
        cells = parse_cells(tabs.cells_from(STORY_TAB, r, STORY_FIRST))
        st = [s for s in cells if s["tag"] not in ("reshare", "not counted")]   # reshares / the user's "not counted": shown, never counted
        rs = [s for s in cells if s["tag"] == "reshare"]
        if cells or len(tabs.row(STORY_TAB, r)) >= C_COUNT:
            tagged = sum(s["tag"] == "tagged" for s in st)
            tabs.set(STORY_TAB, r, C_COUNT, len(st))
            tabs.set(STORY_TAB, r, C_TAGGED, tagged)
            tabs.set(STORY_TAB, r, C_UNTAGGED, len(st) - tagged)
            tabs.set(STORY_TAB, r, C_RESHARES, len(rs))
            tabs.set(STORY_TAB, r, C_LAST, fmt_ist(max(s["posted"] for s in st)) if st else "")
        for s in cells:
            if s["tag"] == "not counted":                     # the user marked it Gloot-not-counted (19 Nov)
                continue
            w = wk(s["posted"])
            if s["tag"] == "reshare":
                w["reshares"] += 1
                continue
            w["stories"] += 1
            w["tagged"] += s["tag"] == "tagged"
            w["creators"].add(r)
    for r in range(2, len(tabs.values[REPOST_TAB]) + 1):
        rp = parse_cells(tabs.cells_from(REPOST_TAB, r, REPOST_FIRST))
        if rp or len(tabs.row(REPOST_TAB, r)) >= 3:
            tabs.set(REPOST_TAB, r, 3, len(rp))
            tabs.set(REPOST_TAB, r, 4, fmt_ist(max(s["posted"] for s in rp)) if rp else "")
        for s in rp:
            wk(s["posted"])["reposts"] += 1
    import post_check                               # lazy: post_check imports this module
    pv = getattr(tabs, "post_values", [])
    for r in range(2, len(pv) + 1):
        cells = [str(x) for x in (pv[r - 1][post_check.POST_FIRST - 1:] if len(pv) >= r else []) if str(x).strip()]
        for p in post_check.parse_post_cells(cells):
            if not p["counted"]:                      # "not counted" posts (e.g. bloopers) stay out
                continue
            w = wk(p["posted"])
            w["posts"] += 1
            w["ptagged"] += p["tag"] == "tagged"
            w["pvideo"] += p["kind"] in ("reel", "video")
            w["pcreators"].add(r)
    for i, ws in enumerate(sorted(weeks, reverse=True), start=2):
        w = weeks[ws]
        for c, val in enumerate([week_label(ws), w["stories"], w["tagged"], w["stories"] - w["tagged"],
                                 len(w["creators"]), w["reposts"], w["reshares"],
                                 w["posts"], w["ptagged"], w["pvideo"], len(w["pcreators"]),
                                 len(w["creators"] | w["pcreators"])], start=1):   # same row = same creator
            tabs.set(WEEK_TAB, i, c, val)


def video_reviewable(sid: str, rec: dict) -> tuple[bool, str]:
    """A video may be REJECTED only after its WHOLE length was looked at: needs a complete frame grid
    (from its ready marker, or built now from the original)."""
    if not is_video(rec):
        return True, ""
    for p in READY_DIR.glob("*.json") if READY_DIR.exists() else []:
        if p.name.startswith("_"):
            continue
        for it in load_json(p, {}).get("items") or []:
            if it.get("id") == sid and it.get("grid_complete"):
                return True, ""
    if not rec.get("orig") or not pathlib.Path(rec["orig"]).exists():
        return False, "video original missing - the whole video can't be checked"
    g = build_grid(rec["orig"], sid)
    return (True, "") if g["complete"] else (False, f"frame grid incomplete: {g['error']}")


def decide(args):
    """--approve / --reject / --not-counted / --unsure untagged stories from the review queue."""
    seen, review = load_json(SEEN, {}), load_json(REVIEW, {})
    marks = {}
    cfg = json.loads(co.CONFIG.read_text())
    main = co.GoogleSheet(cfg)
    tabs = Tabs(main, False)
    drive = Drive() if DRIVE_TOKEN.exists() else None
    store = (lambda p, sub: drive.upload(p, sub)) if drive else (lambda p, sub: p.resolve().as_uri())
    for sid in args.approve or []:
        rec = review.pop(sid, None)
        if not rec:
            print(f"? {sid} not in review queue")
            continue
        add_story(tabs, rec, store, tagged=False)
        seen[sid] = {**seen.get(sid, {}), "decision": "gloot"}
        marks[sid] = "approved (gloot)"
        print(f"+ @{rec['handle']} {sid}: " + ("reshare (shown, not counted)" if rec.get("reshare") else "counted (not tagged)"))
    import media_rules as mr
    for sid in args.reject or []:
        if sid in review and not getattr(args, "by_user", False):
            ok, why = video_reviewable(sid, review[sid])
            if not ok:
                print(f"! NOT rejected {sid}: {why} -> leave it pending for the user (or --by-user if he decided)")
                continue
        rec = review.pop(sid, None)
        marks[sid] = "rejected (not_gloot)"
        if rec:
            # Rejected = no Gloot. Local only (the user 15 Nov: no Drive upload); deleted only on his "delete rejected".
            rec["shot"], rec["orig"] = (mr.move_rejected([rec.get("shot"), rec.get("orig")]) + [None, None])[:2]
        seen[sid] = {**seen.get(sid, {}), **(rec or {}), "decision": "not_gloot"}
        print(f"- not Gloot: {sid}")
    for sid in getattr(args, "not_counted", None) or []:
        if sid not in review and seen.get(sid, {}).get("decision") == "gloot_not_counted":
            print(f"~ already Gloot, not counted (no second move/Drive upload): {sid}")
            continue
        rec = review.pop(sid, None) or dict(seen.get(sid, {}))
        if rec:
            moved = mr.move_not_counted([rec.get("shot"), rec.get("orig")], drive)
            if moved:
                rec["shot"] = moved[0]; rec["orig"] = moved[1] if len(moved) > 1 else rec.get("orig")
        seen[sid] = {**seen.get(sid, {}), **(rec or {}), "decision": "gloot_not_counted"}
        marks[sid] = "gloot_not_counted"
        # an already-counted story keeps its cell: relabel it "not counted" so every count leaves it out (19 Nov)
        for _r in range(2, len(tabs.values[STORY_TAB]) + 1):
            _cells = tabs.row(STORY_TAB, _r)
            for _c in range(STORY_FIRST - 1, len(_cells)):
                if sid in str(_cells[_c]):
                    _lab = co.label_from_cell(str(_cells[_c])) or str(_cells[_c])
                    _m = CELL_RE.search(_lab)
                    if _m:
                        relink(tabs, STORY_TAB, _r, STORY_FIRST, sid, label=f"{_m.group(1)} IST | {sid} | not counted")
        print(f"~ Gloot, not counted: {sid}")
    for sid in getattr(args, "unsure", None) or []:
        if sid not in review:
            print(f"? {sid} not in review queue")
            continue
        review[sid]["unsure"] = True
        if getattr(args, "note", None):
            review[sid]["note"] = args.note
        marks[sid] = "unsure -> the user"
        print(f"? unsure, stays pending for the user: {sid}")
    recount(tabs)
    tabs.save()
    save_json(SEEN, seen)
    save_json(REVIEW, review)
    update_markers(marks)


def decision_command(a) -> int:
    """--approve/--reject/--not-counted/--unsure/--apply-queued. During a run the decision is queued; if the run
    ended between our check and the append, we apply the queue ourselves (the run also re-checks after releasing
    its lock, so a line is never stranded). Returns the exit code (1 = queue lines left)."""
    direct = any(getattr(a, k) is not None for k in DECISION_KEYS)
    if collector_running():
        if getattr(a, "apply_queued", False) and not direct:
            print("A story check run is still going: queued decisions are applied when it ends.")
            return 0
        queue_decisions(a)
        if collector_running():
            print("A story check run is going: decision QUEUED (review_ready/_queued_decisions.jsonl); "
                  "it is applied automatically when the run ends.")
            return 0
        print("The run ended just now: applying the queue here.")
        direct = False                           # it is in the queue now; applied below with the rest
    with DecideMutex():
        q = drain_queue()
        if q["left"] and direct:
            # older queued lines are still waiting: queue this one behind them (order kept), never apply it first
            queue_decisions(a)
            q["left"] += 1
            q["queued"] += 1
            print("Decision QUEUED behind the lines still waiting; run --apply-queued.")
        elif direct:
            decide(a)
    if q["queued"]:
        print(f"Queue: {q['applied']} of {q['queued']} applied ({q['already_applied']} already applied), "
              f"{q['left']} left.")
    refresh_gallery()
    _refresh_local("stories")
    return 1 if q["left"] else 0


def inspect(handle: str):
    """Print what Instagram's data says about @handle's live stories (no sheet writes)."""
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(IG_SESSION), viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        col = Collector(page)
        for sid, it in load_reel(page, col, handle).items():
            print(sid, fmt_ist(it["posted"]), "video" if it["video"] else "photo", "mentions:", sorted(it["mentions"]))
        b.close()


def print_review_sheet(key: str):
    """--review-sheet: build the creator's sheet and print the list the reviewer works through."""
    r = build_review_sheet(key)
    m = r["marker"]
    print(f"@{m['handle']} {m['creator_id']} (Sheet1 row {m['row']})  shipped: {m.get('products') or '?'}")
    print(f"{len(r['items'])} pending stor{'y' if len(r['items']) == 1 else 'ies'} (likely-Gloot first; ORDER ONLY, "
          f"nothing is decided by it). Sheet pages:")
    for p in r["pages"]:
        print("  ", p)
    for n, it in enumerate(r["items"], 1):
        if it.get("video"):
            kind = f"VIDEO {it.get('duration') or 0:.0f}s, grid {'complete' if it.get('grid_complete') else 'INCOMPLETE'}"
        else:
            kind = "PHOTO"
        print(f"#{n} {it['id']}  {kind}  {it.get('posted_ist') or it.get('posted')}"
              + (f"  likely: {', '.join(it['likely'])}" if it.get("likely") else "")
              + (f"  reshare: {it['reshare']}" if it.get("reshare") else "")
              + (f"  FLAG: {'; '.join(it['flags'])}" if it.get("flags") else "")
              + (f"  [{it['decision']}]" if it.get("decision") else ""))
        print(f"     shot {it.get('shot')}")
        print(f"     orig {it.get('orig')}")
        for g in it.get("grid") or []:
            print(f"     grid {g}")
    print(f"Decide: --approve / --reject / --not-counted / --unsure ID --note why ; then --marker-done {key}")


def refresh_gallery():
    """Rebuild reports/stories.html (local gallery). Never fails the run."""
    try:
        import story_gallery
        print("Gallery:", story_gallery.build())
    except Exception as e:
        print("Gallery not updated:", e)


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
    ap.add_argument("--only", nargs="*", help="only these handles")
    ap.add_argument("--all-delivered", action="store_true", help="also check creators whose 4-day window has ended")
    ap.add_argument("--tagged-only", action="store_true",
                    help="TEMPORARY (the user 24 Nov): skip untagged stories entirely (no screenshot/download/record)")
    ap.add_argument("--inspect")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--approve", nargs="*")
    ap.add_argument("--reject", nargs="*", help="no Gloot: local _rejected only")
    ap.add_argument("--not-counted", nargs="*", help="Gloot visible but not counted: _gloot_not_counted + Drive")
    ap.add_argument("--unsure", nargs="*", help="reviewer unsure: stays pending for the user (use with --note)")
    ap.add_argument("--note", help="reason, saved with --unsure")
    ap.add_argument("--by-user", action="store_true",
                    help="The user's own decision (allows rejecting a video without a complete grid)")
    ap.add_argument("--review-sheet", metavar="CREATOR_ID", help="build/print the review sheet of one creator")
    ap.add_argument("--marker-done", metavar="CREATOR_ID", help="reviewer finished this creator's ready marker")
    ap.add_argument("--apply-queued", action="store_true", help="apply decisions queued during a run")
    ap.add_argument("--rebuild-grids", nargs="*", metavar="ID",
                    help="rebuild whole-video grids (story ids, or none / all-pending = every pending video); offline")
    a = ap.parse_args()
    if a.inspect:
        inspect(a.inspect.lower())
    elif a.review:
        for sid, rec in load_json(REVIEW, {}).items():
            print(f"{sid}  @{rec['handle']}  {fmt_ist(dt.datetime.fromisoformat(rec['posted']))}  {rec['shot']}")
    elif a.review_sheet:
        print_review_sheet(a.review_sheet)
    elif a.rebuild_grids is not None:
        if collector_running():
            print("A story check run is going: rebuild grids after it ends.")
            sys.exit(1)
        r = rebuild_grids(a.rebuild_grids)
        print(f"Videos rebuilt: {r['videos']}  complete: {r['complete']}  incomplete: {r['videos'] - r['complete']}")
        for why, sids in r["incomplete"].items():
            print(f"  INCOMPLETE ({len(sids)}): {why}: {' '.join(sids)}")
        if r["not_found"]:
            print("  not a pending video story:", " ".join(r["not_found"]))
        print("Next: --review-sheet <creator_id> again for the creators whose grids changed.")
    elif a.marker_done:
        ok, msg = marker_done(a.marker_done)
        print(("DONE " if ok else "NOT DONE ") + a.marker_done + ": " + msg)
        sys.exit(0 if ok else 1)
    elif a.apply_queued or any(getattr(a, k) is not None for k in DECISION_KEYS):
        sys.exit(decision_command(a))
    else:
        try:
            run(a)
        except co.StopRun as e:
            print("STOPPED:", e)
            left = 0 if a.dry_run else len(queued_entries())
            if left:
                print(f"QUEUE NOT FULLY APPLIED: {left} left - run --apply-queued")
            save_json(HERE / ("story_run_report_dry_run.json" if a.dry_run else "story_run_report.json"),
                      {"ok": False, "stopped": str(e), "finished": dt.datetime.now(IST).isoformat(timespec="seconds"),
                       "queue": {"queued": left, "applied": 0, "left": left}})
            sys.exit(2)
        if not a.dry_run:                       # run() already applied the whole queue before releasing its lock
            refresh_gallery()
            _refresh_local("stories")
