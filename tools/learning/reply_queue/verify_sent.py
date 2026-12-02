"""After a Sent click: what did the user REALLY send? (the user 16 Nov: he edits the email in Saral, then clicks Sent in the
app, so the logged draft text can't be trusted.)

The server reads her thread once from Saral in the background (read_one.py: read-only, guarded) and calls:
  compare(card, thread_file_json, logged_text, logged_at)  -> result dict (no side effects)
  apply(card_path, result, learn_path, undo_dir, cid)       -> writes the result on the archived card + learning log
Results:
  same           our newest email in her thread is the logged text
  edited         it differs: the REAL text is stored as archived.sent_text, the logged draft is kept as
                 archived.logged_text, how = "Sent X with edits made in Saral"
  own            he replied his own way and no text was logged: the real text is stored
  no_new_email   no email from us after the draft was written: nothing changed, flagged "not verified"
  read_failed    Saral could not be read: nothing changed, flagged "not verified"
Login links (magic_token) are never stored. Never sends anything; never writes to Saral.
"""
import datetime as dt
import json
import pathlib
import re

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MAGIC = re.compile(r"https?://\S*magic_token=\S*")


def _now():
    return dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def _t(s):
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def norm(s):
    """For comparing only: line ends and runs of spaces don't count as an edit."""
    s = MAGIC.sub("[dashboard link]", s or "").replace("\r", "")
    return re.sub(r"[ \t ]+", " ", re.sub(r"\s*\n\s*", "\n", s)).strip()


def clean(s):
    """What gets stored: the real text, minus login links."""
    return MAGIC.sub("[dashboard link]", (s or "").replace("\r", "")).strip()


def compare(card, thread_json, logged_text, logged_at, ver="A"):
    ours = [m for t in (thread_json or {}).get("threads") or [] for m in t.get("messages") or [] if m.get("ours") and _t(m.get("date"))]
    if not ours:
        return {"result": "no_new_email", "why": "no email from us in her thread"}
    newest = max(ours, key=lambda m: _t(m["date"]))
    when, at = _t(newest["date"]), _t(logged_at) or dt.datetime.now(IST)
    base = _t((card.get("stamp") or {}).get("our_last"))            # our newest email when the draft was written
    if base is None:
        base = at - dt.timedelta(hours=72)
    if when <= base:
        return {"result": "no_new_email", "why": f"our newest email in her thread ({when.astimezone(IST):%d %b %H:%M} IST) is from before this draft"}
    real = clean(newest.get("text") or "")
    if not real:
        return {"result": "no_new_email", "why": "our newest email has no readable text"}
    out = {"sent_at": when.astimezone(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30"), "sent_text": real}
    if not (logged_text or "").strip():
        return {"result": "own", **out}
    if norm(real) == norm(logged_text):
        return {"result": "same", **out}
    return {"result": "edited", **out}


def apply(card_path, res, learn_path, undo_dir=None, cid="", ver="A"):
    """Write the outcome. Returns a one-line summary. Does nothing if the card is no longer archived (e.g. undone)."""
    card_path = pathlib.Path(card_path)
    card = json.loads(card_path.read_text(encoding="utf-8"))
    arch = card.get("archived")
    if not isinstance(arch, dict):
        return "skipped: card is open again"
    r = res["result"]
    arch["verify"] = {"at": _now(), "result": r, **({"why": res["why"]} if res.get("why") else {}), **({"sent_at": res["sent_at"]} if res.get("sent_at") else {})}
    if r in ("edited", "own"):
        if r == "edited":
            arch["logged_text"] = arch.get("sent_text", "")
            arch["how"] = (f"Sent {ver} with edits made in Saral (real text read from Saral)" if ver != "own"
                           else "Replied his own way (real text read from Saral; differs from the text typed in the page)")
        else:
            arch["how"] = "Replied his own way (real text read from Saral)"
        arch["sent_text"] = res["sent_text"]
    card_path.write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
    if r in ("edited", "own", "same"):
        with pathlib.Path(learn_path).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "sent_verified", "card": cid, "result": r, "edited_in_saral": r == "edited", "sent_at": res.get("sent_at"),
                                 **({"sent_text": res["sent_text"]} if r != "same" else {}), "at": _now()}, ensure_ascii=False) + "\n")
    if undo_dir and cid:                        # shown in the page's "Logged today" list
        f = pathlib.Path(undo_dir) / (re.sub(r"[^a-zA-Z0-9_-]", "_", cid) + ".json")
        if f.exists():
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
                rec["verify"] = r
                f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception:
                pass
    return {"same": "sent text = logged text", "edited": "edited in Saral: real text stored", "own": "own reply: real text stored",
            "no_new_email": "not verified: " + res.get("why", ""), "read_failed": "not verified: " + res.get("why", "Saral not read")}[r]
