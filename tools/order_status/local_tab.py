"""Local copies of the tracker tabs (the user 16 Nov: "all trackers should write locally only, only publisher will write
to sheet that too when instructed"; knowledge/rules/data-ownership.md).

A tracker tab that lines up with Sheet1 BY ROW NUMBER (e.g. "Creator posts") lives in data/<name>.csv:
  - column 1 "creator_id": the Creator ID of that Sheet1 row (from data/orders.csv sheet_row -> creator_id; never by
    Instagram handle). Local only, never published: the publisher uses it to refuse a row that no longer matches.
  - the other columns: exactly the tab's cells (formulas as text, e.g. =HYPERLINK(...)), row 1 = the tab's header.
  File row N = sheet row N. The tracker reads and writes ONLY this file; tools/registry/publish_sheet.py copies it to
  the online tab (changed cells + new rows only) when the user tells it to.
"""
import csv
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
FILES = {"Creator posts": DATA / "posts_tab.csv",
         # The user 16 Nov: the story tracker and the delivered-orders checker write locally only too
         "Sheet1": DATA / "sheet1_tab.csv",               # orders (order tool); row N = sheet row N
         "Creator stories": DATA / "stories_tab.csv",     # story tracker, row N = Sheet1 row N
         "Glootgirl reposts": DATA / "reposts_tab.csv",   # story tracker, row N = Sheet1 row N
         "Weekly report": DATA / "weekly_tab.csv"}        # story tracker (not row-aligned; creator_id column unused)


def path(name):
    return FILES[name]


def ids_by_row():
    """Sheet1 row number -> Creator ID, from data/orders.csv (written from the Sheet1 copy; column H)."""
    out = {}
    p = DATA / "orders.csv"
    if p.exists():
        with p.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if str(r.get("sheet_row") or "").strip().isdigit() and (r.get("creator_id") or "").strip():
                    out[int(r["sheet_row"])] = r["creator_id"].strip()
    return out


def load(name, head=None):
    """-> (values, ids): values = list of rows (row 1 = header), cells as strings; ids = creator_id per row (row 1 = "").
    Missing file -> just the header (head), so a first run starts empty instead of failing."""
    p = path(name)
    if not p.exists():
        return ([list(head)] if head else []), [""]
    with p.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows or rows[0][:1] != ["creator_id"]:
        raise SystemExit(f"LOCAL TAB UNREADABLE: {p} has no 'creator_id' first column")
    values = [[c for c in r[1:]] for r in rows]
    while len(values) > 1 and not any(str(c).strip() for c in values[-1]):
        values.pop()
    return values, [r[0] if r else "" for r in rows][:len(values)]


def save(name, values):
    """Write the whole local tab atomically. creator_id per row is (re)filled from data/orders.csv; a row whose Sheet1
    row has no Creator ID gets an empty one (the publisher then refuses that row and says so)."""
    ids = ids_by_row()
    width = max((len(r) for r in values), default=0)
    out = [["creator_id"] + [str(c) for c in values[0]] + [""] * (width - len(values[0]))] if values else [["creator_id"]]
    for i, r in enumerate(values[1:], start=2):
        out.append([ids.get(i, "")] + [str(c) for c in r] + [""] * (width - len(r)))
    p = path(name)
    p.parent.mkdir(exist_ok=True)
    tmp = p.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(out)
    tmp.replace(p)
    return p
