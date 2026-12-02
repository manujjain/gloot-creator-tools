"""Creators sync (the user 16 Nov 2026): ONE master list of all creators = data/creators.csv (creator_id is the key).
Brings it in line with the two outside sources and mirrors it to a "Creators" tab in the Google Sheet.

  python creators_sync.py --dry          report only, change nothing (default)
  python creators_sync.py --apply        update creators.csv + write the report
  python creators_sync.py --apply --tab  also rewrite the "Creators" tab in the Google Sheet (a read-only mirror)

Sources (both LOCAL copies, so this never reads Saral or the sheet itself):
  - Saral threads: tools/learning/reply_queue/live_stamps.json (last inbox check)
  - Order sheet:   tools/learning/reply_queue/posted_index.json "orders" (refreshed only by the "Check posted" button)
Rules:
  1. Every Saral thread email has a creator row (added if missing: name from Saral, status from her Saral stage).
  2. Every order row is matched to a creator by email, then Instagram handle. Missing -> row added.
     Status moves FORWARD ONLY: In Transit / Out for Delivery -> shipped, Delivered -> delivered. Never backwards
     (posted / affiliate_* / followup_* stay), never over declined / dormant / issue (those are reported instead).
     Products and delivery date filled in; empty email filled in. Handle: only via creators_lib.set_handle_from_saral
     from the order sheet's IG LINK (the user 18 Nov).
  3. Anything that doesn't match cleanly is NOT changed: it goes to the report for the user
     (tools/learning/reply_queue/local_app/queue/creators_sync_report.json).
Never deletes rows. Never pushes to Git (the user pushes when he says so).
"""
import csv
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
CSV = ROOT / "data" / "creators.csv"
RQ = ROOT / "tools" / "learning" / "reply_queue"
REPORT = RQ / "local_app" / "queue" / "creators_sync_report.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
RANK = {"outreached": 0, "accepted": 1, "address_received": 2, "shipped": 3, "delivered": 4,
        "followup_1": 4, "followup_2": 4, "followup_3": 4, "posted": 5,
        "affiliate_invited": 6, "affiliate_joined": 7, "affiliate_active": 8, "affiliate_declined": 6}
FROZEN = {"declined", "dormant", "issue"}
ORDER_TO = {"In Transit": "shipped", "Out for Delivery": "shipped", "Pending Collection": "shipped",  # 18 Nov
            "Delivered": "delivered"}
SARAL_TO = {"reached out": "outreached", "in conversation": "outreached", "onboarded": "address_received",
            "posted": "posted", "active affiliate": "affiliate_invited", "rejected": "declined"}


def handle_of(url):
    return (url or "").rstrip("/").split("/")[-1].lstrip("@").lower()


def ddate(s):
    """'12 Nov, 9:13AM' (no year on the sheet) -> this year, or last year if that date would be in the future."""
    try:
        today = dt.date.today()
        d = dt.datetime.strptime((s or "").strip(), "%d %b, %I:%M%p").date().replace(year=today.year)
        if d > today + dt.timedelta(days=1):
            d = d.replace(year=today.year - 1)
        return d.strftime("%Y-%m-%d")
    except ValueError:
        return ""


