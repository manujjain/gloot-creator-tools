"""Personalization source collector (the user 15 Nov 2026): a creator's LAST 7 DAYS on Instagram, read-only.

  python ig_recent.py handle1 handle2 ...      -> out/<handle>/manifest.json + media + frame grids

Sources:
  - Feed posts / reels / carousels from her profile grid (live, read-only, reusing post_check's profile reader;
    human-paced pauses; never likes/follows/comments). Posted in the last 7 days only.
  - Stories: the media the story tracker already saved (reports/story_proof/<handle>/, _rejected/<handle>/,
    _gloot_not_counted/<handle>/), story date in the last 7 days. Stories expire on Instagram, so saved copies are
    the only 7-day record.
Every video gets a 1-frame-per-second grid (frames.jpg) so it can be checked in full, never from one frame.
"""
import datetime as dt
import json
import pathlib
import random
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OS = ROOT / "tools" / "order_status"
PROOF = ROOT / "reports" / "story_proof"
OUT = HERE / "out"
DAYS = 7
EARLY_DAYS = 28   # Reached out / In conversation: feed posts only. week 1 first, week 2 fallback, weeks 3-4 (days 15-28)
                  # only if days 1-14 give no usable option at all (the user 16 Nov)
EARLY_STAGES = ("reached out", "in conversation")
sys.path.insert(0, str(OS))


def grid(video: pathlib.Path, out: pathlib.Path):
    """1 frame per second, tiled (max 48 frames) -> one image."""
    try:
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                 capture_output=True, text=True).stdout.strip() or 0)
    except ValueError:
        d = 0
    fps = 1 if d <= 48 else 48 / d
    n = max(1, min(48, int(d * fps) or 1))
    cols = 6 if n > 12 else 4
    rows = -(-n // cols)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf",
                    f"fps={fps},scale=240:-1,tile={cols}x{rows}", "-frames:v", "1", str(out)], capture_output=True)
    return out.exists()


STORY_RE = re.compile(r"_(\d{4}-\d{2}-\d{2})_(\d{4}[AP]M)_(\d+)_(\w+)\.(mp4|jpg|png)$")


def _walk_dicts(x, out):
    if isinstance(x, dict):
        out.append(x)
        for v in x.values():
            _walk_dicts(v, out)
    elif isinstance(x, list):
        for v in x:
            _walk_dicts(v, out)


def tone_extras(blobs, handle):
    """Tone signals without audio (the user 20 Nov: no transcription): her bio and the comment previews Instagram already
    sent with the profile page. Read-only, best effort: missing fields just stay empty."""
    ds = []
    for b in blobs:
        _walk_dicts(b, ds)
    bio, comments = "", {}
    for d in ds:
        if not bio and (d.get("username") or "").lower() == handle and isinstance(d.get("biography"), str):
            bio = d["biography"]
        code = d.get("code")
        if code:
            for key in ("preview_comments", "comments"):
                for c in d.get(key) or []:
                    t = (c or {}).get("text") if isinstance(c, dict) else None
                    if t and t not in comments.setdefault(code, []) and len(comments[code]) < 5:
                        comments[code].append(t[:200])
    return bio, comments


def saved_stories(handle, since):
    items = {}
    for d, label in ((PROOF / handle, "counted"), (PROOF / "_rejected" / handle, "_rejected"),
                     (PROOF / "_gloot_not_counted" / handle, "_gloot_not_counted")):
        if not d.exists():
            continue
        for f in d.iterdir():
            m = STORY_RE.search(f.name)
            if not m or "_post" in f.name:
                continue
            when = dt.datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %I%M%p").replace(
                tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
            if when < since:
                continue
            k = m.group(3)
            it = items.setdefault(k, {"type": "story", "id": k, "date": when.isoformat(timespec="minutes"),
                                      "kind": m.group(4), "files": [], "folder": label})   # by parent folder, never by dir name
            if f.suffix in (".mp4", ".jpg"):
                it["files"].append(str(f))
            elif f.suffix == ".png" and not it.get("screenshot"):
                it["screenshot"] = str(f)
    return sorted(items.values(), key=lambda x: x["date"], reverse=True)


