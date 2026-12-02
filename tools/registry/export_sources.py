"""Build the per-topic source files in data/ from the tools' current local records (the user 16 Nov 2026).
TRANSITION ONLY: once each tool writes its own file directly (Browser Automation), drop that part from here.

  python export_sources.py          rebuild data/orders.csv, stories.csv, posts.csv, personalization.csv

Every row gets its creator_id through creators_lib.get_creator_id (lookup; adds the creator only if truly missing).
"""
import csv
import glob
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import creators_lib as cl

ROOT = cl.ROOT
OS = ROOT / "tools" / "order_status"
RQ = ROOT / "tools" / "learning" / "reply_queue"
PERS = ROOT / "tools" / "learning" / "personalize"


def write(p, cols, rows):
    tmp = p.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(p)
    return len(rows)


def handle_of(url):
    return (url or "").rstrip("/").split("/")[-1].lstrip("@").lower()


def main():
    out = {}
    # tracking_link (the user 18 Nov): the "Tracking link" column (order tool, saved whenever found), else the link inside
    # the delivery-date cell. posted_index.json (below) already carries it the same way from the local Sheet1.
    # orders: from the local raw snapshot of Sheet1 (data/sheet_snapshot/Sheet1.csv, taken by import_sheet.py), which
    # has every column + the row number + column H Creator ID. Never matched by Instagram handle.
    import import_sheet as imp
    snap = list(csv.reader((cl.DATA / "sheet_snapshot" / "Sheet1.csv").open(encoding="utf-8", newline="")))
    h = [x.strip().lower() for x in snap[0]]
    g = lambda r, name: r[h.index(name)] if name in h and h.index(name) < len(r) else ""
    rows = []
    for i, r in enumerate(snap[1:], start=2):
        if not any(str(x).strip() for x in r):
            continue
        dcell = str(g(r, "delivery date"))
        rows.append({"creator_id": str(g(r, "creator id")).strip() or (cl.get_creator_id(str(g(r, "email")), source="orders export") or ""),
                     "sheet_row": i, "name": imp.label_of(str(g(r, "profile link"))), "saral_profile": imp.url_of(str(g(r, "profile link"))),
                     "instagram": imp.handle_of(str(g(r, "ig link"))), "email": str(g(r, "email")).strip().lower(),
                     "products": g(r, "product name"), "order_status": g(r, "status"), "last_updated": g(r, "last updated time"),
                     "delivered_at": imp.label_of(dcell) if "HYPERLINK" in dcell.upper() else dcell, "tracking_link": imp.url_of(str(g(r, "tracking link"))) or imp.url_of(dcell)})
    # FRESH source first: the Check posted copy (posted_index.json, refreshed on every click). The older raw snapshot
    # only fills fields the copy doesn't carry (last_updated, tracking_link, name) and rows the copy lacks.
    snap_by_cid = {r["creator_id"]: r for r in rows if r.get("creator_id")}
    pidx = json.loads((RQ / "posted_index.json").read_text(encoding="utf-8")) if (RQ / "posted_index.json").exists() else {}
    fresh = []
    for o in pidx.get("orders", []):
        cid = (o.get("creator_id") or "").strip() or (cl.get_creator_id(o.get("email"), source="orders export") or "")
        old = snap_by_cid.pop(cid, {})
        fresh.append({"creator_id": cid, "sheet_row": o.get("row") or old.get("sheet_row", ""),
                      "name": o.get("name") or old.get("name", ""), "saral_profile": o.get("profile_url") or old.get("saral_profile", ""),
                      "instagram": imp.handle_of(o.get("ig_url", "")) or old.get("instagram", ""), "email": (o.get("email") or "").lower(),
                      "products": o.get("products", ""), "order_status": o.get("status", ""),
                      "last_updated": o.get("last_updated") or old.get("last_updated", ""),
                      "delivered_at": o.get("delivered_at", ""), "tracking_link": o.get("tracking_link") or old.get("tracking_link", "")})
    if fresh:
        rows = fresh + list(snap_by_cid.values())
    out["orders"] = write(cl.FILES["orders"], cl.ORDER_COLS, rows)
    # trackers know the Sheet1 ROW of each creator; Sheet1 row -> Creator ID (column H) via orders.csv. Never by handle.
    row_cid = {}
    for o in cl._read(cl.FILES["orders"]):
        if o.get("sheet_row") and o.get("creator_id"):
            row_cid[int(o["sheet_row"])] = o["creator_id"]
    unmatched = set()

    def cid_r(v):
        cid = row_cid.get(int(v.get("row") or 0), "")
        if not cid:
            unmatched.add(v.get("handle", "?"))
        return cid
    seen = json.loads((OS / "story_seen.json").read_text(encoding="utf-8"))
    rows = [{"story_id": k, "creator_id": cid_r(v), "instagram": v.get("handle", ""), "posted": v.get("posted", ""),
             "decision": v.get("decision", ""), "tagged": v.get("tagged", ""), "reshare": v.get("reshare") or "", "mentions": " ".join(v.get("mentions") or []),
             "file": v.get("orig") or v.get("shot") or ""} for k, v in seen.items() if v.get("handle")]
    out["stories"] = write(cl.FILES["stories"], ["story_id", "creator_id", "instagram", "posted", "decision", "tagged",
                                                  "reshare", "mentions", "file"], rows)
    seen = json.loads((OS / "post_seen.json").read_text(encoding="utf-8"))
    rows = [{"post_code": k, "creator_id": cid_r(v), "instagram": v.get("handle", ""), "posted": v.get("posted", ""),
             "decision": v.get("decision", ""), "kind": v.get("kind", ""), "tagged": v.get("tagged", ""), "likes": v.get("likes", ""),
             "url": v.get("url", "")} for k, v in seen.items() if v.get("handle")]
    out["posts"] = write(cl.FILES["posts"], ["post_code", "creator_id", "instagram", "posted", "decision", "kind", "tagged",
                                              "likes", "url"], rows)
    # personalization.csv: written by the Personalization window itself (tools/learning/personalize/save_csv.py), not here.
    cl.fill_profiles()
    added, total = cl.propagate()                 # every creator gets an orders.csv row (the user 16 Nov)
    out["orders (+ creators without an order)"] = total
    print("EXPORT " + " | ".join(f"{k} {n} rows" for k, n in out.items())
          + (f" | NOT LINKED (no Sheet1 row with a Creator ID): {sorted(unmatched)}" if unmatched else ""))


if __name__ == "__main__":
    main()
