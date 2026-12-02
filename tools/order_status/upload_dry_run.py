"""Copy rows from dry_run_sheet.csv into the Google Sheet (by header name).
Rows already in the sheet (same profile link) are updated in place; new ones appended.
Never deletes rows."""
import sys, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_orders as co

src = co.CsvSheet(co.DRY_SHEET)
if not src.rows:
    sys.exit("dry_run_sheet.csv is empty or missing")
dst = co.GoogleSheet(json.loads(co.CONFIG.read_text()))
by_url = {r["profile_url"].rstrip("/"): r for r in dst.rows}
added = updated = 0
for r in src.rows:
    if not r["profile_url"]:
        continue
    fields = {k: r[k] for k in ("ig_url", "products", "status", "updated", "name")}
    existing = by_url.get(r["profile_url"].rstrip("/"))
    if existing:
        dst.set(existing, **fields)
        updated += 1
    else:
        dst.add(r["ig_url"], r["profile_url"], r["name"])
        dst.set(dst.rows[-1], **fields)
        added += 1
dst.save()
print(f"Google Sheet: {added} rows added, {updated} rows updated")
