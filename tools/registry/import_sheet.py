"""ONE-TIME full import of the online sheet "Glootnu Creator Order" before it becomes publish-only (the user 16 Nov 2026).

  python import_sheet.py          read every tab (values + formulas), save a raw snapshot, rebuild data/orders.csv
                                  from Sheet1 with ALL its columns, and compare every tab with the local files
Writes: data/sheet_snapshot/<tab>.csv (raw, as-is), data/orders.csv, data/import_report.json. Never writes the sheet.
"""
import csv
import datetime as dt
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import creators_lib as cl

ROOT = cl.ROOT
OS = ROOT / "tools" / "order_status"
SNAP = cl.DATA / "sheet_snapshot"


def url_of(cell):
    m = re.search(r'HYPERLINK\("([^"]+)"', cell or "", re.I)
    return m.group(1) if m else ""


def label_of(cell):
    m = re.search(r'HYPERLINK\("[^"]*"\s*[,;]\s*"([^"]*)"', cell or "", re.I)
    return m.group(1) if m else (cell or "")


def handle_of(cell):
    m = re.search(r"instagram\.com/([^/\"?#]+)", cell or "")
    return (m.group(1) if m else (cell or "").strip().lstrip("@")).lower()


def main():
    sys.path.insert(0, str(OS))
    import check_orders as co
    import gspread
    cfg = json.loads(co.CONFIG.read_text())
    book = gspread.service_account(filename=str(OS / cfg["service_account_file"])).open_by_url(cfg["sheet_url"])
    SNAP.mkdir(parents=True, exist_ok=True)
    tabs = {}
    for ws in book.worksheets():
        vals = ws.get_all_values(value_render_option="FORMULA")
        tabs[ws.title] = vals
        with (SNAP / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', ws.title)}.csv").open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(vals)
    rep = {"read_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
           "tabs": {t: {"rows": max(0, len(v) - 1), "cols": len(v[0]) if v else 0} for t, v in tabs.items()}}

    # orders.csv from Sheet1 with every column (row number kept: the stories/posts tabs still align by it)
    s1 = tabs.get("Main sheet") or tabs["Sheet1"]   # online tab renamed 24 Nov
    h = [x.strip().lower() for x in s1[0]]
    g = lambda r, name: r[h.index(name)] if name in h and h.index(name) < len(r) else ""
    orders = []
    for i, r in enumerate(s1[1:], start=2):
        if not any(str(x).strip() for x in r):
            continue
        cid = str(g(r, "creator id")).strip() or cl.get_creator_id(str(g(r, "email")), source="import_sheet")
        dcell = str(g(r, "delivery date"))
        orders.append({"creator_id": cid, "sheet_row": i, "name": label_of(str(g(r, "profile link"))),
                       "saral_profile": url_of(str(g(r, "profile link"))), "instagram": handle_of(str(g(r, "ig link"))),
                       "email": str(g(r, "email")).strip().lower(), "products": g(r, "product name"),
                       "order_status": g(r, "status"), "last_updated": g(r, "last updated time"),
                       "delivered_at": label_of(dcell) if "HYPERLINK" in dcell.upper() else dcell,
                       # The user 18 Nov: "Tracking link" column first (order tool, saved whenever found), else the
                       # link inside the delivery-date cell
                       "tracking_link": url_of(str(g(r, "tracking link"))) or url_of(dcell)})
    cols = ["creator_id", "sheet_row", "name", "saral_profile", "instagram", "email", "products", "order_status",
            "last_updated", "delivered_at", "tracking_link"]
    tmp = cl.FILES["orders"].with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(orders)
    tmp.replace(cl.FILES["orders"])
    # The user 18 Nov: the handle reaches creators.csv ONLY through set_handle_from_saral, from the Sheet1 IG LINK
    # (the order tool reads that link from her Saral profile)
    cl.set_handles_from_saral([{"creator_id": o["creator_id"], "email": o["email"], "source": "order-sheet",
                                "instagram_url": str(g(r, "ig link"))}
                               for o, r in zip(orders, [r for r in s1[1:] if any(str(x).strip() for x in r)])
                               if cl.ig_from_link(str(g(r, "ig link")))])
    by_row = {o["sheet_row"]: o["creator_id"] for o in orders}
    rep["orders"] = {"rows": len(orders), "with_tracking_link": sum(1 for o in orders if o["tracking_link"]),
                     "with_last_updated": sum(1 for o in orders if o["last_updated"])}

    # compare the tracker tabs (aligned to Sheet1 by row) with the local per-item files
    d = cl.load_all()
    mism = []

    def cmp(tab, col, local_fn, label):
        v = tabs.get(tab) or []
        if not v:
            return
        hh = [x.strip().lower() for x in v[0]]
        if col.lower() not in hh:
            mism.append({"tab": tab, "problem": f"column '{col}' missing"})
            return
        ci = hh.index(col.lower())
        for i, r in enumerate(v[1:], start=2):
            cid = by_row.get(i)
            sheet_n = int(str(r[ci]).strip() or 0) if ci < len(r) and str(r[ci]).strip().isdigit() else 0
            if not cid:
                if sheet_n:
                    mism.append({"tab": tab, "row": i, "problem": f"{label} {sheet_n} on a row with no order/creator"})
                continue
            # tab row's IG must match Sheet1 row's creator (row alignment check)
            ig = handle_of(str(r[1])) if len(r) > 1 else ""
            o_ig = next((o["instagram"] for o in orders if o["sheet_row"] == i), "")
            if ig and o_ig and ig != o_ig:
                mism.append({"tab": tab, "row": i, "problem": f"row misaligned: tab @{ig} vs Sheet1 @{o_ig}"})
            local_n = local_fn(cid)
            if sheet_n != local_n:
                mism.append({"tab": tab, "row": i, "creator_id": cid, "instagram": o_ig,
                             "problem": f"{label}: sheet {sheet_n} vs local {local_n}"})
    cnt = lambda key, dec: (lambda cid: sum(1 for x in d[key] if x.get("creator_id") == cid and x.get("decision") == dec))
    own = lambda cid: sum(1 for x in d["stories"] if x.get("creator_id") == cid and x.get("decision") == "gloot" and not x.get("reshare"))
    rsh = lambda cid: sum(1 for x in d["stories"] if x.get("creator_id") == cid and x.get("decision") == "gloot" and x.get("reshare"))
    cmp("Creator stories", "Story count", own, "stories")
    cmp("Creator stories", "Reshares", rsh, "reshares")
    cmp("Glootgirl reposts", "Repost count", cnt("stories", "repost"), "reposts")
    cmp("Creator posts", "Posts", cnt("posts", "gloot"), "posts")
    pers = tabs.get("Personalization") or []
    rep["personalization"] = {"sheet_rows": max(0, len(pers) - 1), "local_rows": len(d["personalization"])}
    rep["mismatches"] = mism
    (cl.DATA / "import_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"IMPORT {len(tabs)} tabs snapshotted | orders {len(orders)} (tracking links {rep['orders']['with_tracking_link']}) | "
          f"personalization sheet {rep['personalization']['sheet_rows']} vs local {rep['personalization']['local_rows']} | "
          f"mismatches {len(mism)}")


if __name__ == "__main__":
    main()
