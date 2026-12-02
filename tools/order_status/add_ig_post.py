"""Add ONE Instagram post by hand (the user 27 Nov: Nicola C123 posted from her second account, so the tracker, which reads
the account on her row, never saw it). Only on the user's word ("she posted: <link>"). Read-only on Instagram (the
tracker's own session), local files + Drive only, never Saral or the online sheet.

  python tools/order_status/add_ig_post.py C123 https://www.instagram.com/p/CODE/            dry run
  python tools/order_status/add_ig_post.py C123 https://www.instagram.com/p/CODE/ --apply

Saves screenshot + original file(s) + frame strip in reports/story_proof/<handle on her row>/, adds the post to her row
of the local "Creator posts" tab + post_seen.json, recounts, uploads to Drive, creators.csv status -> posted (forward
only). The caption / tags must mention Gloot, else STOP (the user decides).
"""
import datetime as dt, json, pathlib, re, sys
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools/sathi"))
import post_check as pc, story_check as sc, check_orders as co
import saral_core as score
from playwright.sync_api import sync_playwright

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KEEP = ("posted", "affiliate_", "declined", "dormant", "issue")


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    cid, apply = a[0].upper(), "--apply" in a
    m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reels?)/([A-Za-z0-9_-]+)", a[1])
    code = m.group(1) if m else sys.exit("STOP: not an Instagram post link")
    c = score.local_facts().get(cid) or sys.exit(f"STOP: {cid} not in creators.csv")
    orders = {r["creator_id"]: r for r in score.read_csv("orders.csv")}
    row = int((orders.get(cid) or {}).get("sheet_row") or 0) or sys.exit(f"STOP: {cid} has no order row")
    tab = pc.PostTab(None, not apply)
    rv = tab.row(row)
    handle = (co.label_from_cell(rv[1]) if len(rv) > 1 else "").lstrip("@").strip() or sys.exit("STOP: no IG handle on her row")
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(sc.IG_SESSION), viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        col = sc.Collector(page)
        page.goto(pc.post_url(code), wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if "accounts/login" in page.url:
            sys.exit("STOP: Instagram session expired - run ig_login.py")
        col.add_page_scripts(page)
        raw = []
        for blob in col.blobs:
            pc._walk(blob, raw)
        owner = next((o["user"].get("username") for o in raw if o.get("code") == code), None)
        if not owner:
            page.wait_for_timeout(3000); col.add_page_scripts(page)
            for blob in col.blobs:
                pc._walk(blob, raw)
            owner = next((o["user"].get("username") for o in raw if o.get("code") == code), None)
        post = next((x for x in pc.grid_posts(col.blobs, (owner or "").lower()) if x["code"] == code), None) if owner else None
        if not post:
            sys.exit("STOP: could not read the post data")
        text = " ".join([post["caption"]] + post["usertags"] + post["coauthors"] + post["sponsors"])
        tagged = any(t in pc.TARGETS for t in post["usertags"] + post["coauthors"] + post["sponsors"]) or \
            bool(re.search(r"@(glootgirl|glootnu)\b", post["caption"], re.I))
        print(f"{cid} {c['name']} | row {row} ({handle}) | post by @{owner} | {post['posted'].astimezone(IST):%d %b %Y %I:%M%p} IST | "
              f"{post['kind']} | {post['likes']} likes | tags {post['usertags']} | tagged Gloot: {tagged}")
        print("caption:", post["caption"][:300])
        if not re.search(r"gloot", text, re.I):
            sys.exit("STOP: no Gloot in caption/tags - check the post and tell me whether it counts")
        if any(code in x for x in tab.cells(row)):
            print("already in her posts row")
        if not apply:
            print(f"DRY RUN: would add it as a counted {post['kind']} ({'tagged' if tagged else 'not tagged'}), "
                  f"status {c['status']} -> {'posted' if not c['status'].startswith(KEEP) else c['status'] + ' (kept)'}")
            b.close(); return
        out = ROOT / "reports/story_proof" / handle
        base = out / f"{handle}_{post['posted'].astimezone(IST):%Y-%m-%d_%I%M%p}_{code}_post.png"
        pc.shoot_post(page, code, base)
        files = pc.save_originals(ctx, post, base)
        strip = pc.frame_strip(files, base.with_name(base.stem + "_frames.jpg")) if files else None
        b.close()
    seen = sc.load_json(pc.SEEN, {})
    rec = {"decision": "gloot", "handle": handle, "row": row, "code": code, "id": code, "posted": post["posted"].isoformat(),
           "kind": post["kind"], "pinned": post["pinned"], "tagged": tagged, "caption": post["caption"], "likes": post["likes"] or 0,
           "comments": post["comments"] or 0, "url": pc.post_url(code), "shot": str(base), "orig": files,
           "owner": owner, "proof": f"added by hand on the user's word {dt.date.today():%d %b} (add_ig_post.py; posted from @{owner})"}
    if strip:
        rec["frames"] = strip
    try:
        if sc.DRIVE_TOKEN.exists():
            d = sc.Drive()
            rec["drive"] = [d.upload(pathlib.Path(f), handle) for f in [str(base)] + files]
    except Exception as e:
        print(f"Drive upload failed ({type(e).__name__}): kept locally only")
    seen[code] = rec
    cells = tab.cells(row)
    if not any(code in x for x in cells):
        tab.set(row, pc.POST_FIRST + len(cells), co.hyperlink(pc.post_url(code), pc.post_label(rec, tagged)))
    pc.recount(tab, seen)
    tab.save()
    pathlib.Path(pc.SEEN).write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    if not c["status"].startswith(KEEP):
        score.set_status(cid, "posted", f"posted {pc.post_url(code)} from her 2nd account @{owner} (add_ig_post.py on the user's word)")
    print(f"DONE: {len(files)} file(s) + screenshot | Drive {len(rec.get('drive') or [])} | posts row: {tab.row(row)[3:10]} | "
          f"status {'posted' if not c['status'].startswith(KEEP) else c['status'] + ' (kept)'}")


if __name__ == "__main__":
    main()
