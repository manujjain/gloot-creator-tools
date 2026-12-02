"""Creator ID column in the order sheet (the user 16 Nov 2026: IDs are born in creators.csv and copied to the sheet).

  python sheet_creator_ids.py --dry     show what would be written (default)
  python sheet_creator_ids.py --apply   add the "Creator ID" column at the END of Sheet1 (if missing) and fill it

Writes ONLY the "Creator ID" column. Every order row is matched to creators.csv by email, then Instagram handle.
A row that already has an ID keeps it unless it disagrees with the match (then it's reported, not changed).
Rows with no match are reported (run creators_sync.py first: it adds missing creators to creators.csv).
"""
import csv
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
OS = ROOT / "tools" / "order_status"
COL = "Creator ID"


def handle_of(cell):
    m = re.search(r"instagram\.com/([^/\"?#]+)", cell or "")
    return (m.group(1) if m else "").lstrip("@").lower()


def main(apply=False):
    sys.path.insert(0, str(OS))
    import check_orders as co
    import gspread
    import gspread.utils as gu
    cs = list(csv.DictReader((ROOT / "data" / "creators.csv").open(encoding="utf-8")))
    by_e = {r["email"].strip().lower(): r["creator_id"] for r in cs if r["email"].strip()}
    by_h = {r["handle"].strip().lstrip("@").lower(): r["creator_id"] for r in cs if r["handle"].strip()}
    cfg = json.loads(co.CONFIG.read_text())
    gc = gspread.service_account(filename=str(OS / cfg["service_account_file"]))
    ws = gc.open_by_url(cfg["sheet_url"]).worksheet("Main sheet")   # renamed from Sheet1 (24 Nov)
    values = ws.get_all_values(value_render_option="FORMULA")
    head = [h.strip() for h in values[0]]
    low = [h.lower() for h in head]
    ie, ig = low.index("email"), low.index("ig link")
    if COL.lower() in low:
        ci = low.index(COL.lower())
    else:
        ci = len(head)
        while ci > 0 and not head[ci - 1]:
            ci -= 1
    data, unmatched, disagree, filled = [], [], [], 0
    if COL.lower() not in low:
        data.append({"range": gu.rowcol_to_a1(1, ci + 1), "values": [[COL]]})
    for i, v in enumerate(values[1:], start=2):
        v = v + [""] * (max(ci, ie, ig) + 1 - len(v))
        if not any(str(x).strip() for x in v[:ci]):
            continue
        e, h = str(v[ie]).strip().lower(), handle_of(str(v[ig]))
        ce, ch = by_e.get(e), None          # email only: never match by Instagram handle (the user 16 Nov)
        if ce and ch and ce != ch:
            disagree.append(f"row {i}: email -> {ce}, IG @{h} -> {ch}")
            continue
        cid = ce or ch
        if not cid:
            unmatched.append(f"row {i}: {e or '?'} @{h or '?'}")
            continue
        cur = str(v[ci]).strip() if ci < len(v) else ""
        if cur and cur != cid:
            disagree.append(f"row {i}: sheet has {cur}, creators.csv match is {cid}")
            continue
        if cur != cid:
            data.append({"range": gu.rowcol_to_a1(i, ci + 1), "values": [[cid]]})
            filled += 1
    col_letter = gu.rowcol_to_a1(1, ci + 1).rstrip("1")
    print(f"SHEET_IDS {'APPLIED' if apply else 'DRY RUN'} | column {col_letter} '{COL}' | to fill {filled} | "
          f"unmatched {len(unmatched)} | disagree {len(disagree)}")
    for x in unmatched + disagree:
        print("  ", x)
    if apply:   # the user 16 Nov: only publish_sheet.py writes the online sheet (it fills empty Creator ID cells), on his instruction
        print("NOTE: --apply is retired (no sheet writes here). Use publish_sheet.py when the user instructs a publish. Nothing written.")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