def main(handles):
    from playwright.sync_api import sync_playwright
    import story_check as sc
    import post_check as pc
    now = dt.datetime.now(dt.timezone.utc)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(storage_state=str(sc.IG_SESSION), viewport={"width": 1400, "height": 900},
                                  timezone_id="Asia/Kolkata")
        page = ctx.new_page()
        page.goto("https://www.instagram.com/")
        page.wait_for_timeout(2500)
        if "accounts/login" in page.url:
            sys.exit("STOP: Instagram session expired (run tools/order_status/ig_login.py)")
        for item_ in handles:
            h, early = item_ if isinstance(item_, tuple) else (item_, False)
            h = h.lstrip("@").lower()
            # The user 16 Nov: Reached out / In conversation -> FEED POSTS ONLY, last 14 days (week 2 = fallback).
            days = EARLY_DAYS if early else DAYS
            since = now - dt.timedelta(days=days)
            week1 = now - dt.timedelta(days=DAYS)
            week2 = now - dt.timedelta(days=2 * DAYS)
            d = OUT / h
            d.mkdir(parents=True, exist_ok=True)
            man = {"handle": h, "collected_at": dt.datetime.now().astimezone().isoformat(timespec="minutes"),
                   "window_days": days, "feed_only": early, "posts": [], "stories": [], "notes": []}
            try:
                col = sc.Collector(page)
                posts = pc.load_profile(page, col, h)
                try:
                    man["bio"], prev = tone_extras(col.blobs, h)
                except Exception:
                    man["bio"], prev = "", {}
                # grid overview (any age, no downloads): for the whole-page / content-style line
                man["grid"] = [{"code": po["code"], "date": po["posted"].date().isoformat(), "kind": po["kind"],
                                "paid": po["paid"], "caption": po["caption"][:300]} for po in posts[:12]]
                for po in posts:
                    if po["posted"] < since:
                        continue
                    base = d / f"post_{po['code']}.png"
                    files = pc.save_originals(ctx, po, base)
                    item = {"type": "post", "id": po["code"], "url": pc.post_url(po["code"]),
                            "date": po["posted"].astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30))).isoformat(timespec="minutes"),
                            "kind": po["kind"], "caption": po["caption"][:1500], "usertags": po["usertags"],
                            "paid": po["paid"], "sponsors": po["sponsors"], "files": files,
                            "comments_preview": prev.get(po["code"], []), "comment_count": po.get("comments"),
                            "week": 1 if po["posted"] >= week1 else 2 if po["posted"] >= week2 else 3}   # 3 = days 15-28
                    vids = [f for f in files if f.endswith(".mp4")]
                    if vids:
                        g = d / f"post_{po['code']}_frames.jpg"
                        if grid(pathlib.Path(vids[0]), g):
                            item["frames"] = str(g)
                    man["posts"].append(item)
                    time.sleep(random.uniform(2, 4))
            except Exception as e:                       # private, unavailable, no data: note it, keep going
                man["notes"].append(f"posts not read: {str(e)[:160]}")
            for st in ([] if early else saved_stories(h, since)):
                vids = [f for f in st["files"] if f.endswith(".mp4")]
                if vids:
                    g = d / f"story_{st['id']}_frames.jpg"
                    if grid(pathlib.Path(vids[0]), g):
                        st["frames"] = str(g)
                man["stories"].append(st)
            (d / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{h}: {len(man['posts'])} posts, {len(man['stories'])} stories in the last {days} days"
                  + (" (feed only)" if early else "")
                  + (f" | {'; '.join(man['notes'])}" if man["notes"] else ""))
            time.sleep(random.uniform(6, 12))         # human pace between profiles
        browser.close()


def handles_for(args):
    """Creator ID (C123) or email -> the Instagram username to read (the order sheet's ig_handle when present).
    A plain username still works. The username is only where to look, never the creator's identifier."""
    cs = json.loads((HERE / "creators.json").read_text(encoding="utf-8"))
    out = []
    for a in args:
        c = next((c for c in cs if a.upper() == c.get("creator_id") or a.lower() == (c.get("email") or "").lower()), None)
        if not c and (re.fullmatch(r"[Cc]\d+", a) or "@" in a):
            # 16 Nov: an unknown Creator ID / email must never be read as a username (it opened instagram.com/c339).
            print(f"SKIP {a}: not in creators.json (no verified username) - nothing read", flush=True)
            continue
        early = bool(c) and (c.get("stage") or "").lower() in EARLY_STAGES
        out.append(((c.get("ig_handle") or c["handle"]) if c else a, early))
    return out


if __name__ == "__main__":
    main(handles_for(sys.argv[1:]))
