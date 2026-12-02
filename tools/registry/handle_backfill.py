"""One-time switch-on for "handles come only from Saral" (the user 18 Nov).

  python handle_backfill.py              DRY RUN (default): works on a COPY of creators.csv, prints what would change
  python handle_backfill.py --apply      adds the empty `handle_source` column at the END of data/creators.csv (never
                                         reorders/renames), then marks / fills / replaces handles through
                                         creators_lib.set_handles_from_saral from the Saral evidence below

Saral evidence (Instagram profile LINKS that were read from Saral profiles, never usernames):
  - data/sheet1_tab.csv "IG link" (the order tool reads it from her Saral profile), by Creator ID, else email
  - tools/learning/reply_queue/posted_index.json orders[].ig_url (copy of the same sheet), by creator_id, else email
  - tools/learning/output/saral_checker_*.json / saral_profile_links_raw.json (Saral checker runs), by creator_id
NOT evidence: orders.csv `instagram` (propagate() copies it from creators.csv), cards, drafts, stage_batch files.
A creator whose evidence holds two different handles goes to the user (to confirm), nothing changed.
"""
import csv
import glob
import json
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import creators_lib as cl

ROOT = cl.ROOT
OUT = ROOT / "tools" / "learning" / "output"


def evidence():
    """creator_id or email -> list of (instagram link, source)."""
    ev = {}

    def add(key, url, src):
        if key and cl.ig_from_link(url):
            ev.setdefault(key.strip().lower() if "@" in key else key.strip(), []).append((url, src))
    p = cl.DATA / "sheet1_tab.csv"
    if p.exists():
        with p.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                key = (r.get("Creator ID") or r.get("creator_id") or "").strip() or (r.get("Email") or "").strip()
                add(key, r.get("IG link", ""), "order-sheet")
    try:
        for o in json.loads((ROOT / "tools/learning/reply_queue/posted_index.json").read_text(encoding="utf-8")).get("orders", []):
            add((o.get("creator_id") or "").strip() or (o.get("email") or ""), o.get("ig_url", ""), "order-sheet")
    except Exception:
        pass
    for f in sorted(glob.glob(str(OUT / "saral_checker_*.json"))) + [str(OUT / "saral_profile_links_raw.json")]:
        if "todo" in f or not pathlib.Path(f).exists():
            continue
        d = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        items = d if isinstance(d, list) else (d.get("results") or d.get("creators") or [])
        for x in items:
            add(x.get("creator_id", ""), x.get("instagram_url") or x.get("saral_instagram_url") or "", "saral-checker")
    return ev


def run(apply):
    if apply:
        target = cl.CSV
    else:                                        # dry run: a copy, plus a throwaway "to confirm" file
        tmpdir = pathlib.Path(sys.argv[sys.argv.index("--tmp") + 1]) if "--tmp" in sys.argv else pathlib.Path(__import__("tempfile").mkdtemp(prefix="handle_dry_"))
        tmpdir.mkdir(parents=True, exist_ok=True)
        target = tmpdir / "creators.csv"
        shutil.copyfile(cl.CSV, target)
        cl.CSV, cl.QUEUE_DIR, cl.HANDLE_CONFIRM = target, tmpdir, tmpdir / "handle_to_confirm.json"
        (tmpdir / "requests.jsonl").write_text("", encoding="utf-8")
        if cl.HANDLE_CONFIRM.exists():
            cl.HANDLE_CONFIRM.unlink()
    with target.open(encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        head, rows = list(rd.fieldnames), list(rd)
    before = {r["creator_id"]: dict(r) for r in rows}
    if cl.HANDLE_SOURCE not in head:              # new column at the END only (data-ownership rule 1.5)
        head.append(cl.HANDLE_SOURCE)
        for r in rows:
            r[cl.HANDLE_SOURCE] = ""
        cl._write_csv(target, head, rows)
    ev = evidence()
    items, multi = [], []
    for r in rows:
        links = ev.get(r["creator_id"], []) + ev.get((r.get("email") or "").strip().lower(), [])
        hs = {}
        for u, s in links:
            hs.setdefault(cl.ig_from_link(u), (u, s))
        if not hs:
            continue
        if len(hs) > 1:
            multi.append(r["creator_id"])
        u, s = next(iter(hs.values()))
        items.append({"creator_id": r["creator_id"], "instagram_url": u, "source": "backfill-" + s,
                      "all_urls": [v[0] for v in hs.values()]})
    res = cl.set_handles_from_saral(items)
    with target.open(encoding="utf-8", newline="") as fh:
        after = {r["creator_id"]: r for r in csv.DictReader(fh)}
    # summary
    by = {}
    for x in res:
        by.setdefault(x["result"], []).append(x)
    ids_with_ev = {x["creator_id"] for x in items}
    no_ev_with_handle = [c for c, r in after.items() if c not in ids_with_ev and (r.get("handle") or "").strip()]
    no_ev_no_handle = [c for c, r in after.items() if c not in ids_with_ev and not (r.get("handle") or "").strip()]
    verified = [c for c, r in after.items() if cl.handle_verified(r)]
    id_changes = [c for c in before if c not in after] + [c for c in after if c not in before]
    print(f"HANDLE_BACKFILL {'APPLIED' if apply else 'DRY RUN on a copy: ' + str(target)}")
    print(f"  creators {len(after)} | with Saral evidence {len(items)} | Saral-verified after: {len(verified)} | "
          f"not verified (handle kept, card shows 'Instagram not verified'): {len(no_ev_with_handle)} | "
          f"no handle, no evidence: {len(no_ev_no_handle)} | creator_id changes: {len(id_changes)}")
    for k, v in sorted(by.items()):
        print(f"  {k}: {len(v)}")
    for x in by.get("replaced (old not verified)", []):
        print(f"    REPLACE {x['creator_id']} @{x['old']} -> @{x['new']} ({x['source']})")
    for x in by.get("set (empty before)", []):
        print(f"    SET {x['creator_id']} -> @{x['new']} ({x['source']})")
    for x in by.get("to confirm", []):
        print(f"    TO CONFIRM {x['creator_id']} @{x['old']}: {x.get('why')}")
    return {"by": {k: len(v) for k, v in by.items()}, "not_verified": no_ev_with_handle, "verified": len(verified)}


if __name__ == "__main__":
    run("--apply" in sys.argv)
