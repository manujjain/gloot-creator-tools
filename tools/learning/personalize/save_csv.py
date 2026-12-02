"""Write personalization options to data/personalization.csv (the user 16 Nov 2026; this window is the file's only writer,
knowledge/rules/data-ownership.md). For each Creator ID given: replace that creator's rows with the rows built from
options/<creator_id>.json. Other creators' rows are left exactly as they are. Local file only: no sheet, no cards.

  python save_csv.py C001 C281 ...            dry run: show what would change, write nothing
  python save_csv.py --apply C001 C281 ...    write it (temp file + replace)
  (--all instead of IDs = every options file)
"""
import csv
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
CSV = HERE.parents[2] / "data" / "personalization.csv"
COLS = ["creator_id", "option", "line", "source_type", "source_date", "source", "noted_at", "product_line"]


def rows_for(o):
    cid = o["creator_id"]
    if not o.get("options"):                      # zero options: one row with the real reason
        why = o.get("no_option_reason") or o.get("skipped_note") or "no reason recorded"
        return [{"creator_id": cid, "option": "0", "line": "No option: " + why, "source_type": "", "source_date": "",
                 "source": "", "noted_at": o.get("noted_at", ""), "product_line": ""}]
    return [{"creator_id": cid, "option": str(i), "line": x.get("line", ""), "source_type": x.get("source_type", ""),
             "source_date": x.get("source_date", ""), "source": x.get("source", ""), "noted_at": o.get("noted_at", ""),
             "product_line": o.get("product_line", "") if i == 1 else ""} for i, x in enumerate(o["options"], 1)]


def main(args):
    apply = "--apply" in args
    ids = [a for a in args if not a.startswith("--")]
    if "--all" in args:
        ids = sorted(p.stem for p in (HERE / "options").glob("C*.json"))
    cur = []
    if CSV.exists():
        with CSV.open(encoding="utf-8", newline="") as fh:
            cur = list(csv.DictReader(fh))
    new = {}
    for cid in ids:
        p = HERE / "options" / f"{cid}.json"
        if not p.exists():
            print(f"skip {cid}: no options/{cid}.json")
            continue
        o = json.loads(p.read_text(encoding="utf-8"))
        assert o.get("creator_id") == cid, f"{p.name} has creator_id {o.get('creator_id')!r}"
        new[cid] = rows_for(o)
    out, placed = [], set()
    for r in cur:                                  # keep file order; swap in a creator's new rows where her old ones were
        cid = r.get("creator_id")
        if cid in new:
            if cid not in placed:
                out += new[cid]; placed.add(cid)
            continue
        out.append({k: r.get(k, "") for k in COLS})
    for cid in new:
        if cid not in placed:
            out += new[cid]
    for cid, rows in new.items():
        old = [{k: r.get(k, "") for k in COLS} for r in cur if r.get("creator_id") == cid]
        state = "same" if old == rows else ("new" if not old else f"changed ({len(old)} -> {len(rows)} rows)")
        print(f"{cid}: {state}")
    if not apply:
        print(f"DRY RUN: {len(cur)} rows now -> {len(out)} after; nothing written (add --apply)")
        return
    tmp = CSV.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(out)
    tmp.replace(CSV)
    print(f"WROTE {CSV.name}: {len(out)} rows ({len(new)} creators replaced)")


if __name__ == "__main__":
    main(sys.argv[1:])
