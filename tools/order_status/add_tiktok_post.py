"""Add a creator's TikTok post by hand (the user 27 Nov: the post tracker reads Instagram only; Clara C120, Lutfiya C024).
Only on the user's word ("she posted on TikTok: <link>"). Local files + Drive only, never Saral or the online sheet.

  python tools/order_status/add_tiktok_post.py C024 https://www.tiktok.com/@x/video/123          dry run (reads, writes nothing)
  python tools/order_status/add_tiktok_post.py C024 https://www.tiktok.com/@x/video/123 --apply

1. tikwm mirror (TikTok is blocked on this machine): caption, date, likes + the video file.
2. The caption must mention Gloot (gloot / @gloot / @glootgirl / #gloot) - else STOP (the user decides; never guessed).
3. Saves reports/story_proof/<handle>/<handle>_<date>_<id>_post.mp4 (+ .json), adds the post to her row of the local
   "Creator posts" tab (data/posts_tab.csv) + post_seen.json, recounts the row, uploads the video to Drive.
4. creators.csv status -> posted, FORWARD only (never over posted / affiliate_* / declined / dormant / issue).
"""
import datetime as dt, json, pathlib, re, shutil, sys, urllib.parse
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools/reference_videos")); sys.path.insert(0, str(ROOT / "tools/sathi"))
import fetch_reference as fr
import post_check as pc, story_check as sc, check_orders as co
import saral_core as score

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
GLOOT = re.compile(r"gloot", re.I)
KEEP = ("posted", "affiliate_", "declined", "dormant", "issue")


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    cid, url, apply = a[0].upper(), a[1].split("?")[0], "--apply" in a
    if not re.match(r"https://www\.tiktok\.com/@[^/]+/video/\d+$", url):
        sys.exit("STOP: not a TikTok video link")
    facts = score.local_facts()
    c = facts.get(cid) or sys.exit(f"STOP: {cid} not in creators.csv")
    orders = {r["creator_id"]: r for r in score.read_csv("orders.csv")}
    row = int((orders.get(cid) or {}).get("sheet_row") or 0) or sys.exit(f"STOP: {cid} has no order row")
    tab = pc.PostTab(None, not apply)
    rv = tab.row(row)
    ig = co.label_from_cell(rv[1]) if len(rv) > 1 else ""
    handle = (ig.lstrip("@") or c["email"].split("@")[0]).strip()
    meta = fr.get_json("https://www.tikwm.com/api/?hd=1&url=" + urllib.parse.quote(url, safe=""))
    if meta.get("code") != 0:
        sys.exit("STOP: tikwm error: " + str(meta.get("msg")))
    d = meta["data"]
    posted = dt.datetime.fromtimestamp(d["create_time"], dt.timezone.utc)
    info = {"id": d["id"], "title": d.get("title"), "author": (d.get("author") or {}).get("unique_id"),
            "posted_utc": posted.isoformat(), "duration": d.get("duration"), "plays": d.get("play_count"),
            "likes": d.get("digg_count"), "comments": d.get("comment_count"), "url": url}
    print(f"{cid} {c['name']} | row {row} | {handle}")
    print(f"TikTok @{info['author']} | {posted.astimezone(IST):%d %b %Y %I:%M%p} IST | {info['duration']}s | "
          f"{info['plays']} plays, {info['likes']} likes")
    print("caption:", (info["title"] or "")[:300])
    if not GLOOT.search(info["title"] or ""):
        sys.exit("STOP: the caption doesn't mention Gloot - check the video and tell me whether it counts")
    tagged = bool(re.search(r"@\s*gloot", info["title"] or "", re.I))
    if any(d["id"] in x for x in tab.cells(row)):
        print("already in her posts row - nothing to add")
    if not apply:
        print(f"DRY RUN: would add it as a counted video ({'tagged' if tagged else 'not tagged'}), save + upload the video, "
              f"status {c['status']} -> {'posted' if not c['status'].startswith(KEEP) else c['status'] + ' (kept)'}")
        return
    out = ROOT / "reports/story_proof" / handle
    out.mkdir(parents=True, exist_ok=True)
    mp4 = out / f"{handle}_{posted.astimezone(IST):%Y-%m-%d_%I%M%p}_{d['id']}_post.mp4"
    if not mp4.exists():
        for src in (d.get("hdplay"), d.get("play")):
            if src:
                src = "https://www.tikwm.com" + src if src.startswith("/") else src
                try:
                    if fr.download(src, mp4) > 100000:
                        break
                except Exception as e:
                    print("download failed:", e)
    if not mp4.exists():
        sys.exit("STOP: video not downloaded - nothing written")
    (out / f"tiktok_{d['id']}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    shot = mp4.with_suffix(".png")                 # the stories site needs a still for every post (27 Nov)
    if not shot.exists():
        import subprocess
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "2", "-i", str(mp4), "-frames:v", "1", str(shot)])
    seen = sc.load_json(pc.SEEN, {})
    rec = {"decision": "gloot", "handle": handle, "row": row, "code": d["id"], "id": d["id"], "posted": info["posted_utc"],
           "kind": "video", "pinned": False, "tagged": tagged, "caption": info["title"], "likes": info["likes"] or 0,
           "comments": info["comments"] or 0, "url": url, "platform": "tiktok", "shot": str(shot) if shot.exists() else "", "orig": [str(mp4)],
           "proof": f"TikTok, added by hand on the user's word {dt.date.today():%d %b} (add_tiktok_post.py)"}
    try:
        if sc.DRIVE_TOKEN.exists():
            rec["drive"] = sc.Drive().upload(mp4, handle)
    except Exception as e:
        print(f"Drive upload failed ({type(e).__name__}): video kept locally only")
    seen[d["id"]] = rec
    cells = tab.cells(row)
    if not any(d["id"] in x for x in cells):
        tab.set(row, pc.POST_FIRST + len(cells), co.hyperlink(url, pc.post_label(rec, tagged)))
    pc.recount(tab, seen)
    tab.save()
    pathlib.Path(pc.SEEN).write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    if not c["status"].startswith(KEEP):
        score.set_status(cid, "posted", f"posted TikTok {url} ({posted.astimezone(IST):%d %b}; add_tiktok_post.py on the user's word)")
    print(f"DONE: video {mp4.name} | Drive {rec.get('drive', '-')} | posts row: {tab.row(row)[3:10]} | "
          f"status {'posted' if not c['status'].startswith(KEEP) else c['status'] + ' (kept)'}")


if __name__ == "__main__":
    main()
