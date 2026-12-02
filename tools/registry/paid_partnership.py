"""PAID PARTNERSHIP tab (the user 24 Nov 2026) in the online sheet "Glootnu Creator Order".

HARD RULE (the user 24 Nov): the publisher NEVER writes this tab. Any change to it happens ONLY on the user's explicit
command, through this script (dry run first). Nobody else writes it. The user ticks "Good for ads" / notes himself.

Layout: row 1 = live count of posters not in the list yet; row 2 = headers; rows 3+ = one row per creator.
  Name | Thread | Saral profile | Instagram | Status | Good for ads? | Why / notes | Creator ID | Email
Creator ID (H) and Thread (from the local thread files) are FIXED values written once per creator (rows never move, so ticks always stay with her).
Everything else is a FORMULA reading the existing tabs by Creator ID (Creators, Creator stories / Creator posts),
so it updates by itself after every publish. The tab is the LAST tab. Columns H-I are hidden (for matching back only).
Who is listed: our status posted / affiliate_invited / affiliate_active (Creators tab "Our status").

  python tools/registry/paid_partnership.py --setup            dry run: shows what would be created
  python tools/registry/paid_partnership.py --setup --apply    creates the tab ONCE (stops if it already exists)
  python tools/registry/paid_partnership.py --add-new          dry run: posters missing from the tab
  python tools/registry/paid_partnership.py --add-new --apply  appends ONLY their rows at the bottom (never edits existing rows)
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import creators_lib as cl

ROOT = cl.ROOT
OS = ROOT / "tools" / "order_status"
TAB = "Paid partnership"
STATUSES = ("affiliate_active", "affiliate_invited", "posted")
HEAD = ["Name", "Thread", "Saral profile", "Instagram", "Status", "Good for ads?", "Why / notes", "Creator ID", "Email"]
FIRST = 3                                         # first data row
GOOD, NOT_GOOD = "✓ Good", "✗ Not good"           # the user 24 Nov: dropdown; empty = not reviewed yet
CHOICES = (GOOD, NOT_GOOD)


def row_formulas(r):
    m = f"MATCH($H{r},Creators!$A:$A,0)"
    # Creator stories / posts tabs have no Creator ID column: their rows line up with "Main sheet" (was Sheet1; H = Creator ID),
    # column A = the Saral "Profile link" HYPERLINK (verified 24 Nov: 289 rows, 0 mismatches)
    link = lambda tab: (f"LET(f,FORMULATEXT(INDEX('{tab}'!$A:$A,MATCH($H{r},'Main sheet'!$H:$H,0))),"
                        f"HYPERLINK(REGEXEXTRACT(f,\"https://[^\"\"]+\"),\"Saral profile\"))")
    return [
        f"=IFERROR(INDEX(Creators!$B:$B,{m}),\"\")",
        "",                                       # Thread: fixed link, filled in data_rows
        f"=IFERROR({link('Creator stories')},IFERROR({link('Creator posts')},\"\"))",
        f"=IFERROR(LET(f,FORMULATEXT(INDEX(Creators!$C:$C,{m})),"
        f"HYPERLINK(REGEXEXTRACT(f,\"https://[^\"\"]+\"),REGEXEXTRACT(f,\"@[^\"\"]+\"))),\"\")",
        f"=IFERROR(LET(s,INDEX(Creators!$E:$E,{m}),SWITCH(s,\"affiliate_active\",\"Active affiliate\","
        f"\"affiliate_invited\",\"INVITED\",\"posted\",\"Posted\",s)),\"\")",
        "", "", None, f"=IFERROR(INDEX(Creators!$D:$D,{m}),\"\")"]


COUNTER = ('=LET(s,Creators!$E$2:$E,i,Creators!$A$2:$A,'
           'n,FILTER(i,((s="posted")+(s="affiliate_invited")+(s="affiliate_active"))*(COUNTIF($H$3:$H,i)=0)),'
           'IFERROR("New posters not in this list yet: "&COUNTA(n)&" ("&TEXTJOIN(", ",TRUE,n)&") - ask Claude to add them",'
           '"New posters not in this list yet: none"))')


def book():
    import check_orders as co
    import gspread
    cfg = json.loads(co.CONFIG.read_text())
    return gspread.service_account(filename=str(OS / cfg["service_account_file"])).open_by_url(cfg["sheet_url"])


def wanted(bk):
    """Creator IDs in the listed stages, read from the ONLINE Creators tab (what the formulas also read)."""
    vals = bk.worksheet("Creators").get_all_values()
    h = vals[0]
    ii, ist, inm, iem = h.index("Creator ID"), h.index("Our status"), h.index("Name"), h.index("Email")
    rows = [(v[ii], v[inm], v[ist], v[iem]) for v in vals[1:] if len(v) > ist and v[ist].strip() in STATUSES]
    rows.sort(key=lambda x: (STATUSES.index(x[2].strip()), x[1].lower()))
    return rows


def thread_link(email):
    """Her main Saral thread from the LOCAL thread files (first thread saved); fixed value."""
    f = ROOT / "tools" / "learning" / "output" / "threads" / f"{email.strip().lower()}.json"
    if email.strip() and f.exists():
        ts = json.loads(f.read_text(encoding="utf-8")).get("threads") or []
        if ts and ts[0].get("thread_url"):
            return f'=HYPERLINK("{ts[0]["thread_url"]}","Thread")'
    return ""


def data_rows(ids, start, emails):
    out = []
    for k, cid in enumerate(ids):
        f = row_formulas(start + k)
        f[1] = thread_link(emails.get(cid, ""))
        f[7] = cid
        out.append(f)
    return out


def format_requests(ws, first, last):
    sid = ws.id
    return [
        {"setDataValidation": {"range": {"sheetId": sid, "startRowIndex": first - 1, "endRowIndex": last,
                                         "startColumnIndex": 5, "endColumnIndex": 6},
                               "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in CHOICES]},
                                        "showCustomUi": True, "strict": True}}},
    ]


def colour_rules(ws):
    """Green for Good, red for Not good: whole column F from row 3 (new rows included)."""
    rng = {"sheetId": ws.id, "startRowIndex": FIRST - 1, "startColumnIndex": 5, "endColumnIndex": 6}
    return [{"addConditionalFormatRule": {"index": 0, "rule": {"ranges": [rng], "booleanRule": {
                "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": v}]},
                "format": {"backgroundColor": bg, "textFormat": {"bold": True}}}}}}
            for v, bg in ((GOOD, {"red": 0.80, "green": 0.94, "blue": 0.80}),
                          (NOT_GOOD, {"red": 0.98, "green": 0.80, "blue": 0.80}))]


def setup(apply):
    bk = book()
    if TAB in [w.title for w in bk.worksheets()]:
        sys.exit(f"STOP: tab {TAB!r} already exists - setup runs only once (use --add-new)")
    w = wanted(bk)
    ids, emails = [x[0] for x in w], {x[0]: x[3] for x in w}
    print(f"SETUP {TAB!r}: {len(ids)} creators ({', '.join(ids[:8])}, ...)")
    if not apply:
        print("DRY RUN: nothing written")
        return
    ws = bk.add_worksheet(title=TAB, rows=len(ids) + 200, cols=len(HEAD), index=len(bk.worksheets()))   # last tab (the user)
    ws.update(values=[[COUNTER], HEAD] + data_rows(ids, FIRST, emails), range_name="A1", value_input_option="USER_ENTERED")
    last = FIRST + len(ids) - 1
    bk.batch_update({"requests": format_requests(ws, FIRST, last) + [
        *colour_rules(ws),
        {"updateSheetProperties": {"properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 2}},
                                   "fields": "gridProperties.frozenRowCount"}},
        {"repeatCell": {"range": {"sheetId": ws.id, "startRowIndex": 0, "endRowIndex": 2},
                        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                        "fields": "userEnteredFormat.textFormat.bold"}},
        {"updateDimensionProperties": {"range": {"sheetId": ws.id, "dimension": "COLUMNS", "startIndex": 7, "endIndex": 9},
                                       "properties": {"hiddenByUser": True}, "fields": "hiddenByUser"}},
        {"updateDimensionProperties": {"range": {"sheetId": ws.id, "dimension": "COLUMNS", "startIndex": 0, "endIndex": 1},
                                       "properties": {"pixelSize": 220}, "fields": "pixelSize"}},
        {"updateDimensionProperties": {"range": {"sheetId": ws.id, "dimension": "COLUMNS", "startIndex": 6, "endIndex": 7},
                                       "properties": {"pixelSize": 260}, "fields": "pixelSize"}},
    ]})
    print(f"CREATED {TAB!r}: rows {FIRST}-{last}")


def add_new(apply):
    bk = book()
    ws = bk.worksheet(TAB)
    col = ws.col_values(8)                       # H = Creator ID
    have = {c.strip() for c in col[FIRST - 1:] if c.strip()}
    w = wanted(bk)
    new, emails = [x[0] for x in w if x[0] not in have], {x[0]: x[3] for x in w}
    start = max(len(col), FIRST - 1) + 1
    print(f"ADD NEW to {TAB!r}: {len(new)} creator(s) {new} at row {start}")
    if not new or not apply:
        print("DRY RUN: nothing written" if new else "nothing to add")
        return
    if ws.row_count < start + len(new):
        ws.add_rows(start + len(new) - ws.row_count + 50)
    ws.update(values=data_rows(new, start, emails), range_name=f"A{start}", value_input_option="USER_ENTERED")
    bk.batch_update({"requests": format_requests(ws, start, start + len(new) - 1)})
    print(f"ADDED rows {start}-{start + len(new) - 1}")


if __name__ == "__main__":
    sys.path.insert(0, str(OS))
    a = sys.argv[1:]
    if "--setup" in a:
        setup("--apply" in a)
    elif "--add-new" in a:
        add_new("--apply" in a)
    else:
        sys.exit(__doc__)
