"""Close (archive) card files for the one-card-per-creator backend (the user 17 Nov). Used by local_app/server.py and refresh.py.

Archiving = the key "archived" = {"at": IST time, "how": "..."} on the card JSON (same as mark_sent.py), written in place
(the file's creation time is kept: the v2 importer orders drafts by it). Card files are NEVER deleted.
Every function takes the order_status folder as a parameter, so it can be tested on a copy.

  close_other_cards(os_dir, keep, creator_id, email, draft_id)  Sent / Replied my own way: archive the same creator's OTHER
                                                                open card files (all 5 folders). Match by creator_id, else
                                                                email; never by handle. -> list of {"folder","stem","how"}
  reopen(os_dir, closed)                                        Undo of the above: reopens only files still archived by it
  close_no_reply(path)                                          "No reply needed" clicked in the app
  close_replied_in_saral(os_dir, v2_cards, dry_run)             Refresh: drafts whose v2 card says you already replied in Saral
"""
import datetime as dt
import json
import pathlib

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
FOLDERS = ("invites", "followups", "recent_replies", "conv_replies", "to_review")
SAID_IN_SARAL = ("you replied in Saral", "you emailed her")
HOW_NO_REPLY = "No reply needed (the user clicked in the app)"
HOW_SARAL = "Replied directly in Saral (auto-closed on Refresh)"


def now():
    return dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def _load(p):
    try:
        r = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        return r if isinstance(r, dict) else None
    except Exception:
        return None


def _archive(p, r, how):
    r["archived"] = {"at": now(), "how": how}
    pathlib.Path(p).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")


def close_other_cards(os_dir, keep, creator_id, email, draft_id):
    """keep = path of the card that was just sent (never touched here)."""
    cid, em = (creator_id or "").strip(), (email or "").strip().lower()
    if not cid and not em:
        return []
    how = f"Replaced: {draft_id} was sent (one card per creator)"
    keep = pathlib.Path(keep).resolve()
    out = []
    for folder in FOLDERS:
        for f in sorted((pathlib.Path(os_dir) / folder).glob("*.json")):
            if f.resolve() == keep:
                continue
            r = _load(f)
            if not r or r.get("archived"):
                continue
            rc, re_ = (r.get("creator_id") or "").strip(), (r.get("email") or "").strip().lower()
            if cid and rc:
                same = rc == cid                      # both have an ID: the ID decides, nothing else
            else:
                same = bool(em) and re_ == em         # an ID is missing on one side: email (never the handle)
            if same:
                _archive(f, r, how)
                out.append({"folder": folder, "stem": f.stem, "how": how})
    return out


def reopen(os_dir, closed):
    """Undo: reopen files this module closed, only if they are still archived with the same 'how'."""
    n = 0
    for c in closed or []:
        f = pathlib.Path(os_dir) / c["folder"] / f"{c['stem']}.json"
        r = _load(f)
        a = (r or {}).get("archived")
        if isinstance(a, dict) and a.get("how") == c.get("how"):
            r.pop("archived")
            r.setdefault("undone_logs", []).append({**a, "undone_at": now()})
            f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
            n += 1
    return n


def close_no_reply(path):
    r = _load(path)
    if not r or r.get("archived"):
        return False
    _archive(path, r, HOW_NO_REPLY)
    return True


def close_replied_in_saral(os_dir, v2_cards, dry_run=False):
    """Archive a card's CURRENT draft file when its v2 status is 'sent' because you replied in Saral after it was written.
    -> list of (card_id, "folder/file.json", status_why)."""
    out = []
    for kf in sorted(pathlib.Path(v2_cards).glob("K*.json")):
        k = _load(kf)
        if not k or k.get("status") != "sent" or not str(k.get("status_why") or "").startswith(SAID_IN_SARAL):
            continue
        src = ((k.get("draft") or {}).get("source") or "")
        folder, _, name = src.partition("/")
        if folder not in FOLDERS or not name.endswith(".json") or "/" in name or "\\" in name:
            continue
        f = pathlib.Path(os_dir) / folder / name
        r = _load(f)
        if not r or r.get("archived"):
            continue
        if not dry_run:
            _archive(f, r, HOW_SARAL)
        out.append((k.get("card_id"), src, k.get("status_why")))
    return out
