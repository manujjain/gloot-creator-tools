"""Log a Sent / Replied click from the Reply Queue's Posted creators or Onboarded/delivered tabs.

Usage: python mark_sent.py <followup|invite> <handle> <A|B|C|own> <ISO time, e.g. 2026-11-12T12:28>
- Archives the card (key "archived" in the JSON, so posted_tab.py stops showing it).
- data/creators.csv: sets status (followup -> followup_1, or the next followup_N if already followup_1/2;
  invite -> affiliate_invited), last_contact_date, and appends a note. If the creator has no row, her ID comes from
  tools/registry/creators_lib.py get_creator_id (the only place an ID is created); this script never invents one.
- Prints the sent text (empty for "own") so it can be passed to the communication agent's /sent flow.
Never sends anything.
"""
import csv
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
DIRS = {"followup": ROOT / "tools/order_status/followups", "invite": ROOT / "tools/order_status/invites",
        "recent": ROOT / "tools/order_status/recent_replies", "conv": ROOT / "tools/order_status/conv_replies"}   # recent = reply to her message; status unchanged
CSV = ROOT / "data/creators.csv"
KEY = {"A": "body", "B": "body_b", "C": "body_c", "D": "body_d"}


COLS = ("creator_id", "email", "status", "product_sent", "last_contact_date", "notes")


def _read():
    with CSV.open(encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


def main(kind, handle, ver, when, final_path=None):
    """final_path: optional text file with the exact final text from the Sent comment (page edits, e.g. starting line)."""
    f = DIRS[kind] / f"{handle}.json"
    r = json.loads(f.read_text(encoding="utf-8"))
    sent = "" if ver == "own" else r.get(KEY[ver], "")
    how = "Replied his own way (sent text unknown; draft not used)" if ver == "own" else f"Sent {ver} as is"
    if final_path:
        sent = pathlib.Path(final_path).read_text(encoding="utf-8").strip()
        how = ("Replied his own way (text from his page comment)" if ver == "own"
               else f"Sent {ver} with edits made in the page")
    r["archived"] = {"at": when, "how": how, **({"sent_text": sent} if sent else {})}
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")

    rows = _read()
    C = {k: rows[0].index(k) for k in COLS}          # columns by header name, never by position
    email = (r.get("email") or "").lower()
    note = f"{when[:10]}: {kind} {r.get('draft_id', '')} - {how}."
    # Whose row? Hard rules (knowledge/rules/data-ownership.md): by the card's creator ID, else by email, NEVER by
    # Instagram handle; and an ID is only ever created by creators_lib.get_creator_id (email-based). Never here.
    cid = (r.get("creator_id") or "").strip()
    hit = [i for i, x in enumerate(rows[1:], 1) if cid and len(x) > C["status"] and x[C["creator_id"]] == cid][:1]
    if not hit and email:
        hit = [i for i, x in enumerate(rows[1:], 1) if len(x) > C["status"] and x[C["email"]].strip().lower() == email][:1]
    added = False
    if not hit and email:                      # she has no row yet: get_creator_id adds it and gives her the ID
        sys.path.insert(0, str(ROOT / "tools" / "registry"))
        import creators_lib as cl
        cl.CSV = CSV
        n0 = len(rows)
        # The user 18 Nov: never pass the card's handle (cards guessed handles from email names); only Saral sets handles
        new_id = cl.get_creator_id(email, "", r.get("first_name", ""), "app Sent")
        rows = _read()
        added = len(rows) > n0
        hit = [i for i, x in enumerate(rows[1:], 1) if x and x[C["creator_id"]] == new_id][:1]
    if not hit:                                # no ID and no email: report it, guess nothing
        print("csv NOT updated: this card has no creator ID and no email, so her creators.csv row can't be identified "
              "(a handle never decides who a row belongs to). The card itself is archived.")
        print("---SENT---")
        print(sent)
        return
    x = rows[hit[0]]
    if kind == "invite":
        new = "affiliate_invited"
    elif kind == "recent":
        new = x[C["status"]] or "delivered"
    elif kind == "conv":
        new = r.get("status_after") or x[C["status"]] or "accepted"
    else:
        m = re.match(r"followup_(\d)", x[C["status"]] or "")
        new = f"followup_{min(3, int(m.group(1)) + 1)}" if m else "followup_1"
    old = x[C["status"]]; x[C["status"]] = new; x[C["last_contact_date"]] = when[:10]
    # product_sent is NEVER written from a card (the user 17 Nov): products come only from the Saral profile (order tool)
    x[C["notes"]] = (x[C["notes"]] + " | " if x[C["notes"]] else "") + note
    tmp = CSV.with_suffix(".csv.sent.tmp")              # atomic: a crash can't leave half a file
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)
    tmp.replace(CSV)
    print(f"csv {x[C['creator_id']]}{' (new row from get_creator_id)' if added else ''}: {old} -> {new}")
    print("---SENT---")
    print(sent)


if __name__ == "__main__":
    main(*sys.argv[1:6])
