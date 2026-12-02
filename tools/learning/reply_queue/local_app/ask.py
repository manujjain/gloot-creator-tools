"""Claude asks the user a question ON a card (local app), instead of guessing while drafting.
  python ask.py <card_id> "question"        e.g. python ask.py r-ame_field "Which Gloot products are halal-certified?"
  python ask.py --list                       open questions
  python ask.py --close <card_id> <qid>      mark answered/handled (after the draft is updated)
The card shows a highlighted "Claude needs your answer" box with an answer field + mic. His answer is queued
(action "answer") and wakes the session. Only for things only the user can know: never ask what the thread/rules answer.

Card-less questions (creator has NO card in the app; shown in the top bar's "Questions for you" panel, 23 Nov):
  python ask.py --creator C398 --name "Andy" --email x@y --thread <saral thread url> --ig <instagram url> "question"
  python ask.py --bulk <file.json>           list of {creator_id, name, email, question, thread, ig}
Stored under key q-<creator_id>. The same open (unanswered, not closed) question is never added twice.
Close one with: python ask.py --close q-C398 <qid>"""
import datetime as dt
import json
import pathlib
import sys

QFILE = pathlib.Path(__file__).resolve().parent / "queue" / "questions.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def load():
    try:
        return json.loads(QFILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save(qs):
    QFILE.parent.mkdir(exist_ok=True)
    QFILE.write_text(json.dumps(qs, ensure_ascii=False, indent=1), encoding="utf-8")


def ask_creator(qs, creator_id, text, name="", email="", thread="", ig=""):
    """Card-less question for one creator (key q-<creator_id>). Returns (key, qid, added?)."""
    creator_id, text = (creator_id or "").strip().upper(), (text or "").strip()
    if not creator_id.startswith("C") or not text:
        raise SystemExit(f"need a creator_id (C-number) and a question: {creator_id!r} {text!r}")
    key = "q-" + creator_id
    lst = qs.setdefault(key, [])
    dup = next((q for q in lst if q["q"].strip() == text and not q.get("answer") and not q.get("closed")), None)
    if dup:
        return key, dup["id"], False
    qid = max([q["id"] for q in lst] or [0]) + 1
    lst.append({"id": qid, "q": text, "asked_at": dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30"),
                "name": (name or "").strip(), "creator_id": creator_id, "email": (email or "").strip().lower(),
                "thread": (thread or "").strip(), "ig": (ig or "").strip()})
    return key, qid, True


def flags(args):
    """--creator X --name Y ... "question" -> (dict, question)."""
    opts, rest, i = {}, [], 0
    while i < len(args):
        if args[i] in ("--creator", "--name", "--email", "--thread", "--ig") and i + 1 < len(args):
            opts[args[i][2:]] = args[i + 1]; i += 2
        else:
            rest.append(args[i]); i += 1
    return opts, " ".join(rest)


if __name__ == "__main__":
    qs = load()
    if sys.argv[1:2] == ["--list"]:
        for cid, lst in qs.items():
            for q in lst:
                if not q.get("closed"):
                    print(cid, q["id"], "ANSWERED" if q.get("answer") else "open", "|", q["q"], "|", q.get("answer", ""))
    elif sys.argv[1:2] == ["--close"]:
        cid, qid = sys.argv[2], int(sys.argv[3])
        for q in qs.get(cid, []):
            if q["id"] == qid:
                q["closed"] = True
        save(qs); print("closed", cid, qid)
    elif sys.argv[1:2] == ["--creator"]:
        o, text = flags(sys.argv[1:])
        key, qid, added = ask_creator(qs, o.get("creator"), text, o.get("name"), o.get("email"), o.get("thread"), o.get("ig"))
        if added:
            save(qs)
        print("asked" if added else "already open", key, qid)
    elif sys.argv[1:2] == ["--bulk"]:
        items = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
        n_new = n_dup = 0
        for x in items:
            key, qid, added = ask_creator(qs, x.get("creator_id"), x.get("question"), x.get("name"), x.get("email"),
                                          x.get("thread"), x.get("ig"))
            n_new += added; n_dup += not added
            print("asked" if added else "already open", key, qid)
        if n_new:
            save(qs)
        print(f"{n_new} added, {n_dup} already open")
    else:
        cid, text = sys.argv[1], sys.argv[2]
        lst = qs.setdefault(cid, [])
        qid = max([q["id"] for q in lst] or [0]) + 1
        lst.append({"id": qid, "q": text, "asked_at": dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")})
        save(qs); print("asked", cid, qid)