def load():
    with CSV.open(encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        rows = list(rd)
    head = rows[0]
    bad = [i for i, r in enumerate(rows) if len(r) != len(head)]
    if bad:
        sys.exit(f"STOP: creators.csv rows {bad} have the wrong number of columns; fix them first")
    return head, [dict(zip(head, r)) for r in rows[1:]]


def main(apply=False, tab=False):
    head, rows = load()
    live = json.loads((RQ / "live_stamps.json").read_text(encoding="utf-8"))
    idx = json.loads((RQ / "posted_index.json").read_text(encoding="utf-8"))
    now = dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M")
    by_e = {r["email"].strip().lower(): r for r in rows if r["email"].strip()}
    by_h = {r["handle"].strip().lstrip("@").lower(): r for r in rows if r["handle"].strip()}
    nxt = max(int(r["creator_id"][1:]) for r in rows) + 1
    saral_name = {}
    for v in live.get("threads", {}).values():
        nm = (v.get("name") or "").strip()
        if v.get("email") and nm and nm not in ("/", "-") and "@" not in nm:
            saral_name[v["email"].lower()] = nm
    added, updated, report = [], [], []
    ig_items = []

    def new_row(**kw):
        nonlocal nxt
        r = {k: "" for k in head}
        r.update(creator_id=f"C{nxt:03d}", platform="instagram", posts_count="0", **kw)
        nxt += 1
        rows.append(r)
        if r["email"]:
            by_e[r["email"].lower()] = r
        if r["handle"]:
            by_h[r["handle"].lower()] = r
        added.append(r)
        return r

    def note(r, text):
        r["notes"] = ((r.get("notes") or "") + f" | {now[:10]}: {text} (creators_sync)").strip(" |")

    # 1. orders (they carry the facts: shipped / delivered)
    by_id = {r["creator_id"]: r for r in rows}
    for o in idx.get("orders", []):
        e, h = (o.get("email") or "").strip().lower(), handle_of(o.get("ig_url"))
        oid = (o.get("creator_id") or "").strip()
        if oid:                                   # order sheet column H "Creator ID": exact match, no guessing
            if oid not in by_id:
                report.append({"type": "order has unknown Creator ID", "creator_id": oid, "order_email": e, "order_handle": h})
                continue
            re_ = rh = by_id[oid]
        else:
            re_, rh = (by_e.get(e) if e else None), None      # never match by Instagram handle (the user 16 Nov)
            if not e:
                report.append({"type": "order without Creator ID or email (handle alone never matches)", "order_handle": h})
                continue
        if re_ and rh and re_ is not rh:
            report.append({"type": "order matches two creators", "order_email": e, "order_handle": h,
                           "by_email": re_["creator_id"], "by_handle": rh["creator_id"]})
            continue
        r = re_ or rh
        target = ORDER_TO.get(o.get("status", ""))
        if not r:
            r = new_row(name=saral_name.get(e, ""), handle="", email=e, status=target or "address_received",
                        product_sent=o.get("products", ""), delivered_date=ddate(o.get("delivered_at")),
                        notes=f"Row added {now[:10]} by creators_sync: on the order sheet ({o.get('status')}), not in our list.")
            if o.get("ig_url"):
                ig_items.append({"creator_id": r["creator_id"], "email": e, "instagram_url": o["ig_url"], "source": "order-sheet"})
            continue
        changes = []
        if not r["email"] and e:
            r["email"] = e; by_e[e] = r; changes.append("email")
        # The user 18 Nov: the handle is written ONLY by creators_lib.set_handle_from_saral, from the order sheet IG LINK
        # (the order tool reads it from her Saral profile). Done after this file is saved (see below).
        if o.get("ig_url"):
            ig_items.append({"creator_id": r["creator_id"], "email": e, "instagram_url": o["ig_url"], "source": "order-sheet"})
        # The user 17 Nov: products ONLY from the Saral profile (the order tool reads them for Onboarded creators), kept in step
        if o.get("products") and r["product_sent"].strip() != o["products"].strip():
            r["product_sent"] = o["products"]; changes.append("products")
        if o.get("status") == "Delivered" and not r["delivered_date"].strip() and ddate(o.get("delivered_at")):
            r["delivered_date"] = ddate(o["delivered_at"]); changes.append("delivered date")
        cur = r["status"].strip()
        if target:
            if cur in FROZEN:
                report.append({"type": f"order {o.get('status')} but our status is {cur}", "creator_id": r["creator_id"],
                               "name": r["name"], "handle": r["handle"]})
            elif RANK.get(cur, -1) < RANK[target]:
                changes.append(f"status {cur or '(empty)'} -> {target}")
                r["status"] = target
        if changes:
            note(r, "order sheet: " + ", ".join(changes))
            updated.append(f'{r["creator_id"]} {r["name"] or r["handle"]}: ' + ", ".join(changes))

    # 2. Saral threads: every email has a row
    for tid, v in live.get("threads", {}).items():
        e = (v.get("email") or "").strip().lower()
        if not e or e in by_e:
            continue
        st = SARAL_TO.get((v.get("stage") or "").lower(), "outreached")
        if any((t or "").lower() == "rejected" for t in v.get("tags") or []):
            st = "declined"
        new_row(name=saral_name.get(e, ""), handle="", email=e, status=st,
                notes=f"Row added {now[:10]} by creators_sync: in Saral (stage {v.get('stage')}), not in our list. "
                      f"IG handle unknown. Thread: https://app.getsaral.com/dashboard/inbox?threadId={tid}")

    rep = {"run_at": now, "applied": apply, "sources": {"saral_checked_at": live.get("checked_at"),
                                                        "order_sheet_as_of": idx.get("read_at")},
           "added": [{k: r[k] for k in ("creator_id", "name", "handle", "email", "status")} for r in added],
           "updated": updated, "to_confirm": report}
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import creators_lib as _cl
    if not apply:                                 # dry run: what the handle writer WOULD do (nothing written)
        rep["handles"] = [x for x in _cl.set_handles_from_saral(ig_items, dry=True) if not x["result"].startswith("unchanged")]
    REPORT.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    if apply:
        tmp = CSV.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(head)
            w.writerows([[r.get(k, "") for k in head] for r in rows])
        tmp.replace(CSV)
        hres = [x for x in _cl.set_handles_from_saral(ig_items) if not x["result"].startswith("unchanged")]
        rep["handles"] = hres
        REPORT.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        _cl.fill_profiles()
        _cl.propagate()                           # pass the details down to orders.csv (the user 16 Nov)
    if tab:     # the user 16 Nov: only publish_sheet.py writes the online sheet, and only when he instructs it
        print("NOTE: --tab is retired (no sheet writes here). The Creators tab is written only by publish_sheet.py on the user's instruction.")
    print(f"CREATORS_SYNC {'APPLIED' if apply else 'DRY RUN'} | {len(rows)} creators | added {len(added)} | "
          f"updated {len(updated)} | to confirm {len(report)}")
    return rep


# write_tab() removed 16 Nov: only publish_sheet.py writes the online sheet (the user).


if __name__ == "__main__":
    a = sys.argv[1:]
    main(apply="--apply" in a, tab="--tab" in a)
