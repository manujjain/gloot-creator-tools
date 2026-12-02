"""Delivery + posting check from the LIVE Google Sheet (read-only), run by refresh.py on a full Refresh (the user 15 Nov).

Saral doesn't know deliveries or posts, so this reads:
  - orders tab (Sheet1): status + delivery date per creator
  - "Creator stories" + "Creator posts" tabs: counted Gloot stories / feed posts per creator
and works out:
  1. POSTED NOW: an open card (follow-up / reply / conversation) whose creator now has a counted Gloot story or post
     and no invite yet -> the card is flagged "New activity: she posted" and goes to Claude (-> ambassador invite).
  2. FOLLOW-UP DUE: delivered 4+ days ago, no counted story/post, no open card anywhere, not followed up or invited
     before, not declined/dormant/affiliate -> listed for Claude to draft follow-ups (Delivered 4+ days tab).
Never writes to the sheet. Writes only the card JSON flags for (1).
"""
import csv
import datetime as dt
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
OS = ROOT / "tools" / "order_status"
FOLDERS = ["recent_replies", "followups", "conv_replies", "to_review", "invites"]
SAST = dt.timezone(dt.timedelta(hours=2))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SKIP_STATUS = ("declined", "dormant", "affiliate_invited", "affiliate_joined", "affiliate_active", "affiliate_declined")


def _int(x):
    try:
        return int(str(x).strip() or 0)
    except ValueError:
        return 0


def _handle(s):
    m = re.search(r"instagram\.com/([^/?#]+)", s or "")
    return (m.group(1) if m else (s or "")).strip().lstrip("@").lower()


def _delivered(s, now):
    try:
        d = dt.datetime.strptime((s or "").strip(), "%d %b, %I:%M%p").replace(year=now.year, tzinfo=SAST)
    except ValueError:
        return None
    return d.replace(year=now.year - 1) if d > now + dt.timedelta(days=1) else d


def check(pidx=None):
    """Follow-ups due, from the local sheet copy (posted_index.json) that "Check posted" refreshes (the user 15 Nov:
    the sheet is read only by that button)."""
    # who posted: the local copy of the posting tabs (posted_index.py; re-read only when the sheet changed)
    sys.path.insert(0, str(ROOT / "tools" / "learning" / "reply_queue"))
    import posted_index as pi
    pidx = pidx or pi.load_local()     # local copy only; it is refreshed by the "Check posted" button (the user 15 Nov)
    posted = {cid: c["stories"] + c["posts"] for cid, c in pi.posted_ids(pidx).items()}      # by creator ID, never by handle
    now = dt.datetime.now(SAST)
    # cards on disk
    # creators.csv: status per creator ID, and email -> ID (for cards that carry no creator_id yet). Never by handle.
    csv_status, id_of_email = {}, {}
    try:
        for row in csv.DictReader(open(ROOT / "data" / "creators.csv", encoding="utf-8", newline="")):
            csv_status[row.get("creator_id", "")] = row.get("status", "")
            if (row.get("email") or "").strip():
                id_of_email.setdefault(row["email"].strip().lower(), row.get("creator_id", ""))
    except Exception:
        pass
    open_by_id, any_invite, any_followup = {}, set(), set()
    for d in FOLDERS:
        for f in (OS / d).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            cid = (r.get("creator_id") or "").strip() or id_of_email.get((r.get("email") or "").strip().lower(), "")
            if not cid:
                continue
            if d == "invites":
                any_invite.add(cid)
            if d == "followups":
                any_followup.add(cid)
            if not r.get("archived"):
                open_by_id.setdefault(cid, []).append((d, f, r))
    # latest conversation activity per email (from the last inbox scan): no follow-up if anyone wrote in the last 3 days
    recent_activity = {}
    try:
        live = json.loads((ROOT / "tools/learning/reply_queue/live_stamps.json").read_text(encoding="utf-8"))["threads"]
        for v in live.values():
            ts = [dt.datetime.fromisoformat(x) for x in (v.get("her_last"), v.get("our_last")) if x]
            if ts:
                e0 = (v.get("email") or "").lower()
                recent_activity[e0] = max(ts + ([recent_activity[e0]] if e0 in recent_activity else []))
    except Exception:
        pass
    posted_now, followup_due, no_id = [], [], []
    # 1. (moved, the user 15 Nov) flagging cards of creators who posted is done ONLY by the "Check posted" button (check_posted.py)
    # 2. delivered 4+ days, nothing posted, no card
    for row in pidx.get("orders", []):
        if row.get("status") != "Delivered":
            continue
        dd = _delivered(row.get("delivered_at"), now)
        if not dd or (now - dd).days < 4:
            continue
        h, e = _handle(row.get("ig_url")), (row.get("email") or "").lower()        # h is only shown, never matched on
        cid = (row.get("creator_id") or "").strip() or id_of_email.get(e, "")
        if not cid:
            no_id.append(f"order sheet row {row.get('row') or '?'} ({e or 'no email'})")
            continue
        if cid in posted or cid in open_by_id:
            continue
        if cid in any_followup or cid in any_invite:
            continue
        last = recent_activity.get(e)
        if last and (dt.datetime.now(IST) - last).days < 3:      # a conversation is already going
            continue
        st = csv_status.get(cid, "")
        if st.startswith(SKIP_STATUS) or st in SKIP_STATUS:
            continue
        followup_due.append({"creator_id": cid, "handle": h, "email": e, "delivered": row.get("delivered_at"), "days": (now - dd).days,
                             "products": row.get("products", "")})
    print(f"SHEET | posted since their card: {len(posted_now)} | delivered 4+ days, no post, no card: {len(followup_due)}")
    for p in posted_now:
        print(f"  CHANGED {p} | She posted (story/post on the sheet): invite due")
    for x in followup_due:
        print(f"  FOLLOWUP_DUE @{x['handle']} {x['email']} | delivered {x['delivered']} ({x['days']} days) | {x['products']} | {x['creator_id']}")
    for x in no_id:            # reported, never guessed
        print(f"  NO_CREATOR_ID {x} | delivered order with no creator ID: not checked for a follow-up")
    return posted_now, followup_due


if __name__ == "__main__":
    check()
