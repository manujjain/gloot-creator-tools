"""THE publisher (the user 16 Nov 2026): the ONLY thing allowed to write the online sheet "Glootnu Creator Order".
It COPIES existing local data (data/*.csv) to the tabs. It never creates, fixes, decides or deletes data.
Runs only at the end of the user's "Check posted" click, or when the user explicitly asks (knowledge/rules/data-ownership.md).

  python publish_sheet.py                 dry run: shows what each tab would get (default, writes nothing)
  python publish_sheet.py --apply         copy to the tabs it currently publishes (see TABS)
  python publish_sheet.py --apply --only Creators,Personalization

Tabs it publishes now (the rest are still written by their old tools until Browser Automation switches them):
  Creators         <- data/creators.csv (+ order status, delivered, products from data/orders.csv; Saral stage)
  Personalization  <- data/personalization.csv (+ name, Instagram, stage from data/creators.csv)
  Sheet1 col H     <- Creator ID (fills EMPTY cells only, matched by email then Instagram; never edits an existing ID)
  Sheet1 A-H       <- new order rows at the bottom (first 8 local columns only) + status / last updated / delivery
                      date cells of existing rows (publish_sheet1_new_rows)
  Sheet1 col I     <- "Sathi status" (sheet1_sathi, from data/sathi_affiliates.csv)
  Sheet1 col J     <- "Tracking link" (sheet1_tracking, the user 18 Nov): copied from the LAST column of the local Sheet1
                      (data/sheet1_tab.csv "Tracking link", written by the order tool). Only J, only changed cells,
                      never blanked, never A-I; a row is skipped (reported) if its email / Creator ID differ.
  Creator posts    <- data/posts_tab.csv (the post tracker's LOCAL tab, tools/order_status/local_tab.py). Row-aligned
                      with Sheet1, so: changed cells + new rows at the bottom only; never clears, never moves, inserts
                      or deletes rows, never blanks a cell. Stops (writing nothing) if a row's Creator ID differs from
                      Sheet1 column H on that row, if the headers differ, or if the online tab has data the local copy
                      lacks. The dry run reads the tab to show exactly which cells would change.
Safety: stops if a local file is unreadable or empty, or if Sheet1's headers changed; never touches other tabs/columns.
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
RQ = ROOT / "tools" / "learning" / "reply_queue"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SHEET1_HEAD = ["profile link", "ig link", "product name", "status", "last updated time", "delivery date", "email", "creator id"]


def stop(msg):
    sys.exit(f"PUBLISH STOPPED: {msg}")


def ig(h):
    return f'=HYPERLINK("https://www.instagram.com/{h}/","@{h}")' if h else ""


def sathi_status():
    """creator_id -> (Sathi status, checked at) from data/sathi_affiliates.csv (written only by tools/sathi/sathi_read.py)."""
    f = ROOT / "data" / "sathi_affiliates.csv"
    out = {}
    if f.exists():
        with f.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r.get("creator_id"):
                    out[r["creator_id"]] = ((r.get("sathi_status") or "").capitalize(), r.get("checked_at") or "")
    return out


def creators_tab(d):
    live = json.loads((RQ / "live_stamps.json").read_text(encoding="utf-8")).get("threads", {}) if (RQ / "live_stamps.json").exists() else {}
    stage = {}
    for v in live.values():
        e = (v.get("email") or "").lower()
        if e and (e not in stage or (v.get("her_last") or "") > stage[e][1]):
            stage[e] = (v.get("stage") or "", v.get("her_last") or "")
    orders = {}
    for o in d["orders"]:
        orders[o["creator_id"]] = o
    now = dt.datetime.now(IST).strftime("%d %b %H:%M IST")
    out = [["Creator ID", "Name", "Instagram", "Email", "Our status", "Order status", "Delivered", "Products",
            "Saral stage", "Last contact", "Published", "Sathi status", "Sathi checked on"]]
    sathi = sathi_status()
    for cid, r in sorted(d["creators"].items(), key=lambda x: int(x[0][1:])):
        o = orders.get(cid, {})
        out.append([cid, r["name"], ig(r["handle"].strip().lstrip("@")), r["email"], r["status"],
                    o.get("order_status") or "not shipped", r["delivered_date"] or o.get("delivered_at", ""),
                    o.get("products", ""), stage.get(r["email"].strip().lower(), ("", ""))[0],
                    r["last_contact_date"], now, *sathi.get(cid, ("", ""))])
    return out


def personalization_tab(d):
    out = [["Creator ID", "Creator", "Instagram", "Stage", "Option", "Personalization", "Source", "Source date",
            "Source link / file", "Noted on", "Product line", "Picked by the user"]]
    for p in sorted(d["personalization"], key=lambda x: (int(x["creator_id"][1:]), int(x.get("option") or 0))):
        c = d["creators"].get(p["creator_id"], {})
        src = p.get("source", "")
        link = f'=HYPERLINK("{src}","open")' if src.startswith("http") else pathlib.Path(src).name
        out.append([p["creator_id"], c.get("name", ""), ig((c.get("handle") or "").strip().lstrip("@")), c.get("status", ""),
                    p.get("option", ""), p.get("line", ""), p.get("source_type", ""), p.get("source_date", ""), link,
                    p.get("noted_at", ""), p.get("product_line", ""), ""])
    return out


MAIN_TAB = "Main sheet"   # online name of the orders tab (the user 24 Nov: renamed from "Sheet1"); local name stays "Sheet1"
NEVER_WRITE = {"Paid partnership"}   # HARD (the user 24 Nov): publisher never writes it; only paid_partnership.py on his explicit command
ROW_TABS = ["Creator posts", "Creator stories", "Glootgirl reposts"]   # row-aligned with Sheet1: published cell by cell, never cleared


def aligned_changes(name, local_vals, local_ids, live, sheet1):
    """-> (updates [(row, col, value)], new_rows, problems). live / sheet1 = cell values of the online tabs
    (FORMULA render). Pure: reads nothing, writes nothing."""
    problems, updates = [], []
    sv = lambda x: "" if x is None else str(x)
    head1 = [sv(h).strip().lower() for h in (sheet1[0] if sheet1 else [])]
    if "creator id" not in head1:
        return [], 0, ["Sheet1 has no 'Creator ID' column"]
    ci = head1.index("creator id")
    trim = lambda row: (lambda v: v[:max([i + 1 for i, x in enumerate(v) if x.strip()] or [0])])([sv(x) for x in row])
    # 17 Nov: trailing EMPTY header cells (the post columns "Posts ->", "", "", ...) are not headers: ignore them
    if live and trim(live[0]) != trim(local_vals[0]) and any(sv(x).strip() for x in live[0]):
        return [], 0, [f"{name}: headers differ (online {live[0][:len(local_vals[0])]} vs local {local_vals[0]}): not published"]
    for r in range(2, len(local_vals) + 1):
        loc = [sv(x) for x in local_vals[r - 1]]
        if not any(x.strip() for x in loc):
            continue
        want = sv(sheet1[r - 1][ci]).strip() if r <= len(sheet1) and len(sheet1[r - 1]) > ci else ""
        have = (local_ids[r - 1] if r - 1 < len(local_ids) else "").strip()
        if not want or have != want:
            problems.append(f"{name} row {r}: local Creator ID '{have}' vs Sheet1 column H '{want}'")
            continue
        on = [sv(x) for x in live[r - 1]] if r <= len(live) else []
        for c in range(1, max(len(loc), len(on)) + 1):
            a = loc[c - 1] if c <= len(loc) else ""
            b = on[c - 1] if c <= len(on) else ""
            if a == b or (a.startswith("'") and a[1:] == b):   # '12 Nov is stored as text 12 Nov online: same value
                continue
            if not a.strip() and b.strip():
                problems.append(f"{name} row {r} col {c}: the online tab has data the local copy lacks: not blanked")
                continue
            updates.append((r, c, a))
    new_rows = sum(1 for r in range(len(live) + 1, len(local_vals) + 1) if any(str(x).strip() for x in local_vals[r - 1]))
    return updates, new_rows, problems


def publish_rows(book, name, apply):
    """Row-aligned tab: read the online tab + Sheet1, compare with the local copy, write only the changed cells."""
    sys.path.insert(0, str(OS))
    import local_tab
    import gspread.utils as gu
    local_vals, local_ids = local_tab.load(name)
    if len(local_vals) < 2:
        stop(f"{name}: local copy {local_tab.path(name)} is empty: refusing to publish")
    ws = book.worksheet(name)
    live = ws.get_all_values(value_render_option="FORMULA")
    sheet1 = book.worksheet(MAIN_TAB).get_all_values(value_render_option="FORMULA")
    updates, new_rows, problems = aligned_changes(name, local_vals, local_ids, live, sheet1)
    if problems:
        print(f"  {name}: NOT published, {len(problems)} problem(s):", *problems[:20], sep="\n    ")
        return False
    print(f"  {name}: {len(updates)} changed cell(s), {new_rows} new row(s) at the bottom"
          + "".join(f"\n    {gu.rowcol_to_a1(r, c)} <- {v[:90]}" for r, c, v in updates[:15]))
    if apply and updates:
        if len(local_vals) > ws.row_count:
            ws.add_rows(len(local_vals) - ws.row_count)
        width = max(c for _, c, _ in updates)
        if width > ws.col_count:
            ws.add_cols(width - ws.col_count)
        ws.batch_update([{"range": gu.rowcol_to_a1(r, c), "values": [[v]]} for r, c, v in updates], value_input_option="USER_ENTERED")
    return True


def publish_sheet1_new_rows(book, apply):
    """The user 18 Nov: copy the order tool's NEW Sheet1 rows (data/sheet1_tab.csv rows below the online tab's last row)
    to the bottom of the online Sheet1. Never changes, moves or deletes an existing online row. Stops (writing nothing)
    if the headers differ or any existing online row's email / Creator ID differs from the local row with that number.
    Existing rows whose cells differ locally are only counted (not written)."""
    sys.path.insert(0, str(OS))
    import local_tab
    import gspread.utils as gu
    local_vals, _ = local_tab.load("Sheet1")
    if len(local_vals) < 2:
        stop("Sheet1: local copy is empty: refusing to publish")
    ws = book.worksheet(MAIN_TAB)
    live = ws.get_all_values(value_render_option="FORMULA")
    sv = lambda x: "" if x is None else str(x).strip()
    trim = lambda row: (lambda v: v[:max([i + 1 for i, x in enumerate(v) if x] or [0])])([sv(x) for x in row])
    N = len(SHEET1_HEAD)        # columns A-H are the order tool's; column I "Sathi status" is filled by sheet1_sathi()
    # Only the first N (8) columns are compared/copied: the local extra column "Tracking link" (local column I) never
    # reaches online column I; it goes to online J through sheet1_tracking().
    if trim(live[0][:N]) != trim(local_vals[0][:N]):
        print(f"  Sheet1: NOT published, headers differ (online {trim(live[0][:N])} vs local {trim(local_vals[0][:N])})")
        return False
    head = [h.lower() for h in trim(live[0][:N])]
    ie, ic = head.index("email"), head.index("creator id")
    problems, differ, cells = [], 0, []
    # The user 18 Nov: on existing rows only the order tool's delivery columns are updated (cell by cell, never blanked)
    upd_cols = [head.index(c) for c in ("status", "last updated time", "delivery date") if c in head]
    same = lambda a, b: a == b or (a.startswith("'") and a[1:] == b)
    for r in range(2, len(live) + 1):
        on = [sv(x) for x in live[r - 1][:N]]
        if not any(on):
            continue
        loc = [sv(x) for x in local_vals[r - 1][:N]] if r <= len(local_vals) else []
        g = lambda v, i: v[i] if i < len(v) else ""
        if g(on, ie).lower() != g(loc, ie).lower() or (g(on, ic) and g(on, ic) != g(loc, ic)):
            problems.append(f"row {r}: online {g(on, ie)} {g(on, ic)} vs local {g(loc, ie)} {g(loc, ic)}")
        elif trim(on) != trim(loc):
            for c in upd_cols:
                if g(loc, c) and not same(g(loc, c), g(on, c)):
                    cells.append((r, c + 1, g(loc, c)))
            if any(not same(g(loc, i), g(on, i)) for i in range(max(len(loc), len(on))) if i not in upd_cols):
                differ += 1
    if problems:
        print(f"  Sheet1: NOT published, {len(problems)} row(s) don't line up:", *problems[:15], sep="\n    ")
        return False
    new = [[sv(x) for x in row[:N]] for row in local_vals[len(live):] if any(sv(x) for x in row)]
    print(f"  Sheet1: {len(new)} new row(s) at the bottom (rows {len(live) + 1}-{len(live) + len(new)}); "
          f"{len({r for r, _, _ in cells})} row(s) get delivery updates ({len(cells)} cells); "
          f"{differ} row(s) differ in other columns (not written)"
          + "".join(f"\n    ~ {gu.rowcol_to_a1(r, c)} <- {v[:60]}" for r, c, v in cells[:90])
          + "".join(f"\n    + {r[ie]} {r[ic]}" for r in new[:25]))
    if apply and cells:
        ws.batch_update([{"range": gu.rowcol_to_a1(r, c), "values": [[v]]} for r, c, v in cells],
                        value_input_option="USER_ENTERED")
    if apply and new:
        if len(live) + len(new) > ws.row_count:
            ws.add_rows(len(live) + len(new) - ws.row_count)
        ws.update(values=new, range_name=gu.rowcol_to_a1(len(live) + 1, 1), value_input_option="USER_ENTERED")
    return True


def sheet1_sathi(book, apply):
    """The user 18 Nov: online Sheet1 column I "Sathi status" (Active / New) by the row's Creator ID (column H), from
    data/sathi_affiliates.csv. Writes ONLY column I (changed cells + the header); never A-H, never moves/deletes rows."""
    import gspread.utils as gu
    st = sathi_status()
    ws = book.worksheet(MAIN_TAB)
    live = ws.get_all_values(value_render_option="FORMULA")
    sv = lambda x: "" if x is None else str(x).strip()
    g = lambda v, i: sv(v[i]) if i < len(v) else ""
    head = [g(live[0], i).lower() for i in range(len(SHEET1_HEAD))]
    if head != SHEET1_HEAD:
        print(f"  Sheet1 column I: NOT published, headers changed {head}")
        return False
    col, cells = len(SHEET1_HEAD) + 1, []
    if g(live[0], col - 1) != "Sathi status":
        if g(live[0], col - 1):
            print(f"  Sheet1 column I: NOT published, I1 already holds '{g(live[0], col - 1)}'")
            return False
        cells.append((1, col, "Sathi status"))
    for r in range(2, len(live) + 1):
        cid = g(live[r - 1], col - 2)
        want = st.get(cid, ("", ""))[0] if cid else ""
        if want != g(live[r - 1], col - 1) and (want or g(live[r - 1], col - 1)):
            cells.append((r, col, want))
    print(f"  Sheet1 column I (Sathi status): {len(cells)} cell(s) to write"
          + "".join(f"\n    {gu.rowcol_to_a1(r, c)} <- {v}" for r, c, v in cells[:12]))
    if apply and cells:
        if col > ws.col_count:
            ws.add_cols(col - ws.col_count)
        ws.batch_update([{"range": gu.rowcol_to_a1(r, c), "values": [[v]]} for r, c, v in cells], value_input_option="RAW")
    return True


TRACK_HEAD = "Tracking link"        # online Sheet1 column J (the user 18 Nov); local: last column of data/sheet1_tab.csv
TRACK_COL = 10                      # J


def sheet1_tracking_cells(local_vals, live):
    """-> (cells [(row, col, value)], problems [..], kept). Pure: compares the local Sheet1 "Tracking link" column with
    online column J, row by row (row N = row N). A row is only written when its email (G) and Creator ID (H) agree
    with the local row of that number. Never blanks a J cell (local empty -> kept, counted)."""
    sv = lambda x: "" if x is None else str(x).strip()
    g = lambda v, i: sv(v[i]) if i < len(v) else ""
    head_on = [g(live[0], i).lower() for i in range(len(SHEET1_HEAD))] if live else []
    if head_on != SHEET1_HEAD:
        return [], [f"online Sheet1 headers changed {head_on}"], 0
    lh = [sv(x).lower() for x in local_vals[0]]
    if TRACK_HEAD.lower() not in lh:
        return [], [], 0                      # nothing to copy yet (order tool hasn't added the column)
    lt, le, lc = lh.index(TRACK_HEAD.lower()), lh.index("email"), lh.index("creator id")
    if lt < len(SHEET1_HEAD):
        return [], [f"local '{TRACK_HEAD}' is column {lt + 1}, expected after Creator ID"], 0
    j = TRACK_COL - 1
    cells, problems, kept = [], [], 0
    if g(live[0], j) != TRACK_HEAD:
        if g(live[0], j):
            return [], [f"J1 already holds '{g(live[0], j)}'"], 0
        cells.append((1, TRACK_COL, TRACK_HEAD))
    ie, ic = SHEET1_HEAD.index("email"), SHEET1_HEAD.index("creator id")
    for r in range(2, len(live) + 1):
        on = live[r - 1]
        if not any(sv(x) for x in on[:len(SHEET1_HEAD)]):
            continue
        loc = local_vals[r - 1] if r <= len(local_vals) else []
        want, have = g(loc, lt), g(on, j)
        if want == have:
            continue
        if not want:
            kept += 1                         # never blank an online cell
            continue
        if g(on, ie).lower() != g(loc, le).lower() or (g(on, ic) and g(on, ic) != g(loc, lc)):   # same rule as new_rows
            problems.append(f"row {r}: online {g(on, ie)} {g(on, ic)} vs local {g(loc, le)} {g(loc, lc)}")
            continue
        cells.append((r, TRACK_COL, want))
    return cells, problems, kept


def sheet1_tracking(book, apply):
    """The user 18 Nov: online Sheet1 column J "Tracking link" from the local Sheet1's last column (order tool).
    Writes ONLY column J (changed cells + the header J1 if empty); stops if J1 holds something else or any row doesn't
    line up. Never A-I, never moves/deletes rows, never blanks a cell."""
    sys.path.insert(0, str(OS))
    import local_tab
    import gspread.utils as gu
    local_vals, _ = local_tab.load("Sheet1")
    ws = book.worksheet(MAIN_TAB)
    live = ws.get_all_values(value_render_option="FORMULA")
    cells, problems, kept = sheet1_tracking_cells(local_vals, live)
    if problems:
        print(f"  Sheet1 column J (Tracking link): NOT published, {len(problems)} problem(s):", *problems[:15], sep="\n    ")
        return False
    print(f"  Sheet1 column J (Tracking link): {len(cells)} cell(s) to write"
          + (f"; {kept} online cell(s) kept (local empty, never blanked)" if kept else "")
          + "".join(f"\n    {gu.rowcol_to_a1(r, c)} <- {v[:90]}" for r, c, v in cells[:15]))
    if apply and cells:
        if TRACK_COL > ws.col_count:
            ws.add_cols(TRACK_COL - ws.col_count)
        ws.batch_update([{"range": gu.rowcol_to_a1(r, c), "values": [[v]]} for r, c, v in cells],
                        value_input_option="USER_ENTERED")
    return True


PUB_LOG = HERE / "publish_log.json"          # the user 29 Nov: per tab, when it was last published (record only:
PUB_HISTORY = HERE / "publish_history.jsonl"  # NOTHING reads it - every publish still compares ALL local data)


def log_published(results):
    """results: {tab: (ok, detail)} of ONE --apply run. Latest per tab -> publish_log.json; every run appended to
    publish_history.jsonl. A tab that was NOT published keeps its previous 'last_published' time."""
    now = dt.datetime.now(IST).isoformat(timespec="seconds")
    try:
        log = json.loads(PUB_LOG.read_text(encoding="utf-8")) if PUB_LOG.exists() else {}
    except ValueError:
        log = {}
    for tab, (ok, detail) in results.items():
        e = log.get(tab, {})
        e["last_attempt"], e["last_attempt_result"] = now, ("published" if ok else "NOT published") + (f": {detail}" if detail else "")
        if ok:
            e["last_published"] = now
        log[tab] = e
    PUB_LOG.write_text(json.dumps(log, indent=1, ensure_ascii=False), encoding="utf-8")
    with PUB_HISTORY.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": now, "tabs": {t: {"ok": ok, "detail": d} for t, (ok, d) in results.items()}},
                            ensure_ascii=False) + "\n")


def main(apply=False, only=None):
    done = {}
    try:
        _main(apply, only, done)
    finally:
        if apply and done:                        # also when a later step stopped: what WAS written is recorded
            log_published(done)


def _main(apply, only, done):
    d = cl.load_all()
    if len(d["creators"]) < 100:
        stop(f"creators.csv has only {len(d['creators'])} rows: refusing to publish a near-empty copy")
    plan = {"Creators": creators_tab(d), "Personalization": personalization_tab(d)}
    # The user 19 Nov: the Weekly report tab is copied from the story tracker's local copy (data/weekly_tab.csv)
    sys.path.insert(0, str(OS))
    import local_tab
    wk = [[str(c) for c in r] for r in local_tab.load("Weekly report")[0]]
    if len(wk) >= 2 and wk[0] and wk[0][0].startswith("Week"):
        plan["Weekly report"] = wk
    if only:
        plan = {k: v for k, v in plan.items() if k in only}
    for k, v in plan.items():
        print(f"  {k}: {len(v) - 1} rows x {len(v[0])} cols")
    rows_tabs = [t for t in ROW_TABS if not only or t in only]
    if (only or set()) & NEVER_WRITE or set(plan) & NEVER_WRITE or set(rows_tabs) & NEVER_WRITE:
        stop("the Paid partnership tab is never written by the publisher (the user 24 Nov)")
    if not apply and not rows_tabs and only and "Sheet1" not in only:
        print("PUBLISH DRY RUN (nothing written). Sheet1 column H would be filled for empty cells only.")
        return
    sys.path.insert(0, str(OS))
    import check_orders as co
    import gspread
    import gspread.utils as gu
    cfg = json.loads(co.CONFIG.read_text())
    book = gspread.service_account(filename=str(OS / cfg["service_account_file"])).open_by_url(cfg["sheet_url"])
    if not only or "Sheet1" in only:             # new order rows first, so the row-aligned tabs line up with them
        done["Main sheet A-H (new rows + delivery cells)"] = (publish_sheet1_new_rows(book, apply), "")
        done["Main sheet col I (Sathi status)"] = (sheet1_sathi(book, apply), "")
        done["Main sheet col J (Tracking link)"] = (sheet1_tracking(book, apply), "")   # after the new rows, so their J cells line up
    for t in rows_tabs:                         # row-aligned tabs first: checked (and in a dry run only shown)
        done[t] = (publish_rows(book, t, apply), "")
    if not apply:
        print("PUBLISH DRY RUN (nothing written). Sheet1 column H would be filled for empty cells only.")
        return
    for name, rows in plan.items():
        if name in NEVER_WRITE:
            stop(f"{name!r} is never written by the publisher (the user 24 Nov)")
        try:
            ws = book.worksheet(name)
        except gspread.WorksheetNotFound:
            ws = book.add_worksheet(title=name, rows=max(400, len(rows) + 50), cols=len(rows[0]))
        ws.clear()
        ws.update(values=rows, range_name="A1", value_input_option="USER_ENTERED")
        ws.freeze(rows=1)
        done[name] = (True, f"{len(rows) - 1} rows rewritten")
    if not only or "Sheet1" in only:
        ws = book.worksheet(MAIN_TAB)
        vals = ws.get_all_values(value_render_option="FORMULA")
        head = [h.strip().lower() for h in vals[0]]
        if head[:len(SHEET1_HEAD)] != SHEET1_HEAD:
            stop(f"Sheet1 headers changed: {vals[0]}")
        by_e = {r["email"].strip().lower(): cid for cid, r in d["creators"].items() if r["email"].strip()}
        upd = []
        for i, v in enumerate(vals[1:], start=2):
            v = v + [""] * (8 - len(v))
            if str(v[7]).strip() or not any(str(x).strip() for x in v[:7]):
                continue
            m = re.search(r"instagram\.com/([^/\"?#]+)", str(v[1]))
            cid = by_e.get(str(v[6]).strip().lower())      # email only: never match by Instagram handle (the user 16 Nov)
            if cid:
                upd.append({"range": gu.rowcol_to_a1(i, 8), "values": [[cid]]})
        if upd:
            ws.batch_update(upd, value_input_option="RAW")
        print(f"  Sheet1 column H: filled {len(upd)} empty Creator ID cells")
        done["Main sheet col H (Creator ID, empty cells)"] = (True, f"{len(upd)} filled")
    print("PUBLISH APPLIED " + ", ".join(list(plan) + rows_tabs))


if __name__ == "__main__":
    a = sys.argv[1:]
    only = None
    if "--only" in a:
        only = set(a[a.index("--only") + 1].split(","))
    main(apply="--apply" in a, only=only)
