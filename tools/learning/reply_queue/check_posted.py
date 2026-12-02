"""Check posted (the user 15 Nov 2026, hard rule): every ONBOARDED creator (ours: accepted / address_received / shipped /
delivered / followup_*; or Saral "Onboarded") is checked against the posting sheet (posted_index.py, local copy).
Anyone who posted:
  1. moves to Posted in OUR records (creators.csv status -> posted; Saral is never touched),
  2. her open reply / follow-up cards get flagged "She posted: invite due" (no normal reply),
  3. is listed for Claude to draft the ambassador invite (once per creator).
  python check_posted.py            # do it
  python check_posted.py --dry      # only show who would move
Prints: CHECK_POSTED ... and one MOVED line per creator.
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
CSV = ROOT / "data" / "creators.csv"
FOLDERS = ["recent_replies", "followups", "conv_replies", "to_review", "invites"]
ONB = ("accepted", "address_received", "shipped", "delivered", "followup_1", "followup_2", "followup_3")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
sys.path.insert(0, str(HERE))
import posted_index as pi


def main(dry=False):
    try:
        idx, how = pi.update()
    except Exception as e:
        idx, how = pi.load_local(), f"LOCAL COPY (sheet not reachable: {str(e)[:60]})"
    posted = pi.posted_ids(idx)               # creator_id -> counts (never keyed by Instagram handle)
    try:
        live = json.loads((HERE / "live_stamps.json").read_text(encoding="utf-8"))["threads"]
    except Exception:
        live = {}
    saral_onb = {(v.get("email") or "").lower() for v in live.values() if (v.get("stage") or "").lower() == "onboarded"}
    with CSV.open(encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        fields, rows = rd.fieldnames, list(rd)
    # Whose card is it? By the card's creator_id, else by its email (-> creators.csv). NEVER by Instagram handle.
    id_of_email = {}
    for r in rows:
        if (r.get("email") or "").strip():
            id_of_email.setdefault(r["email"].strip().lower(), r.get("creator_id") or "")
    cards, no_id = {}, []
    for d in FOLDERS:
        for f in (OS / d).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            cid = (r.get("creator_id") or "").strip() or id_of_email.get((r.get("email") or "").strip().lower(), "")
            if cid:
                cards.setdefault(cid, []).append((d, f, r))
            elif not r.get("archived"):
                no_id.append(f"{d}/{r.get('handle')}")
    moved, onb_n = [], 0
    for r in rows:
        st = r.get("status") or ""
        h = (r.get("handle") or "").strip().lstrip("@").lower()
        e = (r.get("email") or "").strip().lower()
        if not (st in ONB or (e in saral_onb and not st.startswith(("affiliate", "posted", "declined", "dormant")))):
            continue
        onb_n += 1
        cid = (r.get("creator_id") or "").strip()
        if cid not in posted:
            continue
        c = posted[cid]
        moved.append({"creator_id": cid, "handle": h, "email": e, "name": r.get("name"), "from": st, "stories": c["stories"], "posts": c["posts"],
                      "has_invite_card": any(d == "invites" for d, _, _ in cards.get(cid, []))})
        if dry:
            continue
        r["status"] = "posted"
        r["notes"] = ((r.get("notes") or "") + f" | {dt.date.today():%d %b}: posted on sheet ({c['stories']} stories, {c['posts']} posts) -> posted (check_posted)").strip(" |")
        for d, f, cr in cards.get(cid, []):
            if d == "invites" or cr.get("archived") or cr.get("posted_flag"):
                continue
            cr["posted_flag"] = f"{c['stories']} story / {c['posts']} post on the sheet (seen {dt.datetime.now(IST):%d %b %H:%M} IST)"
            cr["stamp_status"] = "changed"
            cr["stamp_why"] = ((cr.get("stamp_why") + "; ") if cr.get("stamp_why") else "") + "She posted (story/post on the sheet): invite due"
            f.write_text(json.dumps(cr, ensure_ascii=False, indent=1), encoding="utf-8")
    # open cards of ANY other creator who posted (e.g. a conversation card), not invited / affiliate yet -> flagged too
    st_of = {(r.get("creator_id") or "").strip(): (r.get("status") or "") for r in rows}
    flagged = []
    for cid, c in posted.items():
        if st_of.get(cid, "").startswith("affiliate") or any(d == "invites" for d, _, _ in cards.get(cid, [])):
            continue
        for d, f, cr in cards.get(cid, []):
            if d == "invites" or cr.get("archived") or cr.get("posted_flag"):
                continue
            flagged.append(f"{d}/{cr.get('handle')}")
            if dry:
                continue
            cr["posted_flag"] = f"{c['stories']} story / {c['posts']} post on the sheet (seen {dt.datetime.now(IST):%d %b %H:%M} IST)"
            cr["stamp_status"] = "changed"
            cr["stamp_why"] = ((cr.get("stamp_why") + "; ") if cr.get("stamp_why") else "") + "She posted (story/post on the sheet): invite due"
            f.write_text(json.dumps(cr, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in flagged:
        print(f"  CHANGED {x} | She posted (story/post on the sheet): invite due")
    if moved and not dry:
        tmp = CSV.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        tmp.replace(CSV)
        with (HERE / "local_app" / "queue" / "posted_moves.jsonl").open("a", encoding="utf-8") as fh:
            for m in moved:
                fh.write(json.dumps({"at": dt.datetime.now(IST).isoformat(timespec="seconds"), **m}, ensure_ascii=False) + "\n")
    print(f"CHECK_POSTED sheet {how} | onboarded checked {onb_n} | posted -> moved to Posted: {len(moved)}{' (dry run)' if dry else ''}")
    for m in moved:
        print(f"  MOVED {m['handle'] or m['creator_id']} | {m['email']} | was {m['from']} | {m['stories']} stories, {m['posts']} posts"
              f"{' | invite card exists' if m['has_invite_card'] else ' | invite to draft'} | {m['creator_id']}")
    # invites still owed = Posted in our records, no invite card yet. Listed EVERY run (not only when she moves), so a
    # refresh of another stage can leave them for later without losing them.
    for r in rows:
        h = (r.get("handle") or "").strip().lstrip("@").lower()
        cid = (r.get("creator_id") or "").strip()
        if (r.get("status") or "") == "posted" and not any(d == "invites" for d, _, _ in cards.get(cid, [])):
            c = posted.get(cid, {"stories": 0, "posts": 0})
            print(f"  INVITE_DUE {h or cid} | {(r.get('email') or '').strip().lower()} | {c['stories']} stories, {c['posts']} posts | {cid}")
    for x in no_id:            # reported, never guessed: an open card with no creator_id and no known email
        print(f"  NO_CREATOR_ID {x} | this open card has no creator_id and its email is not in creators.csv: not checked")
    for p in (idx.get("problems") or []):
        print(f"  SHEET_ROW_NOT_COUNTED {p.get('tab')} row {p.get('row')} | {p.get('why')}")
    # follow-ups due (delivered 4+ days, no post, no card) from the SAME fresh copy (the user 15 Nov: one button reads the sheet)
    if not dry:
        import sheet_check
        try:
            sheet_check.check(idx)
        except Exception as e:
            print(f"FOLLOWUPS WARNING: {e}")
    return moved


if __name__ == "__main__":
    main(dry="--dry" in sys.argv)
