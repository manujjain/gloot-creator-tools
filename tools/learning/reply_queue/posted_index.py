"""Local copy of who has POSTED about Gloot (the user 15 Nov 2026), from the live Google Sheet (read-only):
  "Creator stories" (Story count) + "Creator posts" (Tagged + Not tagged Gloot posts).

Fast path: asks Google when the sheet was last changed (~1.5 s). Unchanged -> uses the local copy (posted_index.json).
Changed -> re-reads only the two posting tabs (~3 s). The whole tab is re-read on purpose: counts on EXISTING rows
change as creators post again or a review is corrected, so "only new rows" would miss posts.

  python posted_index.py                    # update the local copy if the sheet changed; print a summary
  python posted_index.py check <creator ID|email> [...]   # POSTED / NOT POSTED per creator (uses the local copy, updates first)
  python posted_index.py --migrate <folder>         # one-off: add creator IDs to the local copy from a local sheet snapshot (no sheet read)
Creators are identified by CREATOR ID (Sheet1 column "Creator ID"; the stories / posts tabs line up with Sheet1 by row
number), else by email. NEVER by Instagram handle (knowledge/rules/data-ownership.md rule 1.0).
  python posted_index.py --force            # re-read even if the sheet looks unchanged
HARD RULE: before drafting ANY reply or follow-up for an Onboarded creator, check here. Posted -> she moves to
Posted and gets an ambassador invite instead.
"""
import csv
import datetime as dt
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OS = ROOT / "tools" / "order_status"
INDEX = HERE / "posted_index.json"


def _int(x):
    try:
        return int(str(x).strip() or 0)
    except ValueError:
        return 0


def handle_of(s):
    m = re.search(r"instagram\.com/([^/?#]+)", s or "")
    return (m.group(1) if m else (s or "")).strip().lstrip("@").lower()


def _book():
    sys.path.insert(0, str(OS))
    import check_orders as co
    import gspread
    cfg = json.loads(co.CONFIG.read_text())
    gc = gspread.service_account(filename=str(OS / cfg["service_account_file"]))
    return gc.open_by_key(cfg["sheet_url"].split("/d/")[1].split("/")[0])


def load_local():
    try:
        return json.loads(INDEX.read_text(encoding="utf-8"))
    except Exception:
        return {"sheet_updated": None, "read_at": None, "by_id": {}}


def build_by_id(sheet1, stories, posts):
    """Posting counts per CREATOR ID. sheet1 / stories / posts = the tabs' cell values (header row first).
    The stories and posts tabs line up with Sheet1 BY ROW NUMBER, and Sheet1 carries the Creator ID, so the ID of a
    count is the ID on the same row of Sheet1. The Instagram cell is only used as a safety check that the two rows
    still line up (it never decides who a row belongs to); a row that fails is left out and reported.
    -> (by_id {creator_id: {"stories", "posts"}}, id_by_row {sheet row: creator_id}, problems [..])"""
    head = [str(c).strip().lower() for c in (sheet1[0] if sheet1 else [])]
    problems = []
    if "creator id" not in head:
        return {}, {}, [{"tab": "Sheet1", "row": 1, "why": 'no "Creator ID" column: counts can not be tied to a creator'}]
    idc, igc = head.index("creator id"), head.index("ig link") if "ig link" in head else None
    id_by_row = {i + 1: str(r[idc]).strip() for i, r in enumerate(sheet1) if i and len(r) > idc and str(r[idc]).strip()}
    ig_by_row = {i + 1: handle_of(str(r[igc])) for i, r in enumerate(sheet1) if i and igc is not None and len(r) > igc}
    by_id = {}
    for tab, vals, cols, key in (("Creator stories", stories, (5,), "stories"), ("Creator posts", posts, (4, 5), "posts")):
        for i, row in enumerate(vals or []):
            ig = handle_of(str(row[1])) if len(row) > 1 else ""
            if not i or not ig:
                continue
            n = i + 1
            if ig_by_row.get(n) and ig_by_row[n] != ig:
                problems.append({"tab": tab, "row": n, "why": "the Instagram on this row is not the one on the same row of Sheet1 (rows out of line): not counted"})
                continue
            cid = id_by_row.get(n)
            if not cid:
                problems.append({"tab": tab, "row": n, "why": "no Creator ID on this row of Sheet1: not counted"})
                continue
            by_id.setdefault(cid, {"stories": 0, "posts": 0})[key] += sum(_int(row[c]) for c in cols if c < len(row))
    return by_id, id_by_row, problems


