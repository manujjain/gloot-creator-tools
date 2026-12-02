"""Undo a Sent / Replied my own way logged from the local app (the user 16 Nov: he logged a card by mistake).

mark_sent.py does two things: sets "archived" on the card JSON, and updates the creator's row in data/creators.csv
(status, last_contact_date, notes), or adds a row when the creator is missing. To reverse that exactly:
  before(csv_path, stem, email)        -> snapshot of the creator's row, taken BEFORE mark_sent runs
  save(dir, cid, ...)                   -> writes the undo record AFTER mark_sent ran (with the row as mark_sent left it)
  undo(dir, cid, card_path, csv_path)   -> puts the card back (the "archived" entry moves to "undone_logs") and restores
                                           her status + last contact date (only if they are still as mark_sent left them); notes are append-only:
                                           the log's note stays and "log undone" is added after it
  listing(dir)                          -> today's logs that can still be undone
Rows are never deleted (project rule): a row that mark_sent ADDED stays, with a note that the log was undone.
Never sends anything. Used by local_app/server.py.
"""
import csv
import datetime as dt
import json
import pathlib
import re

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
COLS = ("creator_id", "email", "status", "last_contact_date", "notes")


def _cols(rows):
    """Column positions by header name (never by fixed position)."""
    return {k: rows[0].index(k) for k in COLS}


def _now():
    return dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def _rows(csv_path):
    with pathlib.Path(csv_path).open(encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


def _find(rows, creator_id, email):
    """Same match as mark_sent.py: by creator ID, else by email. NEVER by Instagram handle (data-ownership rule 1.0)."""
    cid, email, C = (creator_id or "").strip(), (email or "").strip().lower(), _cols(rows)
    for i, x in enumerate(rows[1:], 1):
        if cid and len(x) > C["status"] and x[C["creator_id"]] == cid:
            return i
    for i, x in enumerate(rows[1:], 1):
        if email and len(x) > C["status"] and x[C["email"]].strip().lower() == email:
            return i
    return None


def before(csv_path, stem, email, creator_id=""):
    """stem (the card's file name) is kept for the record only; it is never used to find her row."""
    rows = _rows(csv_path)
    i = _find(rows, creator_id, email)
    return {"rows": len(rows), "creator_id": rows[i][_cols(rows)["creator_id"]] if i else None, "row": list(rows[i]) if i else None}


def _safe(cid):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", cid)


def save(undo_dir, cid, folder, stem, email, name, how, snap, csv_path, creator_id=""):
    """Call right after mark_sent succeeded."""
    rows = _rows(csv_path)
    i = _find(rows, creator_id, email)
    rec = {"id": cid, "folder": folder, "stem": stem, "name": name, "how": how, "at": _now(), "before": snap,
           "after": {"creator_id": rows[i][_cols(rows)["creator_id"]] if i else None, "row": list(rows[i]) if i else None}, "undone": None}
    d = pathlib.Path(undo_dir)
    d.mkdir(exist_ok=True)
    (d / f"{_safe(cid)}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec


def listing(undo_dir, day=None):
    day = day or dt.datetime.now(IST).strftime("%Y-%m-%d")
    out = []
    for f in pathlib.Path(undo_dir).glob("*.json") if pathlib.Path(undo_dir).exists() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if str(r.get("at", ""))[:10] == day:
            out.append({"id": r["id"], "name": r.get("name") or r["id"], "how": r.get("how", ""), "at": r["at"], "undone": r.get("undone"), "verify": r.get("verify")})
    return sorted(out, key=lambda x: x["at"], reverse=True)


def undo(undo_dir, cid, card_path, csv_path):
    """-> (ok, message, needs_claude). Changes nothing unless the card is still archived by THIS log."""
    f = pathlib.Path(undo_dir) / f"{_safe(cid)}.json"
    if not f.exists():
        return False, "This log can't be undone here (no undo record: it was logged before undo existed, or by Claude). Ask Claude to reopen it.", False
    rec = json.loads(f.read_text(encoding="utf-8"))
    if rec.get("undone"):
        return False, "Already undone.", False
    card_path = pathlib.Path(card_path)
    card = json.loads(card_path.read_text(encoding="utf-8"))
    arch = card.get("archived")
    if not arch:
        return False, "The card is already open again.", False
    # 1. creators.csv first (if this part can't be done safely, nothing has been touched yet)
    rows = _rows(csv_path)
    after, bef = rec["after"], rec["before"]
    note, needs = "", False
    C = _cols(rows)
    S, L, N = C["status"], C["last_contact_date"], C["notes"]
    i = next((k for k, x in enumerate(rows[1:], 1) if x and x[C["creator_id"]] == after.get("creator_id")), None) if after.get("creator_id") else None
    changed = False
    if i is None:
        note, needs = "creators.csv: her row was not found, left as it is", True
    else:
        # Notes are APPEND-ONLY (knowledge/rules/data-ownership.md): the log's own note stays, "log undone" is added
        # after it, in the usual " | date: what (who)" form. Only status and last contact date go back.
        row, day = rows[i], _now()[:10]
        if bef.get("row") is None:               # the log added her row (via get_creator_id): the row stays
            what, needs = "log undone, her row was added by that log so its status needs a look", True
            note = "creators.csv: the row this log added stays (rows are never deleted); Claude should check its status"
        elif all(row[c] == after["row"][c] for c in (S, L)):
            row[S], row[L] = bef["row"][S], bef["row"][L]
            what = f"log undone, status back to {bef['row'][S] or '(empty)'}"
            note = f"creators.csv: {after['row'][S]} -> {bef['row'][S] or '(empty)'}, note kept and 'log undone' added"
        else:
            what, needs = "log undone, status left as it is (it changed after that log)", True
            note = "creators.csv: her status changed after this log, so it was left as it is ('log undone' noted)"
        row[N] = (row[N] + " | " if row[N] else "") + f"{day}: {what} (the user, local app)"
        changed = True
    if changed:
        p = pathlib.Path(csv_path)
        tmp = p.with_suffix(".csv.undo.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        tmp.replace(p)
    # 2. the card: open again; the log is kept under "undone_logs" (nothing is thrown away)
    card.pop("archived")
    card.setdefault("undone_logs", []).append({**arch, "undone_at": _now()})
    card_path.write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
    rec["undone"] = {"at": _now(), "csv": note}
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return True, f"Undone: the card is open again. {note}.", needs