def update(force=False):
    """-> (index, how) how = 'unchanged' | 'reread'. Never writes to the sheet."""
    idx = load_local()
    # The user 16 Nov: all tracker tabs are LOCAL (data/sheet1_tab.csv, stories_tab.csv, posts_tab.csv); the online sheet
    # is never read here. "Changed?" = the local files' modification times.
    sys.path.insert(0, str(OS))
    import local_tab
    files = [local_tab.path(n) for n in ("Sheet1", "Creator stories", "Creator posts")]
    last = "|".join(str(f.stat().st_mtime if f.exists() else 0) for f in files)
    posts_mtime = files[2].stat().st_mtime if files[2].exists() else None
    if (not force and idx.get("sheet_updated") == last and idx.get("by_id")
            and "orders" in idx and all("creator_id" in o for o in idx["orders"][:1])):
        return idx, "unchanged"
    import check_orders as co
    gs = co.GoogleSheet()                       # local Sheet1 (data/sheet1_tab.csv)
    sheet1 = gs.values
    posts = local_tab.load("Creator posts")[0]
    by_id, id_by_row, problems = build_by_id(sheet1, local_tab.load("Creator stories")[0], posts)
    # orders tab (who was delivered, when) for the follow-ups-due list - same copy, same "changed?" check
    orders = [{**{k: r.get(k, "") for k in ("ig_url", "email", "status", "delivered_at", "products", "profile_url")},
               "last_updated": r.get("updated", ""), "tracking_link": r.get("tracking_link") or r.get("track_url", ""), "name": r.get("name", ""),
               "creator_id": id_by_row.get(r.get("row"), ""), "row": r.get("row")} for r in gs.rows]
    old = idx.get("by_id") or {}
    newly = sorted(c for c, v in by_id.items() if (v["stories"] + v["posts"]) > 0 and
                   (old.get(c, {}).get("stories", 0) + old.get(c, {}).get("posts", 0)) == 0) if old else []
    idx = {"sheet_updated": last, "read_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
           "by_id": by_id, "orders": orders, "problems": problems, "newly_posted_last_read": newly, "posts_local": posts_mtime}
    INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    return idx, "reread"


def posted_ids(idx):
    """creator_id -> counts, for everyone with at least one counted story or post."""
    return {c: v for c, v in (idx.get("by_id") or {}).items() if v["stories"] + v["posts"] > 0}


def email_to_id():
    m = {}
    for r in csv.DictReader((ROOT / "data" / "creators.csv").open(encoding="utf-8", newline="")):
        if (r.get("email") or "").strip():
            m.setdefault(r["email"].strip().lower(), r["creator_id"])
    return m


def is_posted(who, idx=None):
    """who = a creator ID (C123) or an email. An Instagram handle is refused: it never identifies a creator."""
    idx = idx or load_local()
    w = who.strip()
    cid = w.upper() if re.fullmatch(r"[Cc]\d+", w) else email_to_id().get(w.lower(), "") if "@" in w and "." in w.split("@")[-1] else None
    if cid is None:
        return None, "", None
    c = (idx.get("by_id") or {}).get(cid)
    return bool(c and c["stories"] + c["posts"] > 0), cid, c


def migrate(folder):
    """One-off: give the EXISTING local copy creator IDs from a local snapshot of the sheet (CSV files Sheet1.csv,
    Creator_stories.csv, Creator_posts.csv). Reads no sheet. Refuses unless the snapshot and the copy agree."""
    rd = lambda n: list(csv.reader((pathlib.Path(folder) / f"{n}.csv").open(encoding="utf-8", newline="")))
    sheet1, idx = rd("Sheet1"), load_local()
    by_id, id_by_row, problems = build_by_id(sheet1, rd("Creator_stories"), rd("Creator_posts"))
    head = [c.strip().lower() for c in sheet1[0]]
    em = head.index("email")
    data = [(i + 1, r) for i, r in enumerate(sheet1) if i and any(str(c).strip() for c in r[:7])]
    orders = idx.get("orders") or []
    if len(data) != len(orders) or any((o.get("email") or "").strip().lower() != str(r[em]).strip().lower() for o, (_, r) in zip(orders, data)):
        sys.exit("MIGRATE REFUSED: the snapshot's order rows are not the same rows as the local copy (count or emails differ). Press Check posted instead.")
    old = idx.get("creators") or {}
    if (sum(v["stories"] for v in by_id.values()), sum(v["posts"] for v in by_id.values())) != (sum(v["stories"] for v in old.values()), sum(v["posts"] for v in old.values())):
        sys.exit("MIGRATE REFUSED: the snapshot's posting counts differ from the local copy. Press Check posted instead.")
    if problems:
        sys.exit(f"MIGRATE REFUSED: {len(problems)} rows could not be tied to a creator, e.g. {problems[0]}")
    for o, (n, _) in zip(orders, data):
        o["creator_id"], o["row"] = id_by_row.get(n, ""), n
    idx.pop("creators", None)                       # the handle-keyed counts are gone: nothing can look up by handle
    idx.update(by_id=by_id, orders=orders, problems=[], migrated_from_snapshot=dt.datetime.now().astimezone().isoformat(timespec="seconds"))
    INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"MIGRATED | {len(by_id)} creators with counts by creator ID | {len(posted_ids(idx))} posted | {len(orders)} orders, "
          f"{sum(1 for o in orders if o['creator_id'])} with a creator ID | counts and read time unchanged")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--migrate"]:
        migrate(args[1])
        sys.exit()
    try:
        idx, how = update(force="--force" in args)
    except Exception as e:                     # offline etc.: fall back to the local copy, say so
        idx, how = load_local(), f"LOCAL COPY ONLY (sheet not reachable: {str(e)[:80]})"
    if args[:1] == ["check"]:
        for w in args[1:]:
            p, cid, c = is_posted(w, idx)
            print(f"{w} | give a creator ID (C123) or an email: an Instagram handle is never used to identify a creator" if p is None
                  else f"{'POSTED' if p else 'NOT POSTED'} | {w} | {cid or 'no creator with this email'} | {c or 'no counts on the sheet'}")
    else:
        print(f"POSTED_INDEX {how} | sheet changed {idx.get('sheet_updated')} | {len(idx.get('by_id') or {})} creators on the sheet, "
              f"{len(posted_ids(idx))} posted | new since last read: {', '.join(idx.get('newly_posted_last_read', [])) or 'none'}"
              + (f" | {len(idx['problems'])} rows NOT counted (see 'problems' in posted_index.json)" if idx.get("problems") else ""))
