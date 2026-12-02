"""Gigi Reply Queue - LOCAL APP (the user 15 Nov 2026).

Serves the current Reply Queue page (reply-queue.html, built by posted_tab.py) on http://127.0.0.1:8765
and handles its buttons directly, without Claude:
  Sent A/B/C, Replied my own way   -> logged instantly (mark_sent.py / archive_card.py), learning log entry
  Quick check / Refresh            -> refresh.py [--quick] (inbox check + stamps + rebuild)
  Quick edit, Detailed, Write reply, and ALL drafting that Refresh / Quick check / Draft new replies / Check this one /
  Check posted produce            -> background worker draft_worker.py (Round 1, 27 Nov; failed jobs: Retry in the app)
  Today panel + daily routine buttons (Round 1)   -> /api/today, /api/daily, /api/daily_start (today.js)
  decisions, Reject, answers, card-less work      -> queue/requests.jsonl  (the main chat)
Start:  python tools/learning/reply_queue/local_app/server.py      then open http://127.0.0.1:8765
Bound to 127.0.0.1 only. Never sends anything to creators. The claude.ai artifact is untouched.
"""
import datetime as dt
import http.server
import os
import json
import pathlib
import re
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
RQ = HERE.parent                                   # tools/learning/reply_queue
ROOT = RQ.parents[2]
PAGE = RQ / "reply-queue.html"
STAGING = False                                    # LIVE app (staging copy in local_app_staging/ has True)
QUEUE = pathlib.Path(os.environ["GLOOT_APP_QUEUE"]) if os.environ.get("GLOOT_APP_QUEUE") else HERE / "queue"   # env: TESTS ONLY
LIVE_QUEUE = QUEUE
QUEUE.mkdir(exist_ok=True)
REQ = QUEUE / "requests.jsonl"
LEARN = QUEUE / "learning_log.jsonl"
OS = ROOT / "tools" / "order_status"
KIND = {"p": ("invite", "invites"), "f": ("followup", "followups"), "r": ("recent", "recent_replies"),
        "v": ("conv", "conv_replies"), "t": (None, "to_review")}
KEY = {"A": "body", "B": "body_b", "C": "body_c", "D": "body_d"}
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PORT = int(os.environ.get("GLOOT_APP_PORT") or 8765)       # env: TESTS ONLY (a stub server next to the live one)
LOCK = threading.RLock()     # re-entrant: do_sent() holds it and calls log_learning(), which takes it again (a plain Lock hung every Sent)
REFRESH_LOCK = threading.Lock()
DRAFT_LOCK = threading.Lock()    # 27 Nov: 'Write reply' has its OWN lock. It used LOCK, which do_refresh holds for the whole refresh.py run
                                 # (~3 min full, ~1.5 min quick), so a draft request sat unanswered until Refresh ended. The worker has its own
                                 # lock file (one job at a time); this lock only stops two clicks starting the same email twice.
ENV = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


def now():
    return dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def run(*args, timeout=600):
    import os
    if STAGING:
        raise RuntimeError("staging copy is read-only: no script is run")
    r = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), args=[sys.executable, *map(str, args)], cwd=RQ, capture_output=True, text=True,
                       encoding="utf-8", timeout=timeout, env={**os.environ, **ENV})
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def rebuild():
    return run(RQ / "posted_tab.py", PAGE, PAGE)


def sanitize(h):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", h or "")


def find_card(cid):
    """card element id -> (kind, folder, file stem, json). Only OPEN (not archived) cards."""
    pre, _, rest = cid.partition("-")
    if pre not in KIND:
        return None
    kind, folder = KIND[pre]
    for f in sorted((OS / folder).glob("*.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not r.get("archived") and sanitize(r.get("handle")) == rest:
            return kind, folder, f.stem, r
    return None


def log_learning(entry):
    with LOCK, LEARN.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**entry, "at": now()}, ensure_ascii=False) + "\n")


def queue(entry):
    with REQ.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**entry, "at": now()}, ensure_ascii=False) + "\n")


PERS_REQ = QUEUE / "personalize_requests.jsonl"      # read by the Personalization window (NOT the main chat's requests.jsonl)
PERS_CSV = ROOT / "data" / "personalization.csv"
CREATORS = ROOT / "data" / "creators.csv"


def pers_sigs():
    """creator_id -> fingerprint of her rows in data/personalization.csv (missing = none yet)."""
    import csv
    import hashlib
    rows = {}
    try:
        with PERS_CSV.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                c = (r.get("creator_id") or "").strip()
                if c:
                    rows.setdefault(c, []).append(json.dumps(r, sort_keys=True, ensure_ascii=False))
    except FileNotFoundError:
        pass
    return {c: hashlib.sha1("\n".join(v).encode("utf-8")).hexdigest()[:16] for c, v in rows.items()}


def pers_pending():
    """creator_id -> her pending request: the latest request, while no later "done" line exists for her and her rows in
    personalization.csv are unchanged since the request (new options / a no-option reason end it)."""
    last = {}
    if PERS_REQ.exists():
        for line in PERS_REQ.read_text(encoding="utf-8").splitlines():
            try:
                x = json.loads(line)
            except Exception:
                continue
            c = str(x.get("creator_id") or "").strip()
            if c:
                last[c] = x
    sigs = pers_sigs()
    return {c: x for c, x in last.items() if not x.get("done") and sigs.get(c, "") == x.get("options_before", "")}


def do_personalize(d):
    """One personal-line request for ONE creator, by creator_id (never a handle)."""
    import csv
    cid, card, email = str(d.get("creator_id") or "").strip(), str(d.get("card_id") or "").strip(), str(d.get("email") or "").strip()
    if not re.fullmatch(r"C\d+", cid):
        return {"ok": False, "error": "This card has no Creator ID, so nothing was requested (creators are never looked up by Instagram handle)."}
    with CREATORS.open(encoding="utf-8", newline="") as fh:
        row = next((r for r in csv.DictReader(fh) if (r.get("creator_id") or "").strip() == cid), None)
    if row is None:
        return {"ok": False, "error": f"{cid} is not in data/creators.csv: nothing requested."}
    found = find_card(card) if card else None
    if found and (found[3].get("creator_id") or "").strip() not in ("", cid):
        return {"ok": False, "error": f"card {card} belongs to {found[3].get('creator_id')}, not {cid}: nothing requested."}
    with LOCK:
        p = pers_pending().get(cid)
        if p:
            return {"ok": True, "already": True, "at": p.get("at", ""), "msg": "Already requested at " + str(p.get("at", ""))[11:16] + ", still waiting for Personalization."}
        entry = {"creator_id": cid, "email": email or (row.get("email") or "").strip(), "card_id": card, "who": str(d.get("who") or "")[:200],
                 "options_before": pers_sigs().get(cid, ""), "at": now()}
        with PERS_REQ.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"ok": True, "at": entry["at"], "msg": "Sent to Personalization."}


def do_sent(d):
    cid, ver, text, who = d.get("id", ""), d.get("ver", "own"), (d.get("text") or "").strip(), d.get("who", "")
    if "magic_token" in text:                                      # never store login tokens
        text = re.sub(r"https?://\S*magic_token=\S*", "[dashboard link]", text)
    with LOCK:
        if re.fullmatch(r"c\d+", cid):                             # original Reply queue card
            code, out = run(RQ / "archive_card.py", PAGE, PAGE, cid)
            if code:
                return {"ok": False, "error": out[-400:]}
            rebuild()
            log_learning({"type": "sent", "card": cid, "who": who, "ver": ver, "sent_text": text, "source": "queue card"})
            return {"ok": True, "msg": f"Logged {'as your own reply' if ver == 'own' else 'Sent ' + ver}. Archived."}
        found = find_card(cid)
        if not found:
            return {"ok": False, "error": f"open card {cid} not found (already logged?)"}
        kind, folder, stem, r = found
        if kind is None:                                           # To review card: a decision, not a send
            queue({"action": "review_decision", "id": cid, "who": who, "text": d.get("label", ""), "file": f"{folder}/{stem}"})
            return {"ok": True, "msg": "Queued for Claude."}
        args = [RQ / "mark_sent.py", kind, stem, ver, now()[:19]]
        tmp = None
        draft = (r.get(KEY.get(ver, ""), "") or "").strip()
        if text and (ver == "own" or text != draft):                # edited in the page, or his own text
            tmp = QUEUE / f"_sent_{stem}.txt"
            tmp.write_text(text, encoding="utf-8")
            args.append(tmp)
        csv_path = ROOT / "data" / "creators.csv"
        try:                                                       # snapshot of her creators.csv row, so this log can be undone
            snap = undo_sent.before(csv_path, stem, r.get("email"), creator_id=r.get("creator_id") or "")   # by ID, else email; never by handle
        except Exception:
            snap = None
        code, out = run(*args)
        if tmp:
            tmp.unlink(missing_ok=True)
        if code:
            return {"ok": False, "error": out[-400:]}
        # one card per creator (the user 17 Nov): her OTHER open card files are closed too (by creator_id, else email; never handle)
        try:
            closed = card_close.close_other_cards(OS, OS / folder / f"{stem}.json", r.get("creator_id"), r.get("email"), r.get("draft_id") or stem)
        except Exception as e:
            closed = []
            print("other cards of this creator not closed:", e, flush=True)
        saved = False
        if snap is not None:
            try:
                rec = undo_sent.save(UNDO, cid, folder, stem, r.get("email"), r.get("first_name") or r.get("handle") or cid,
                                     "your own reply" if ver == "own" else f"Sent {ver}", snap, csv_path, creator_id=r.get("creator_id") or "")
                rec["also_closed"] = closed                     # Undo reopens them too (do_unsent)
                (UNDO / f"{undo_sent._safe(cid)}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
                saved = True
            except Exception as e:
                print("undo record not saved:", e, flush=True)
        if closed and not saved:                                # no undo record: keep a trace so Claude can reopen them
            log_learning({"type": "auto_close", "card": cid, "file": f"{folder}/{stem}", "closed": closed,
                          "note": "closed because this creator's other card was sent; Undo in the app can't reopen these"})
        rebuild()
        verify_later({"id": cid, "folder": folder, "stem": stem, "email": r.get("email") or "", "ver": ver,
                      "text": text if ver == "own" else (text or draft), "at": now()})
        log_learning({"type": "sent", "card": cid, "file": f"{folder}/{stem}", "who": who, "ver": ver,
                      "draft_id": r.get("draft_id"), "edited": bool(tmp and ver != "own"), "sent_text": text or draft,
                      **({"pick": d["pick"]} if isinstance(d.get("pick"), dict) else {})})   # personal line / position / invite / opener he picked
        how = "your own reply (text from Saral on the next check)" if ver == "own" and not text else (
            "your own reply" if ver == "own" else f"Sent {ver}" + (" with your edits" if tmp else " as is"))
        extra = ""
        if "csv NOT updated" in out:               # no creator ID and no email on the card: her row was not guessed
            queue({"action": "sent_no_creator", "id": cid, "who": who, "text": "Logged and archived, but creators.csv was NOT updated: "
                   "the card has no creator_id and no email, so her row can't be identified (never matched by handle)."})
            extra = " creators.csv not updated (the card has no creator ID or email): Claude was told."
        if closed:
            extra += f" Her other open card{'s' if len(closed) > 1 else ''} ({', '.join(c['folder'] + '/' + c['stem'] for c in closed)}) closed too."
        return {"ok": True, "msg": f"Logged: {how}. Archived.{extra}"}


def do_no_reply(d):
    """'No reply needed' (the user 17 Nov): the card is archived right away; the request is still queued so the log stays."""
    cid = d.get("id") or ""
    entry = {k: d.get(k) for k in ("action", "id", "who", "text", "email")}
    with LOCK:
        found = find_card(cid) if not re.fullmatch(r"c\d+", cid) else None
        if not found:                                           # not an open card file (old queue card / already closed): queue only
            queue(entry)
            return {"ok": True, "msg": "Queued for Claude. The card updates when it's done."}
        kind, folder, stem, r = found
        card_close.close_no_reply(OS / folder / f"{stem}.json")
        queue({**entry, "file": f"{folder}/{stem}", "archived_by_app": True})
        rebuild()
    return {"ok": True, "archived": True, "msg": "No reply needed: archived."}


UNDO = QUEUE / "undo"          # one record per log made in the app (undo_sent.py)
sys.path.insert(0, str(RQ))
import undo_sent  # noqa: E402
import card_close  # noqa: E402


import verify_sent  # noqa: E402
sys.path.insert(0, str(HERE))
import filters_data  # noqa: E402

# ---- After a Sent click: read her thread once from Saral in the background and store what was REALLY sent
# (the user 16 Nov: he edits in Saral, then clicks Sent). Read-only (read_one.py), one read at a time (REFRESH_LOCK).
VERIFY_OFF = QUEUE / "verify_sent.off"        # create this (empty) file to switch the background read off
_VJOBS, _VLOCK, _VSTATE = [], threading.Lock(), {"thread": None, "stopped": ""}


def verify_later(job, delay=0):
    if VERIFY_OFF.exists() or _VSTATE["stopped"] or not (job.get("email") or "").strip():
        return False
    with _VLOCK:
        _VJOBS.append({**job, "not_before": time.time() + delay})
        if not (_VSTATE["thread"] and _VSTATE["thread"].is_alive()):
            _VSTATE["thread"] = threading.Thread(target=_verify_worker, daemon=True)
            _VSTATE["thread"].start()
    return True


def _verify_worker():
    while True:
        with _VLOCK:
            if not _VJOBS:
                _VSTATE["thread"] = None
                return
            job = next((j for j in _VJOBS if j["not_before"] <= time.time()), None)
            if job:
                _VJOBS.remove(job)
        if not job:
            time.sleep(5)
            continue
        try:
            _verify_one(job)
        except Exception as e:
            print(f"{now()} VERIFY {job.get('id')}: error {e}", flush=True)


def _verify_one(job):
    email = job["email"].strip().lower()
    card_path = OS / job["folder"] / f"{job['stem']}.json"
    with REFRESH_LOCK:                     # the same lock as Refresh / Check this one: never two Saral readers at once
        for _try in range(2):              # Saral sometimes times out loading the inbox: one retry
            code, out = run(ROOT / "tools" / "learning" / "read_one.py", email, timeout=300)
            if (code == 0 and "verifier OK" in out) or "VERIFIER" in out:
                break
    if "VERIFIER" in out:                  # the reader's own safety check tripped: stop reading for this run, tell Claude
        _VSTATE["stopped"] = "Saral flags changed during a read"
        queue({"action": "verify_stopped", "id": job["id"], "text": "Background check of sent texts STOPPED: read_one.py reported "
               "changed unread/star/archive flags in Saral. Check Saral. It stays off until the app is restarted."})
        res = {"result": "read_failed", "why": "stopped: Saral flags changed during a read"}
    elif code != 0 or "verifier OK" not in out:
        res = {"result": "read_failed", "why": (out.strip().splitlines() or ["Saral not read"])[-1][:160]}
    else:
        th = json.loads((ROOT / "tools" / "learning" / "output" / "threads" / f"{email}.json").read_text(encoding="utf-8"))
        res = verify_sent.compare(json.loads(card_path.read_text(encoding="utf-8")), th, job.get("text", ""), job["at"], job["ver"])
        if res["result"] == "no_new_email" and not job.get("retried"):
            if verify_later({**job, "retried": True}, delay=600):      # he may press Sent just before sending: one more look in 10 min
                print(f"{now()} VERIFY {job['id']}: no new email from us yet, looking again in 10 min", flush=True)
                return
    with LOCK:
        msg = verify_sent.apply(card_path, res, LEARN, UNDO, job["id"], job["ver"])
    print(f"{now()} VERIFY {job['id']}: {msg}", flush=True)


def do_unsent(d):
    """Undo a Sent / Replied my own way that was logged in the app (the user 16 Nov): card open again, creators.csv row back."""
    cid = d.get("id") or ""
    pre, _, rest = cid.partition("-")
    if pre not in KIND or KIND[pre][0] is None:
        return {"ok": False, "error": "This kind of card can't be undone from the app. Ask Claude to reopen it."}
    with LOCK:
        f = next((x for x in sorted((OS / KIND[pre][1]).glob("*.json")) if _handle_is(x, rest)), None)
        if not f:
            return {"ok": False, "error": f"card file for {cid} not found"}
        ok, msg, needs = undo_sent.undo(UNDO, cid, f, ROOT / "data" / "creators.csv")
        if not ok:
            return {"ok": False, "error": msg}
        try:                                                    # her other cards closed by that Sent: open again too
            rec = json.loads((UNDO / f"{undo_sent._safe(cid)}.json").read_text(encoding="utf-8"))
            n = card_close.reopen(OS, rec.get("also_closed"))
            if n:
                msg += f" Her other card{'s' if n > 1 else ''} ({n}) open again too."
        except Exception as e:
            print("other cards not reopened:", e, flush=True)
        rebuild()
        log_learning({"type": "undo", "card": cid, "file": f"{KIND[pre][1]}/{f.stem}", "who": d.get("who", ""),
                      "note": "the 'sent' entry for this card just before this line was a mistake: ignore it"})
        if needs:
            queue({"action": "undo_check_csv", "id": cid, "who": d.get("who", ""), "text": msg})
    return {"ok": True, "msg": msg + (" Sent to Claude to check." if needs else "")}


def _handle_is(path, rest):
    try:
        return sanitize(json.loads(path.read_text(encoding="utf-8")).get("handle")) == rest
    except Exception:
        return False


def queue_cards():
    """Original Reply queue cards (cNNN): Saral stage + conversation stamp, so the page can show them in their real
    stage tab (the user 15 Nov). Live values come from the last inbox check (live_stamps.json). The baseline is the
    'her_last' recorded in the card's draft file (tools/learning/output/drafts/<N>.json) when it was drafted."""
    try:
        live_all = json.loads((RQ / "live_stamps.json").read_text(encoding="utf-8"))
    except Exception:
        live_all = {}
    live, checked = live_all.get("threads", {}), live_all.get("checked_at")
    html = PAGE.read_text(encoding="utf-8")
    arch = html.find('id="archlist"')
    out = {}
    for m in re.finditer(r'<article class="card[^"]*" id="(c(\d+))"', html):
        if arch > 0 and m.start() > arch:
            continue
        cid, n = m.group(1), int(m.group(2))
        seg = html[m.start(): html.find("</article>", m.start())]
        t = re.search(r"threadId=([0-9a-f]+)", seg)
        lv = live.get(t.group(1)) if t else None
        base_txt, base_dt = "", None
        for name in (f"{n}.json", f"{n:03d}.json"):
            f = ROOT / "tools/learning/output/drafts" / name
            if f.exists():
                try:
                    base_txt = json.loads(f.read_text(encoding="utf-8")).get("her_last") or ""
                except Exception:
                    pass
                break
        mm = re.match(r"\s*(\d{1,2} [A-Z][a-z]{2})(?: (\d{1,2}:\d{2}))?", base_txt)
        if mm:
            try:
                base_dt = dt.datetime.strptime(mm.group(1) + " 2026 " + (mm.group(2) or "23:59"), "%d %b %Y %H:%M").replace(tzinfo=IST)
            except ValueError:
                base_dt = None
        rec = {"stage": (lv or {}).get("stage") or "", "email": ((lv or {}).get("email") or "").lower(), "checked_at": checked, "baseline": base_txt[:80],
               "her_last": (lv or {}).get("her_last"), "our_last": (lv or {}).get("our_last"), "status": "unknown", "why": ""}
        if lv and base_dt:
            why = []
            if lv.get("her_last") and dt.datetime.fromisoformat(lv["her_last"]) > base_dt + dt.timedelta(hours=6):
                why.append("She wrote again " + dt.datetime.fromisoformat(lv["her_last"]).strftime("%d %b %H:%M IST").lstrip("0"))
            if lv.get("our_last") and dt.datetime.fromisoformat(lv["our_last"]) > base_dt:
                why.append("You replied " + dt.datetime.fromisoformat(lv["our_last"]).strftime("%d %b %H:%M IST").lstrip("0"))
            rec["status"], rec["why"] = ("changed", "; ".join(why)) if why else ("current", "")
        elif lv:                                 # no date in the old draft file: baseline = first check (kept)
            bf = QUEUE / "queue_stamps.json"
            try:
                bs = json.loads(bf.read_text(encoding="utf-8"))
            except Exception:
                bs = {}
            if cid not in bs:
                bs[cid] = {"her_last": lv.get("her_last"), "our_last": lv.get("our_last"), "set_at": now()}
                bf.write_text(json.dumps(bs, indent=1), encoding="utf-8")
            b = bs[cid]
            why = []
            if lv.get("her_last") and b.get("her_last") and lv["her_last"] > b["her_last"]:
                why.append("She wrote again " + dt.datetime.fromisoformat(lv["her_last"]).strftime("%d %b %H:%M IST").lstrip("0"))
            if lv.get("our_last") and lv["our_last"] > max(x for x in (b.get("our_last"), b.get("her_last"), "") if x is not None):
                why.append("You replied " + dt.datetime.fromisoformat(lv["our_last"]).strftime("%d %b %H:%M IST").lstrip("0"))
            rec["status"], rec["why"] = ("changed", "; ".join(why)) if why else ("current", "")
            rec["baseline"] = "first check " + b["set_at"][:16].replace("T", " ")
        else:
            rec["why"] = "No live Saral thread found for this card's link"
        out[cid] = rec
    return out


NOTIF = QUEUE / "notifications.json"     # [{id, at, kind, card, title, text, read}]
KNOWN = QUEUE / "known_cards.json"       # snapshot used to detect new / rewritten / changed cards
_NLOCK = threading.Lock()


def _card_states():
    import hashlib
    out = {}
    for pre, (kind, folder) in KIND.items():
        for f in (OS / folder).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if r.get("archived"):
                continue
            cid = f"{pre}-{sanitize(r.get('handle'))}"
            body = "\u0001".join(r.get(k) or "" for k in ("body", "body_b", "body_c", "body_d"))
            out[cid] = {"name": r.get("first_name") or r.get("handle"), "h": hashlib.md5(body.encode("utf-8")).hexdigest(),
                        "st": r.get("stamp_status") or "", "why": r.get("stamp_why") or "", "draft_id": r.get("draft_id") or ""}
    return out


def notifications():
    """Detect new / rewritten / changed cards and new questions since the last look; store them (survive reloads)."""
    with _NLOCK:
        try:
            notes = json.loads(NOTIF.read_text(encoding="utf-8"))
        except Exception:
            notes = []
        try:
            known = json.loads(KNOWN.read_text(encoding="utf-8"))
        except Exception:
            known = None
        cur = _card_states()
        qs = load_q()
        seen_q = set((known or {}).get("__questions__", {}).get("ids", []))
        stamp = now()
        nid = max([n["id"] for n in notes] or [0])

        def add(kind, card, title, text):
            nonlocal nid
            nid += 1
            notes.append({"id": nid, "at": stamp, "kind": kind, "card": card, "title": title, "text": text, "read": False})
        if known is None:                     # first run: start from today's drafts so nothing from today is missed
            today = dt.datetime.now(IST).strftime("%Y%m%d")
            for cid, v in cur.items():
                if today in v["draft_id"]:
                    add("new", cid, f"New draft: {v['name']}", "Drafted today")
        else:
            for cid, v in cur.items():
                old = known.get(cid)
                if old is None:
                    add("new", cid, f"New draft: {v['name']}", "A new card was drafted")
                elif old.get("h") != v["h"]:
                    add("upd", cid, f"Draft rewritten: {v['name']}", "The draft text changed: open the card and press Load it if shown")
                if v["st"] == "changed" and (old is None or old.get("why") != v["why"]):
                    add("activity", cid, f"New activity: {v['name']}", v["why"])
        for cid, lst in qs.items():
            for q in lst:
                key = f"{cid}#{q['id']}"
                if not q.get("answer") and not q.get("closed") and key not in seen_q:
                    add("question", cid, "Question for you" + (f": {q['name']} · {q.get('creator_id', '')}" if q.get("name") else ""), q["q"][:160])
                    seen_q.add(key)
        cur["__questions__"] = {"ids": sorted(seen_q)}
        KNOWN.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
        notes = notes[-300:]
        NOTIF.write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
        return notes


def notif_read(d):
    with _NLOCK:
        try:
            notes = json.loads(NOTIF.read_text(encoding="utf-8"))
        except Exception:
            notes = []
        for n in notes:
            if d.get("all") or n["id"] == d.get("id"):
                n["read"] = True
        NOTIF.write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True}


def fresh():
    """Cards drafted (draft_id dated today/yesterday) or revised in the last 24 h -> 'new' / 'upd' markers on the page."""
    today = dt.datetime.now(IST)
    days = {today.strftime("%Y%m%d")}                       # drafted today (IST)
    out = {"new": [], "upd": []}
    for pre, (kind, folder) in KIND.items():
        for f in (OS / folder).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if r.get("archived"):
                continue
            cid = f"{pre}-{sanitize(r.get('handle'))}"
            revs = [x for x in (r.get("revisions") or []) if isinstance(x, dict)]
            if revs and str(revs[-1].get("at", ""))[:10] >= (today - dt.timedelta(days=1)).strftime("%Y-%m-%d"):
                out["upd"].append(cid)
            elif any(d in (r.get("draft_id") or "") for d in days):
                out["new"].append(cid)
    return out


def our_status():
    """email -> creators.csv status."""
    import csv
    try:
        with (ROOT / "data" / "creators.csv").open(encoding="utf-8") as fh:
            return {(r.get("email") or "").strip().lower(): (r.get("status") or "") for r in csv.DictReader(fh) if (r.get("email") or "").strip()}
    except Exception:
        return {}


def affiliate_emails():
    """Creators we invited to the affiliate program (creators.csv status affiliate_*). Our side decides the Affiliate tab,
    not Saral: most affiliates are still 'Posted' / 'Onboarded' in Saral (the user 15 Nov)."""
    import csv
    try:
        with (ROOT / "data" / "creators.csv").open(encoding="utf-8") as fh:
            return {(r.get("email") or "").strip().lower() for r in csv.DictReader(fh)
                    if (r.get("status") or "").startswith("affiliate") and (r.get("email") or "").strip()}
    except Exception:
        return set()


def newest_stage(live):
    """email -> Saral stage of her newest thread (= her current stage; older threads can carry an old stage)."""
    best = {}
    for v in live.values():
        em = (v.get("email") or "").lower()
        t = max([x for x in (v.get("her_last"), v.get("our_last")) if x] or [""])
        if em and (em not in best or t > best[em][0]):
            best[em] = (t, (v.get("stage") or "").lower())
    return {k: s for k, (_, s) in best.items()}


def invited_or_affiliate(e, sg, newest, ostat):
    """Invited tab (the user 24 Nov): 'invited' when her current Saral stage is INVITED, else our status affiliate_invited;
    'active affiliate' when Saral says Active affiliate or we have her as another affiliate_* status; None otherwise
    (the old stage rules apply). Live data only, no hard-coded creators."""
    e = (e or "").lower()
    cur = (newest.get(e) or sg or "").lower()
    s = ostat.get(e, "")
    if cur == "invited":
        return "invited"
    if cur == "active affiliate":
        return "active affiliate"
    if s == "affiliate_invited":
        return "invited"
    if s.startswith("affiliate"):
        return "active affiliate"
    if (sg or "").lower() in ("invited", "active affiliate"):    # this thread says so, her newest doesn't: keep the thread's
        return (sg or "").lower()
    return None


def stages():
    """Saral stage mirror for the 'Reached out' / 'In conversation' tabs (the user 15 Nov: those Saral stages are accurate).
    cards: open card id -> Saral stage of its thread.  nocard: stage -> creators in that stage with no open card."""
    try:
        live = json.loads((RQ / "live_stamps.json").read_text(encoding="utf-8")).get("threads", {})
    except Exception:
        live = {}
    cards, carded_emails = {}, set()
    # "Sort: latest reply first" (the user 19 Nov): card id -> time of HER newest email, across all her threads
    her_by_email = {}
    for v in live.values():
        em, h = (v.get("email") or "").lower(), v.get("her_last")
        if em and h and h > her_by_email.get(em, ""):
            her_by_email[em] = h
    her_map = {}

    def her_of(e, lv, extra=()):
        c = [x for x in (her_by_email.get(e), (lv or {}).get("her_last"), *extra) if x]
        return max(c) if c else None
    aff = affiliate_emails()
    ostat = our_status()
    posted_e = {e for e, st in ostat.items() if st == "posted"}
    newest = newest_stage(live)

    def ours(e, sg):        # our records decide after Onboarded (the user 15 Nov): affiliate -> Affiliate, posted -> Posted
        inv = invited_or_affiliate(e, sg, newest, ostat)     # Invited tab (the user 24 Nov)
        if inv:
            return inv
        if e in posted_e and (sg or "").lower() in ("onboarded", "in conversation", "reached out", ""):
            return "posted"
        return sg
    for pre, (kind, folder) in KIND.items():
        for f in (OS / folder).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if r.get("archived"):
                continue
            m = re.search(r"threadId=([0-9a-f]+)", r.get("thread_url") or "")
            lv = live.get(m.group(1)) if m else None
            e = (r.get("email") or (lv or {}).get("email") or "").lower()
            if e:
                carded_emails.add(e)
            if lv:
                cards[f"{pre}-{sanitize(r.get('handle'))}"] = ours(e, lv.get("stage", ""))
            elif e and f"{pre}-{sanitize(r.get('handle'))}" not in cards:
                # card for a thread the live check hasn't seen yet (new reply): her current stage from her other
                # threads / our records, so an Invited or Affiliate creator never falls back to Onboarded (the user 24 Nov).
                # Other stages keep the old behaviour (no entry).
                inv = invited_or_affiliate(e, newest.get(e, ""), newest, ostat)
                if inv:
                    cards[f"{pre}-{sanitize(r.get('handle'))}"] = inv
            cl = r.get("live") or {}
            her_map[f"{pre}-{sanitize(r.get('handle'))}"] = her_of(e, lv, (cl.get("her_last"), *(t.get("her_last") for t in cl.get("all_threads") or [])))
    for cid, v in queue_cards().items():
        cards[cid] = ours(v.get("email"), v.get("stage", ""))
        her_map[cid] = her_of((v.get("email") or "").lower(), None, (v.get("her_last"),))
    html = PAGE.read_text(encoding="utf-8")
    for t in re.findall(r'<article class="card[^"]*" id="c\d+".*?threadId=([0-9a-f]+)', html, flags=re.S):
        if t in live:
            carded_emails.add((live[t].get("email") or "").lower())
    nocard = {"reached out": [], "in conversation": [], "invited": [], "active affiliate": []}
    for tid, v in live.items():
        em = (v.get("email") or "").lower()
        # Invited / Affiliate decided per creator (her current stage), not per thread (the user 24 Nov)
        st = invited_or_affiliate(em, v.get("stage"), newest, ostat) or (v.get("stage") or "").lower()
        if st not in nocard or em in carded_emails:
            continue
        her, our = v.get("her_last"), v.get("our_last")
        nocard[st].append({"thread_id": tid, "email": v.get("email"), "name": v.get("name") or v.get("email"),
                           "her_last": her, "our_last": our, "snippet": v.get("snippet", ""), "tags": v.get("tags", []),
                           "who_last": "her" if her and (not our or her > our) else "us"})
    # invited + affiliates: one row per creator (her newest thread)
    for sk in ("invited", "active affiliate"):
        best = {}
        for x in nocard[sk]:
            k = (x["email"] or "").lower(); t = max(y for y in (x["her_last"], x["our_last"], "") if y is not None)
            if k not in best or t > best[k][0]:
                best[k] = (t, x)
        nocard[sk] = [x for _, x in best.values()]
    for k in nocard:
        nocard[k].sort(key=lambda x: max(y for y in (x["her_last"], x["our_last"], "") if y is not None), reverse=True)
    return {"cards": cards, "nocard": nocard, "her": her_map}


_PROF = {"at": 0, "map": {}}


def profiles():
    """card id -> Saral profile link. READ-ONLY: card JSON 'saral_profile', else 'Profile link' from the LOCAL sheet copy
    (posted_index.json, refreshed only by the "Check posted" button - the user 15 Nov: never read the sheet otherwise).
    Matched by the card's creator ID, else by its email; never by Instagram handle. Cached 10 minutes."""
    if time.time() - _PROF["at"] < 600:
        return _PROF["map"]
    by_id, by_email, lib = {}, {}, {}
    try:                                    # first choice: the creator library (one source of facts, by creator ID)
        sys.path.insert(0, str(ROOT / "tools" / "registry"))
        import creators_lib as cl
        lib = {cid: c.get("saral_profile") for cid, c in cl.all_creators(cl.load_all()).items() if c.get("saral_profile")}
    except Exception as e:
        print("profiles: creators_lib not read:", e, flush=True)
    try:
        rows = json.loads((RQ / "posted_index.json").read_text(encoding="utf-8")).get("orders", [])
        for row in rows:
            if row.get("profile_url"):
                if (row.get("creator_id") or "").strip():
                    by_id.setdefault(row["creator_id"].strip(), row["profile_url"])
                if (row.get("email") or "").strip():
                    by_email.setdefault(row["email"].strip().lower(), row["profile_url"])
    except Exception as e:
        print("profiles: local sheet copy not read:", e, flush=True)
    out = {}
    for pre, (kind, folder) in KIND.items():
        for f in (OS / folder).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if r.get("archived"):
                continue
            cid = (r.get("creator_id") or "").strip()
            url = lib.get(cid) or r.get("saral_profile") or by_id.get(cid) or by_email.get((r.get("email") or "").strip().lower())
            if url:
                out[f"{pre}-{sanitize(r.get('handle'))}"] = url
    _PROF.update(at=time.time(), map=out)
    return out


QFILE = QUEUE / "questions.json"      # Claude's questions on cards: {card_id: [{id, q, asked_at, answer, answered_at}]}


def load_q():
    try:
        return json.loads(QFILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def do_answer(d):
    cid, qid, ans = d.get("id", ""), d.get("qid"), (d.get("answer") or "").strip()
    if not ans:
        return {"ok": False, "error": "Type or say an answer first."}
    with LOCK:
        qs = load_q()
        q = next((x for x in qs.get(cid, []) if x.get("id") == qid), None)
        if not q:
            return {"ok": False, "error": "Question not found."}
        q["answer"], q["answered_at"] = ans, now()
        QFILE.write_text(json.dumps(qs, ensure_ascii=False, indent=1), encoding="utf-8")
    req = {"action": "answer", "id": cid, "who": d.get("who", ""), "text": f"Q: {q['q']}\nA: {ans}"}
    if cid.startswith("q-"):          # card-less question (ask.py --creator/--bulk): say who it's about (23 Nov)
        req.update(qid=qid, creator_id=q.get("creator_id") or cid[2:], name=q.get("name", ""), email=q.get("email", ""),
                   thread=q.get("thread", ""), no_card=True)
    queue(req)
    return {"ok": True, "msg": "Answer sent to Claude." + ("" if cid.startswith("q-") else " The draft updates next.")}


EMAIL_RE = re.compile(r"^[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[a-z]{2,}$")


# ---- Background draft worker (24 Nov 2026): "Write reply" and "Quick edit" start draft_worker.py at once ----
# The worker logs every job to queue/worker_jobs.jsonl; a watcher thread here turns finished jobs into notifications
# and, for failed ones, queues {"action": "worker_failed"} for the main chat. Can't start -> old queue behaviour.
WORKER = pathlib.Path(os.environ.get("GLOOT_WORKER") or RQ / "draft_worker.py")    # env GLOOT_WORKER: TESTS ONLY (stub)
WJOBS = QUEUE / "worker_jobs.jsonl"
WSEEN = QUEUE / "worker_seen.json"        # job ids whose end was already turned into a notification
WOUT = QUEUE / "worker_out.log"           # the worker's own printout (DONE ... / FAILED ...)
WNOTES = QUEUE / "worker_notes.jsonl"     # the user's notes for "Write reply" jobs (the worker drops --note from its own record)
NOTE_MAX = 4000
WSTALE = 1800                             # a waiting/running record older than this with no live process = stale
_WLOCK = threading.Lock()
_PROCS = []                               # [{"p": Popen, "kind", "args", "t": launch time, "rec": bool}]
_SYN = []                                 # end records the server made itself (process died without a record)


def worker_latest():
    """job id -> latest record (fields merged), in first-seen order; 'start' = time of its first record."""
    out = {}
    try:
        lines = WJOBS.read_text(encoding="utf-8").splitlines()
    except Exception:
        lines = []
    with _WLOCK:
        syn = [json.dumps(x) for x in _SYN]
    for l in lines + syn:
        try:
            r = json.loads(l)
        except Exception:
            continue
        if not isinstance(r, dict) or not r.get("id"):
            continue
        old = out.get(r["id"], {})
        out[r["id"]] = {**old, **r, "start": old.get("start") or r.get("at")}
    return out


def _age(at):
    try:
        return (dt.datetime.now(IST) - dt.datetime.fromisoformat(at)).total_seconds()
    except Exception:
        return 1e9


def worker_active():
    """(kind, args) of jobs in flight: live processes this server started + fresh waiting/running records."""
    act = []
    with _WLOCK:
        for x in _PROCS:
            if x["p"].poll() is None:
                act.append((x["kind"], list(x["args"])))
    for r in worker_latest().values():
        if r.get("status") in ("waiting", "running") and _age(r.get("at")) < WSTALE:
            act.append((r.get("kind"), list(r.get("args") or [])))
    return act


def launch_worker(kind, args, note="", wait=None):
    """Start draft_worker.py detached (no window, cwd = project root, same Python, PYTHONUTF8=1). None or error text.
    note (the user 25 Nov, 'Write reply' notes): passed as ONE argv item after --note (list argv, no shell); the worker strips
    it from its job record, so it is also kept in queue/worker_notes.jsonl for the status line."""
    if not WORKER.exists():
        return f"worker script not found: {WORKER.name}"
    extra = (["--note", note] if note else []) + (["--wait", str(int(wait))] if wait else [])   # --wait: batch jobs (Round 1)
    try:
        out = WOUT.open("a", encoding="utf-8")
        out.write(f"\n{now()} START {kind} {json.dumps(args, ensure_ascii=False)}"
                  + (f" NOTE {json.dumps(note, ensure_ascii=False)}" if note else "") + "\n")
        out.flush()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        p = subprocess.Popen([sys.executable, str(WORKER), kind, *args, *extra], cwd=str(ROOT), env={**os.environ, **ENV},
                             stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, creationflags=flags, close_fds=True)
        out.close()
    except Exception as e:
        return f"{type(e).__name__}: {e}"[:300]
    t = time.time()
    with _WLOCK:
        _PROCS.append({"p": p, "kind": kind, "args": list(args), "t": t, "rec": False, "note": note})
    if note:
        try:
            with WNOTES.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": now(), "t": t, "pid": p.pid, "kind": kind, "args": list(args), "note": note},
                                    ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"{now()} could not save worker note: {e}", flush=True)
    print(f"{now()} worker started pid {p.pid}: {kind} {args}" + (" (with notes)" if note else ""), flush=True)
    return None


def _wnotes():
    try:
        return [json.loads(l) for l in WNOTES.read_text(encoding="utf-8").splitlines() if l.strip()]
    except Exception:
        return []


def _job_note(kind, a, start, notes=None):
    """The user's note for a worker job: same kind + args, launched within 20 s of the job's first record."""
    try:
        st = dt.datetime.fromisoformat(start).timestamp()
    except Exception:
        return ""
    for n in reversed(_wnotes() if notes is None else notes):
        if n.get("kind") == kind and list(n.get("args") or []) == list(a) and abs(float(n.get("t") or 0) - st) <= 20:
            return n.get("note") or ""
    return ""


def _add_notes(items):
    """items: [(kind, card, title, text)] -> notifications.json (the same store as the bell)."""
    with _NLOCK:
        try:
            notes = json.loads(NOTIF.read_text(encoding="utf-8"))
        except Exception:
            notes = []
        nid = max([n["id"] for n in notes] or [0])
        for kind, card, title, text in items:
            nid += 1
            notes.append({"id": nid, "at": now(), "kind": kind, "card": card, "title": title, "text": text, "read": False})
        NOTIF.write_text(json.dumps(notes[-300:], ensure_ascii=False, indent=1), encoding="utf-8")


def _job_cards(kind, a):
    """Card element ids a job is about (Round 1: the card shows 'failed - Retry'). quick / detailed: its card; redraft:
    each 'folder/handle' line; draft / followup: none here (the page finds their cards by email)."""
    if kind in ("quick", "detailed"):
        c = _job_card(kind, a)[0]
        return [c] if c else []
    if kind == "redraft":
        out = []
        for x in a:
            folder, _, handle = str(x).split(" |")[0].strip().partition("/")
            if folder in FOLDER_PRE and handle:
                out.append(f"{FOLDER_PRE[folder]}-{sanitize(handle)}")
        return out
    return []


def _job_card(kind, a):
    """quick / detailed job -> (card element id, first name); others -> ('', '')."""
    if kind not in ("quick", "detailed") or len(a) < 2:
        return "", ""
    try:
        c = json.loads((OS / a[0] / f"{a[1]}.json").read_text(encoding="utf-8"))
        return f"{FOLDER_PRE.get(a[0], 'v')}-{sanitize(c.get('handle') or a[1])}", c.get("first_name") or c.get("handle") or a[1]
    except Exception:
        return "", a[1]


def _job_label(kind, a, note=""):
    if kind == "quick":
        return f"Editing {_job_card(kind, a)[1]} option {a[2] if len(a) > 2 else '?'}"
    if kind == "detailed":
        return f"Detailed edit for {_job_card(kind, a)[1]}"
    if kind == "redraft":
        return "Redrafting " + ", ".join(str(x).split(" |")[0].split("/")[-1] for x in a)
    return ("Drafting follow-up for " if kind == "followup" else "Drafting for ") + ", ".join(a) + (" · with your notes" if note else "")


def worker_jobs_view():
    """For the page: latest record per job (newest first, last 25) with a readable label."""
    out = []
    wn = _wnotes()
    retried = _retried()
    for r in list(worker_latest().values())[-25:][::-1]:
        a = r.get("args") or []
        st = r.get("status")
        if st in ("waiting", "running") and _age(r.get("at")) >= WSTALE:
            st = "stale"
        nt = _job_note(r.get("kind"), a, r.get("start"), wn)
        out.append({"id": r["id"], "kind": r.get("kind"), "args": a, "status": st, "msg": r.get("msg", ""), "at": r.get("at"),
                    "start": r.get("start"), "label": _job_label(r.get("kind"), a, nt), "note": nt,
                    "card": _job_card(r.get("kind"), a)[0], "cards": _job_cards(r.get("kind"), a),
                    "retried": r["id"] in retried})
    recs = list(worker_latest().values())
    with _WLOCK:
        launched = [x for x in _PROCS if not x["rec"] and x["p"].poll() is None
                    and not any(r.get("kind") == x["kind"] and list(r.get("args") or []) == x["args"]
                                and _age(r.get("start")) <= time.time() - x["t"] + 5 for r in recs)]
    for x in launched:                 # started, no record written yet (its first second): show it as waiting
        out.insert(0, {"id": f"pid-{x['p'].pid}", "kind": x["kind"], "args": x["args"], "status": "waiting", "msg": "",
                       "at": now(), "start": now(), "label": _job_label(x["kind"], x["args"], x.get("note")),
                       "note": x.get("note") or "", "card": ""})
    return {"jobs": out, "now": now(), "failed": failed_jobs()}


def _worker_tick():
    latest = worker_latest()
    with _WLOCK:
        for x in _PROCS:              # has this process written its first record yet? (same kind + args, after launch)
            if not x["rec"]:
                x["rec"] = any(r.get("kind") == x["kind"] and list(r.get("args") or []) == x["args"]
                               and _age(r.get("start")) <= time.time() - x["t"] + 5 for r in latest.values())
        for x in list(_PROCS):
            code = x["p"].poll()
            if code is None:
                continue
            if not x["rec"]:          # exited without ever writing a record: the job never ran
                _SYN.append({"id": f"nostart-{x['p'].pid}", "kind": x["kind"], "args": x["args"], "status": "failed",
                             "msg": f"the worker stopped before starting the job (exit code {code}); see queue/worker_out.log",
                             "at": now()})
                x["rec"] = True
            if time.time() - x["t"] > 30:
                _PROCS.remove(x)
    latest = worker_latest()
    ended = {i: r for i, r in latest.items() if r.get("status") in ("done", "failed")}
    try:
        seen = set(json.loads(WSEEN.read_text(encoding="utf-8")))
    except Exception:                 # first run: earlier jobs are history, not news
        WSEEN.write_text(json.dumps(sorted(ended)), encoding="utf-8")
        return
    new = [r for i, r in ended.items() if i not in seen]
    if not new:
        return
    notes = []
    wn = _wnotes()
    for r in new:
        a = r.get("args") or []
        card, name = _job_card(r.get("kind"), a)
        nt = _job_note(r.get("kind"), a, r.get("start"), wn)
        k = r.get("kind")
        who = f"{name} option {a[2]}" if k == "quick" and len(a) > 2 else name if k == "detailed" else _job_label(k, a)[len("Redrafting "):] if k == "redraft" else ", ".join(a)
        what = {"quick": "Quick edit", "detailed": "Detailed edit", "redraft": "Redraft", "followup": "Follow-up"}.get(k, "Draft")
        if r["status"] == "done":
            notes.append(("worker_done", card, what + (" done: " if k in ("quick", "detailed") else " ready: ") + who, r.get("msg", "")))
        else:
            # Round 1 (the user 27 Nov): a failed job is NOT queued for the main chat any more; the app shows it as
            # "failed - Retry" (card, worker status, Today panel) and one click re-runs it (/api/worker_retry)
            notes.append(("worker_failed", card, what + " FAILED: " + who,
                          (r.get("msg") or "no reason given") + " · click Retry (on the card or in Today) to run it again"))
        seen.add(r["id"])
    _add_notes(notes)
    WSEEN.write_text(json.dumps(sorted(seen)), encoding="utf-8")


def _worker_watch():
    while True:
        try:
            _worker_tick()
        except Exception as e:
            print(f"{now()} worker watcher error: {e}", flush=True)
        time.sleep(2)


# ---- Round 1 (the user 27 Nov 2026): ALL routine drafting goes to the background worker, never to the main chat ----
# Refresh / Quick check / Draft new replies / Check this one / Check posted produce four kinds of drafting work:
#   CHANGED lines (card's conversation changed)  -> draft_worker.py redraft  (REDRAFT_JOB cards per job)
#   wrote with no draft (stamp_result)            -> draft_worker.py draft    (NC_JOB emails per job)
#   FOLLOWUP_DUE lines                            -> draft_worker.py followup (FU_JOB emails per job)
#   INVITE_DUE / "She posted" only                -> nothing: invites go out via "generate codes" + Saral's campaign
#                                                    (knowledge/rules/affiliate-stages.md, 23 Nov: no manual invite drafts)
# Batch jobs wait their turn on the worker lock (--wait). Only if the worker can't START is the old request queued.
# A failed job is shown in the app as "failed - Retry" (no request for the main chat).
REDRAFT_JOB = 4                   # cards per redraft job (one live read + one Claude call; ~1-3 min)
NC_JOB = 4                        # emails per draft job for "wrote with no draft"
BATCH_WAIT = 3600                 # seconds a batch job may wait for the worker lock (jobs run one after another)
ROUTINE = {"redraft_changed", "draft_no_card", "draft_invites", "draft_followups", "draft_for_email", "worker_failed",
           "quick_edit", "detailed_edit", "check_latest_replies"}
HOW_POSTED = "Posted: invite comes via codes and Saral campaign (no draft needed)"     # the user 27 Nov
NO_INVITE_MSG = "invites are not drafted: 'generate codes' gives her a code and Saral's campaign emails the invite (23 Nov rule)"
WRETRIED = QUEUE / "worker_retried.json"   # {failed job id: retry time}
FAILED_DAYS = 2                   # failed jobs shown for this many days (unless retried or a later run of the same job worked)


def _retried():
    try:
        return set(json.loads(WRETRIED.read_text(encoding="utf-8")))
    except Exception:
        return set()


def failed_jobs():
    """Failed worker jobs still to deal with: failed in the last FAILED_DAYS days, not retried, and no later job of the
    same kind + args that is done / running. Newest first."""
    latest = list(worker_latest().values())
    retried = _retried()
    out = []
    for i, r in enumerate(latest):
        if r.get("status") != "failed" or r["id"] in retried or _age(r.get("at")) > FAILED_DAYS * 86400:
            continue
        a = list(r.get("args") or [])
        if any(x.get("kind") == r.get("kind") and list(x.get("args") or []) == a and x.get("status") in ("done", "running", "waiting")
               for x in latest[i + 1:]):
            continue
        out.append({"id": r["id"], "kind": r.get("kind"), "args": a, "msg": r.get("msg", ""), "at": r.get("at"),
                    "label": _job_label(r.get("kind"), a), "card": _job_card(r.get("kind"), a)[0], "cards": _job_cards(r.get("kind"), a),
                    "emails": [x for x in a if EMAIL_RE.match(str(x).lower())] if r.get("kind") in ("draft", "followup") else []})
    return out[::-1]


def do_worker_retry(d):
    """'Retry' on a failed job: re-runs the same kind + args (+ his note) as a new worker job."""
    jid = str(d.get("id") or "")
    r = worker_latest().get(jid)
    if not r or r.get("status") != "failed":
        return {"ok": False, "error": "That job is not a failed job (already retried or finished?)."}
    kind, a = r.get("kind"), list(r.get("args") or [])
    if kind not in ("draft", "followup", "quick", "redraft", "detailed"):
        return {"ok": False, "error": f"Unknown job kind: {kind}"}
    if any(k == kind and list(x) == a for k, x in worker_active()):
        return {"ok": True, "already": True, "msg": "This job is already running again."}
    err = launch_worker(kind, a, _job_note(kind, a, r.get("start")) if kind == "draft" else "")
    if err:
        return {"ok": False, "error": f"Background worker could not start ({err})."}
    with _WLOCK:
        rs = _retried() | {jid}
        WRETRIED.write_text(json.dumps(sorted(rs)), encoding="utf-8")
    return {"ok": True, "started": True, "msg": "Retrying: " + _job_label(kind, a) + "."}


def _busy_args(kinds):
    return {str(x).strip().lower() for k, args in worker_active() if k in kinds for x in args}


def _chunks(xs, n):
    return [xs[i:i + n] for i in range(0, len(xs), n)]


def route_changed(items, stage_name):
    """CHANGED lines -> redraft worker jobs. 'She posted' only -> nothing (no manual invites). Returns
    {started: [lines], posted_only: [lines], already: [lines], queued: [lines]} (queued = worker could not start)."""
    res = {"started": [], "posted_only": [], "already": [], "queued": []}
    busy = {x.split(" |")[0].strip().lower() for x in _busy_args(("redraft",))}
    todo = []
    for it in items:
        key, _, why = it.partition(" | ")
        reasons = [x.strip() for x in why.split(";") if x.strip()]
        if reasons and all(x.startswith("She posted") for x in reasons):
            res["posted_only"].append(it)
        elif key.strip().lower() in busy:
            res["already"].append(it)
        else:
            todo.append(it)
    res["closed"] = close_posted_only(res["posted_only"])
    for n, ch in enumerate(_chunks(todo, REDRAFT_JOB)):
        err = launch_worker("redraft", ch, wait=BATCH_WAIT)
        if err:
            left = todo[n * REDRAFT_JOB:]
            queue({"action": "redraft_changed", "stage": stage_name, "text": "\n".join(left), "worker_error": err})
            res["queued"] += left
            break
        res["started"] += ch
    return res


def close_posted_only(lines):
    """The user 27 Nov: a card whose ONLY change is 'She posted' is closed (archived, never deleted) with HOW_POSTED: no
    invite is drafted (codes + Saral's campaign send it). Only when the card's own stamp reasons are also all 'She posted'.
    -> ['folder/handle', ...] closed; the page is rebuilt once."""
    closed = []
    for it in lines:
        key = it.split(" |")[0].strip()
        folder, _, handle = key.partition("/")
        pre = FOLDER_PRE.get(folder)
        hit = _card_file(f"{pre}-{sanitize(handle)}") if pre else None
        if not hit:
            continue
        _f, path, r = hit
        own = [x.strip() for x in str(r.get("stamp_why") or "").split(";") if x.strip()]
        if own and not all(x.startswith("She posted") for x in own):
            continue
        r["archived"] = {"at": now(), "how": HOW_POSTED}
        path.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        closed.append(key)
    if closed:
        try:
            rebuild()
        except Exception as e:
            print(f"{now()} rebuild after closing posted cards failed: {e}", flush=True)
    return closed


def _email_in(line):
    for tok in re.split(r"[\s|]+", line or ""):
        t = tok.strip().strip("<>,;").lower()
        if EMAIL_RE.match(t):
            return t
    return ""


def route_emails(kind, lines, stage_name, size):
    """'email | ...' / '@handle email | ...' lines -> worker jobs of `kind` (draft / followup), `size` emails each.
    Returns {started: [emails], already: [emails], queued: [emails], bad: [lines]}."""
    res = {"started": [], "already": [], "queued": [], "bad": []}
    busy = _busy_args(("draft", "followup"))
    todo, line_of = [], {}
    for ln in lines:
        e = _email_in(ln)
        if not e:
            res["bad"].append(ln)
            continue
        if e in busy:
            res["already"].append(e)
        elif e not in todo:
            todo.append(e)
            line_of[e] = ln
    for n, ch in enumerate(_chunks(todo, size)):
        err = launch_worker(kind, ch, wait=BATCH_WAIT)
        if err:
            left = todo[n * size:]
            act = "draft_followups" if kind == "followup" else "draft_no_card"
            queue({"action": act, "stage": stage_name, "text": "\n".join(line_of[e] for e in left), "worker_error": err})
            res["queued"] += left
            break
        res["started"] += ch
    return res


def route_msg(changed=None, nocard=None, due=None, invites=0):
    """One readable line for the Refresh / Check posted message."""
    p = []
    if changed:
        if changed["started"]:
            p.append(f"{len(changed['started'])} changed card(s) sent to the background worker to redraft")
        if changed["posted_only"]:
            p.append(f"{len(changed['posted_only'])} posted: {NO_INVITE_MSG}"
                     + (f"; {len(changed.get('closed') or [])} card(s) closed" if changed.get("closed") else ""))
        if changed["already"]:
            p.append(f"{len(changed['already'])} already being redrafted")
        if changed["queued"]:
            p.append(f"{len(changed['queued'])} queued for Claude (worker could not start)")
    if due:
        if due["started"]:
            p.append(f"{len(due['started'])} follow-up(s) due, background worker drafting")
        if due["already"]:
            p.append(f"{len(due['already'])} follow-up(s) already drafting")
        if due["queued"]:
            p.append(f"{len(due['queued'])} follow-up(s) queued for Claude (worker could not start)")
    if nocard:
        if nocard["started"]:
            p.append(f"{len(nocard['started'])} with no draft, background worker drafting")
        if nocard["queued"]:
            p.append(f"{len(nocard['queued'])} with no draft queued for Claude (worker could not start)")
    if invites:
        p.append(f"{invites} posted: {NO_INVITE_MSG}")
    return " · ".join(p)


def do_detailed_edit(d):
    """Detailed (Round 1): draft_worker.py detailed <folder> <stem> "<his exact words>" (communication agent, REVISE mode).
    A card without a draft, or a worker that can't start -> queued for the main chat as before."""
    cid, words, who = d.get("id", ""), (d.get("text") or "").strip(), d.get("who", "")
    if not words:
        return {"ok": False, "error": "Type your change first."}
    old = {"action": "detailed_edit", "id": cid, "who": who, "text": words, "email": d.get("email")}
    found = find_card(cid)
    if not found or not (found[3].get("body") or "").strip():
        queue(old)
        return {"ok": True, "queued": True, "msg": "This card has no draft file: queued for Claude."}
    kind, folder, stem, r = found
    args = [folder, stem, words]
    with LOCK:
        if any(k == "detailed" and a == args for k, a in worker_active()):
            return {"ok": True, "already": True, "msg": "This detailed edit is already running."}
        err = launch_worker("detailed", args)
        if err:
            queue(old)
            return {"ok": True, "fallback": True, "queued": True, "msg": f"Background worker could not start ({err}). Queued for Claude instead."}
    return {"ok": True, "started": True, "msg": "Detailed edit started: the communication agent rewrites the draft (about 1-2 min)."}


FU_JOB = 5                         # most follow-ups in ONE worker job (one Claude call; ~40 s for 1, more for each extra)


def followup_line(e):
    """The FOLLOWUP_DUE line of the old follow-up request (fallback when the worker can't start): '@handle email |
    delivered <when> (<N> days) | <products> | <creator ID>' (filters.js used to send the same line). Her email -> her
    creator_id (never her handle); not found -> just her email."""
    try:
        cl = filters_data._lib()
        data = cl.load_all()
        cid = next((k for k, r in data["creators"].items() if (r.get("email") or "").strip().lower() == e), "")
        c = cl.creator(cid, data) if cid else None
        if not c:
            return e
        o = c.get("order") or {}
        days = filters_data.days_since(o.get("delivered_at"), data["creators"][cid].get("delivered_date") if o.get("order_status") == "Delivered" else "")
        h = c.get("handle") if c.get("handle_verified") else ""
        return (f"@{h} " if h else "") + f"{e} | delivered {o.get('delivered_at', '')} ({days} days) | {o.get('products', '')} | {cid}"
    except Exception:
        return e


def do_draft_for_email(d):
    """'Draft a reply' box (the user 24 Nov): start the background worker for all emails of this click (one process).
    Skips emails already in a waiting/running worker job. Can't start -> queue for the main chat (old behaviour)."""
    raw = d.get("emails") if isinstance(d.get("emails"), list) else re.split(r"[\s,;]+", str(d.get("emails") or d.get("email") or ""))
    emails, bad = [], []
    for e in raw:
        e = str(e or "").strip().strip("<>").lower()
        if not e:
            continue
        if not EMAIL_RE.match(e):
            bad.append(e[:80])
        elif e not in emails:
            emails.append(e)
    if bad:
        return {"ok": False, "error": "Not an email: " + ", ".join(bad)}
    if not emails:
        return {"ok": False, "error": "Type a creator email first."}
    # Notes (the user 25 Nov): his answers/instructions for the draft -> draft_worker.py --note "<notes>" (all emails of the click)
    note = str(d.get("note") or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()
    if len(note) > NOTE_MAX:
        return {"ok": False, "error": f"Notes are too long ({len(note)} characters, max {NOTE_MAX})."}
    # kind "followup" (the user 27 Nov): 'Write follow-up' of the filter bar -> draft_worker.py followup <emails> (one job for all
    # emails of the click, no note: a follow-up never carries instructions). Anything else = a reply draft, as before.
    kind = "followup" if d.get("kind") == "followup" else "draft"
    if kind == "followup":
        note = ""
    with DRAFT_LOCK:                   # NOT the big LOCK (see DRAFT_LOCK): never waits behind Refresh / Quick check / Check posted
        busy = {str(a).lower() for k, args in worker_active() if k in ("draft", "followup") for a in args}
        already = [e for e in emails if e in busy]
        todo = [e for e in emails if e not in busy]
        nn = " Your notes were not added to it (wait for it to finish, then use Quick edit)." if note else ""
        if not todo:
            return {"ok": True, "msg": "Already drafting: " + ", ".join(already) + "." + nn, "started": [], "already": already}
        # follow-ups: at most FU_JOB per worker job (one Claude call each); the jobs take turns on the worker lock
        chunks = [todo[i:i + FU_JOB] for i in range(0, len(todo), FU_JOB)] if kind == "followup" else [todo]
        err, ran = None, []
        for ch in chunks:
            err = launch_worker(kind, ch, note)
            if err:
                break
            ran += ch
        left = [e for e in todo if e not in ran]
        if err:                                                    # old behaviour: one request per email for the main chat
            act = "draft_followups" if kind == "followup" else "draft_for_email"      # follow-up fallback = the old follow-up request
            open_now = {(r.get("who") or "").lower() for r in pending() if r.get("action") == act}
            for e in left:
                if e not in open_now and kind == "followup":
                    ln = followup_line(e)
                    queue({"action": act, "id": ln.rsplit("|", 1)[-1].strip() if "|" in ln else e, "email": e, "who": e, "text": ln})
                elif e not in open_now:
                    queue({"action": "draft_for_email", "id": e, "email": e,
                           **({"note": note, "text": "The user's notes for this reply: " + note} if note else {})})
            return {"ok": True, "fallback": True, "already": already, "started": ran,
                    "msg": (("Drafting now for " + ", ".join(ran) + ". ") if ran else "")
                           + f"Background worker could not start ({err}). Queued for Claude instead: " + ", ".join(left) + "."
                           + (" Your notes went with it." if note else "")}
    msg = (("Drafting follow-up now for " if kind == "followup" else "Drafting now for ") + ", ".join(todo) + (" · with your notes" if note else "")
           + ((" (about 40 s for the first, a little more for each extra one" + (f"; {len(chunks)} jobs of up to {FU_JOB}, one after another" if len(chunks) > 1 else "") + ").")
              if kind == "followup" else " (about 35 s).")
           + (" Already drafting: " + ", ".join(already) + "." + nn if already else ""))
    return {"ok": True, "msg": msg, "started": todo, "already": already, "note": bool(note)}


BOX_WORDS = re.compile(r"\b(?:option|box|version|draft)\s*\(?([A-D])\b", re.I)


def do_quick_edit(d):
    """Quick edit (the user 24 Nov): start draft_worker.py quick <folder> <handle> <box> "<his exact words>".
    A card without a draft, or a worker that can't start -> queued for the main chat as before."""
    cid, words, who = d.get("id", ""), (d.get("text") or "").strip(), d.get("who", "")
    if not words:
        return {"ok": False, "error": "Type your change first."}
    old = {"action": "quick_edit", "id": cid, "who": who, "text": words, "email": d.get("email")}
    found = find_card(cid)
    if not found or not (found[3].get("body") or "").strip():     # no draft on this card (notes / old queue card)
        queue(old)
        return {"ok": True, "queued": True, "msg": "Queued for a quick edit by Claude."}
    kind, folder, stem, r = found
    boxes = [b for b in ("A", "B", "C", "D") if (r.get(KEY[b]) or "").strip()]
    box = str(d.get("box") or "").upper()
    if box not in boxes:
        m = BOX_WORDS.search(words)
        box = m.group(1).upper() if m and m.group(1).upper() in boxes else (boxes[0] if len(boxes) == 1 else "")
    if not box:
        return {"ok": False, "need_box": True, "error": "Pick which option (" + ", ".join(boxes) + ") the quick edit is for, next to the button."}
    args = [folder, stem, box, words]
    with LOCK:
        if any(k == "quick" and a == args for k, a in worker_active()):
            return {"ok": True, "already": True, "msg": "This quick edit is already running."}
        err = launch_worker("quick", args)
        if err:
            queue(old)
            return {"ok": True, "fallback": True, "queued": True, "msg": f"Background worker could not start ({err}). Queued for Claude instead."}
    return {"ok": True, "started": True, "box": box, "msg": f"Editing option {box} now (about 15 s)."}


CHECKLOG = QUEUE / "check_log.jsonl"     # one line per Quick check / Refresh / Claude finishing work (survives reloads)
DONE = QUEUE / "done.json"               # {"ats": [request 'at' values Claude has finished]}


def log_check(entry):
    with CHECKLOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": now(), **entry}, ensure_ascii=False) + "\n")


def read_log(n=40):
    try:
        lines = CHECKLOG.read_text(encoding="utf-8").splitlines()
    except Exception:
        return []
    return [json.loads(l) for l in lines[-n:] if l.strip()][::-1]


def pending():
    """Requests queued for Claude that he hasn't marked done yet (done.py)."""
    try:
        done = set(json.loads(DONE.read_text(encoding="utf-8")).get("ats", []))
    except Exception:
        done = set()
    out = []
    try:
        for l in REQ.read_text(encoding="utf-8").splitlines():
            if not l.strip():
                continue
            r = json.loads(l)
            if f"{r.get('at')}|{r.get('action')}|{r.get('id')}" not in done:
                out.append({"at": r.get("at"), "action": r.get("action"), "who": r.get("who") or r.get("id") or "",
                            "n": len((r.get("text") or "").splitlines()) if r.get("action") in ("redraft_changed", "draft_followups", "draft_no_card") else 1,
                            # short "who" for the paused bar: first word of each line (handle / card path), max 4
                            "names": [x.split()[0].split("/")[-1] for x in (r.get("text") or "").splitlines() if x.strip()][:4]
                            if r.get("action") in ("redraft_changed", "draft_followups", "draft_invites", "draft_no_card") else []})
    except Exception:
        pass
    return out


HEARTBEAT = QUEUE / "claude_heartbeat.json"   # written by heartbeat.py (main chat): {"at": ISO, "paused": bool}
HB_STALE_MIN = 35


def claude_state():
    """Is the main chat watching requests.jsonl? Not watching = paused, or no beat for HB_STALE_MIN minutes."""
    try:
        hb = json.loads(HEARTBEAT.read_text(encoding="utf-8"))
    except Exception:
        hb = {}
    age = None
    try:
        age = round((dt.datetime.now(IST) - dt.datetime.fromisoformat(hb["at"])).total_seconds() / 60, 1)
    except Exception:
        pass
    paused = bool(hb.get("paused"))
    return {"at": hb.get("at"), "paused": paused, "age_min": age,
            "watching": not paused and age is not None and age <= HB_STALE_MIN}


FOLDER_PRE = {"recent_replies": "r", "conv_replies": "v", "followups": "f", "invites": "p", "to_review": "t"}
STAGE_OF_SARAL = {"reached out": "reached", "in conversation": "conv", "onboarded": "st-onb", "posted": "st-posted", "invited": "st-inv", "active affiliate": "st-amb"}   # INVITED = own Invited tab (the user 24 Nov; was Affiliate tab 23 Nov)
STAGE_NAME = {"reached": "Reached out", "conv": "In conversation", "st-onb": "Onboarded", "st-posted": "Posted", "st-inv": "Invited", "st-amb": "Affiliate", "all": "All stages"}


def card_stage_map():
    """card id -> stage tab id, the same grouping the page shows: follow-ups -> Onboarded, invites -> Posted,
    everything else by the Saral stage of its thread."""
    m = {}
    for cid, sg in stages()["cards"].items():
        if cid.startswith("f-"):
            m[cid] = "st-onb"
        elif cid.startswith("p-"):
            m[cid] = "st-posted"
        else:
            m[cid] = STAGE_OF_SARAL.get((sg or "").lower(), "conv")
    return m


def _card_file(cid):
    """card id (p-/f-/r-/v-/t- + sanitized handle) -> (folder, path, record) or None."""
    pre, _, rest = (cid or "").partition("-")
    if pre not in KIND:
        return None
    folder = KIND[pre][1]
    for f in (OS / folder).glob("*.json"):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if sanitize(r.get("handle")) == rest and not r.get("archived"):
            return folder, f, r
    return None


def do_check_one(d):
    """'Check this one' (the user 15 Nov): read THIS creator's thread live (read-only, read_one.py) and compare with the
    card's stamp, right here, no Claude needed. Only new activity goes to Claude for a rewrite."""
    cid = d.get("id") or ""
    hit = _card_file(cid)
    if not hit:          # original queue cards (cNNN) etc.: Claude checks those
        queue({"action": "check_one", "id": cid, "text": d.get("text"), "email": d.get("email")})
        return {"ok": True, "msg": "Queued for Claude (this card type is checked by Claude)."}
    folder, f, r = hit
    email = (r.get("email") or d.get("email") or "").lower()
    if not email:
        return {"ok": False, "msg": "This card has no email, so its thread can't be found."}
    with REFRESH_LOCK:                 # one Saral reader at a time (Refresh / Quick check use the same lock)
        for _try in range(2):          # Saral sometimes times out loading the inbox: one retry
            code, out = run(ROOT / "tools" / "learning" / "read_one.py", email, timeout=300)
            if code == 0 and "verifier OK" in out or "VERIFIER" in out:
                break
    if code != 0 or "verifier OK" not in out:
        return {"ok": False, "msg": "Saral read failed: " + (out.strip().splitlines() or ["?"])[-1][:160]}
    th = json.loads((ROOT / "tools" / "learning" / "output" / "threads" / f"{email}.json").read_text(encoding="utf-8"))

    def ist(s):
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30") if s else None
    mine = []
    for t in th["threads"]:
        hers = [m for m in t["messages"] if not m.get("ours")]
        ours = [m for m in t["messages"] if m.get("ours")]
        mine.append((t["thread_id"], {"her_last": ist(max((m["date"] for m in hers), default=None)),
                                      "her_last_id": None,   # thread-read IDs differ from Saral's list IDs: compare by time only
                                      "our_last": ist(max((m["date"] for m in ours), default=None)),
                                      "snippet": re.sub(r"\s+", " ", (max(t["messages"], key=lambda m: m["date"]).get("text") or ""))[:220]}))
    m0 = re.search(r"threadId=([0-9a-f]+)", r.get("thread_url") or "")
    tid = m0.group(1) if m0 and any(t == m0.group(1) for t, _ in mine) else max(mine, key=lambda x: x[1]["her_last"] or "")[0]
    lv = dict(mine)[tid]
    sys.path.insert(0, str(RQ))
    import stamp_check
    s = r.get("stamp") or {"her_last": lv["her_last"], "our_last": lv["our_last"], "from": "first check", "set_at": now()}
    st, why = stamp_check.compare(s, lv, mine, tid)
    if r.get("posted_flag"):
        st, why = "changed", "; ".join(x for x in (why, "She posted (story/post on the sheet): invite due") if x)
    r["stamp"] = s
    r["live"] = {**(r.get("live") or {}), "her_last": lv["her_last"], "our_last": lv["our_last"], "snippet": lv["snippet"], "checked_at": now()}
    r["stamp_status"], r["stamp_why"] = st, why
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    rebuild()
    t_ = dt.datetime.now(IST).strftime("%H:%M")
    if st == "changed":
        rt = route_changed([f"{folder}/{r.get('handle')} | {why}"], "one card")
        return {"ok": True, "changed": True, "msg": f"Checked {t_} · New activity: {why} · " + (route_msg(changed=rt) or "nothing to draft")}
    return {"ok": True, "changed": False, "msg": f"Checked {t_} · still current, nothing new from her"}


def queue_moved(lines, sname):
    """MOVED / INVITE_DUE lines from check_posted.py. Round 1 (27 Nov): NOTHING is queued. Since 23 Nov invites are not
    drafted by hand (knowledge/rules/affiliate-stages.md): "generate codes" gives her a code and Saral's campaign emails
    the invite. Returns (moved, invite-due lines) so the message can say so."""
    moved = [l.strip()[len("MOVED "):] for l in lines if l.strip().startswith("MOVED ")]
    due = [l.strip()[len("INVITE_DUE "):] for l in lines if l.strip().startswith("INVITE_DUE ")]
    return moved, due


def do_check_posted(d):
    """'Check posted' button: every Onboarded creator vs the posting sheet (local copy, re-read only if the sheet
    changed). Posted -> moved to Posted in creators.csv, open cards flagged, invites queued for Claude."""
    with LOCK:
        code, out = run(RQ / "check_posted.py", timeout=300)
        export = ""
        if code == 0:
            # the cards read every fact from the local data files (creators_lib): refresh them from the fresh sheet copy
            # (export_sources.py: local files only, never the sheet), THEN rebuild the page
            ecode, eout = run(ROOT / "tools" / "registry" / "export_sources.py", timeout=120)
            export = next((l.strip() for l in eout.splitlines() if l.startswith("EXPORT")), "") if ecode == 0 else \
                "LOCAL FILES NOT REFRESHED: " + ((eout.strip().splitlines() or ["export_sources.py failed"])[-1][:160])
            print(f"{now()} check_posted: {export}", flush=True)
            rebuild()
            _PROF["at"] = 0            # profile links come from the same copy
    lines = out.strip().splitlines() or ["(no output)"]
    head = next((l for l in lines if l.startswith("CHECK_POSTED")), lines[-1])
    moved, new = queue_moved(lines, "Onboarded") if code == 0 else ([], [])
    # follow-ups due come from the same fresh sheet copy -> Claude drafts them (each creator once)
    due = [l.strip()[len("FOLLOWUP_DUE "):] for l in lines if l.strip().startswith("FOLLOWUP_DUE ")] if code == 0 else []
    qf = QUEUE / "queued_once.json"
    try:
        once = set(json.loads(qf.read_text(encoding="utf-8")))
    except Exception:
        once = set()
    due_new = [x for x in due if ("FU|" + x.split(" |")[0]) not in once]
    if due_new:
        qf.write_text(json.dumps(sorted(once | {"FU|" + x.split(" |")[0] for x in due_new}), ensure_ascii=False), encoding="utf-8")
    fu = route_emails("followup", due_new, "Onboarded", FU_JOB) if due_new else None
    try:
        log_check({"kind": "Check posted", "stage": "Onboarded", "ok": code == 0, "current": None, "changed": len(moved),
                   "cards_checked": None, "threads": None, "followups_due": len(due), "invites_due": len(new),
                   "to_worker": len(fu["started"]) if fu else 0, "sent_to_claude": len(fu["queued"]) if fu else 0})
    except Exception:
        pass
    if code != 0:
        return {"ok": False, "msg": "Check posted failed: " + lines[-1][:200]}
    m = re.search(r"onboarded checked (\d+)", head)
    msg = f"Check posted done · {m.group(1) if m else '?'} onboarded creators checked · {len(moved)} posted, moved to Posted"
    msg += f" · {len(due)} follow-up(s) due"
    extra = route_msg(due=fu, invites=len(new))
    if extra:
        msg += " · " + extra
    if export.startswith("LOCAL FILES NOT"):       # the cards would show older facts: say it
        msg += " · " + export
    return {"ok": True, "msg": msg}


def _tab_stage(x):
    """stamp_result row -> page tab stage. stamp_check puts every affiliate_* creator in 'active affiliate'; the Invited
    tab (the user 24 Nov) is decided here from her current Saral stage + our status."""
    try:
        live = json.loads((RQ / "live_stamps.json").read_text(encoding="utf-8")).get("threads", {})
    except Exception:
        live = {}
    inv = invited_or_affiliate(x.get("email"), x.get("stage"), newest_stage(live), our_status())
    return inv or (x.get("tab_stage") or "").lower()


def queue_no_card(res, stage, sname, once):
    """Creators who wrote last and have NO open card (stamp_result 'she_wrote_last_no_card'), for this stage tab ->
    ONE 'draft_no_card' request for Claude (the user 20 Nov). Each message of hers only once: key NC|thread|her_last
    in queued_once (a later message from her re-queues). 'archived_no_reply' threads are never included.
    Updates `once` in place (caller saves it). Returns (waiting in this stage, newly queued lines)."""
    skip = {x.get("thread_id") for x in res.get("archived_no_reply", [])}
    waiting = [x for x in res.get("she_wrote_last_no_card", [])
               if x.get("thread_id") not in skip
               and (stage == "all" or STAGE_OF_SARAL.get(_tab_stage(x), "conv") == stage)]
    new = []
    for x in waiting:
        k = f"NC|{x.get('thread_id')}|{x.get('her_last')}"
        if k in once:
            continue
        once.add(k)
        snip = re.sub(r"\s+", " ", x.get("snippet") or "").strip()[:100]
        new.append(f"{x.get('email')} | {x.get('her_last')} | {snip}")
    routed = route_emails("draft", new, sname, NC_JOB) if new else None     # Round 1: background worker, not the main chat
    return len(waiting), new, routed


def do_refresh(d):
    stage = d.get("stage_id") or "all"
    try:
        smap = card_stage_map()
    except Exception:
        smap = {}

    def in_stage(folder, handle):
        if stage == "all":
            return True
        return smap.get(f"{FOLDER_PRE.get(folder, '?')}-{sanitize(handle)}") == stage
    with REFRESH_LOCK:                 # clicks for several stages run one after another, in click order
        with LOCK:
            code, out = run(RQ / "refresh.py", *(["--quick"] if d.get("quick") else []), timeout=900)
        lines = out.strip().splitlines() or ["(no output)"]
        first = next((l for l in lines if l.startswith(("QUICK", "FULL"))), "")
        # numbers for the chosen stage only (stamp_result.json lists every card the check looked at)
        try:
            res = json.loads((RQ / "stamp_result.json").read_text(encoding="utf-8"))
        except Exception:
            res = {}
        cur_s = [c for c in res.get("current", []) if not c.get("not_rechecked") and in_stage(c["folder"], c["handle"])]
        chg_s = [c for c in res.get("changed", []) if not c.get("not_rechecked") and in_stage(c["folder"], c["handle"])]
        mt = re.search(r"threads (\d+)", first)
        # changed cards / follow-ups for THIS stage only -> Claude (each change only once)
        changed = []
        for l in lines:
            l = l.strip()
            if l.startswith("CHANGED "):
                item = l[len("CHANGED "):]
                fh = item.split(" |")[0]
                folder, _, handle = fh.partition("/")
                if in_stage(folder, handle):
                    changed.append(item)
        due = [l.strip()[len("FOLLOWUP_DUE "):] for l in lines if l.strip().startswith("FOLLOWUP_DUE ")] if stage in ("all", "st-onb") else []
        qf = QUEUE / "queued_once.json"
        try:
            once = set(json.loads(qf.read_text(encoding="utf-8")))
        except Exception:
            once = set()
        changed = [c for c in changed if c not in once]
        due = [x for x in due if ("FU|" + x.split(" |")[0]) not in once]
        once |= set(changed) | {"FU|" + x.split(" |")[0] for x in due}
        sname = STAGE_NAME.get(stage, d.get("stage") or stage)
        # wrote back, no card (e.g. replied after her card was archived as Sent): Refresh / Quick check / Draft new
        # replies all use the same path, so no thread is queued twice (the user 20 Nov)
        no_card, nc_new, nc_r = queue_no_card(res, stage, sname, once) if code == 0 else (None, [], None)
        qf.write_text(json.dumps(sorted(once), ensure_ascii=False), encoding="utf-8")
        ch_r = route_changed(changed, sname) if code == 0 and changed else None      # Round 1: all to the background worker
        fu_r = route_emails("followup", due, sname, FU_JOB) if code == 0 and due else None
        try:
            log_check({"kind": d.get("label") or ("Quick check" if d.get("quick") else "Refresh"), "stage": sname, "ok": code == 0,
                       "current": len(cur_s), "changed": len(chg_s), "cards_checked": len(cur_s) + len(chg_s),
                       "threads": int(mt.group(1)) if mt else None, "followups_due": len(due), "no_card": no_card,
                       "to_worker": sum(len(x["started"]) for x in (ch_r, fu_r, nc_r) if x),
                       "sent_to_claude": sum(len(x["queued"]) for x in (ch_r, fu_r, nc_r) if x)})
        except Exception:
            pass
    msg = (f"{'Quick check' if d.get('quick') else 'Refresh'} done · {sname}: {len(cur_s) + len(chg_s)} cards checked, "
           f"{len(cur_s)} current, {len(chg_s)} changed")
    extra = []
    if code == 0:
        r_ = route_msg(changed=ch_r, due=fu_r)
        if r_:
            extra.append(r_)
        if no_card is not None:
            extra.append(f"{no_card} wrote with no draft" + (", " + route_msg(nocard=nc_r) if nc_r and route_msg(nocard=nc_r) else ""))
    if extra:
        msg += " · " + " · ".join(extra)
    if code != 0:
        msg = "Check failed: " + (lines[-1] if lines else "")
    return {"ok": code == 0, "msg": msg}


AFFQ = QUEUE / "affiliate_questions.json"
AFFC = QUEUE / "affiliate_confirmed.json"
AFF_STATUS = {"joined": "affiliate_joined", "invited": "affiliate_invited", "active": "affiliate_active", "declined": "affiliate_declined"}


# "Ready to ship" (the user 19 Nov): In conversation cards where she sent ALL delivery details (address with postal code
# + cell) and nothing is shipped yet. READ-ONLY. Sources, in order: creators.csv status address_received; the card's
# own status_after address_received; the card's checks / last_msg (address + postal code + cell all present).
# Any card whose checks / last_msg say a cell, postal code or address is missing is left out (ambiguous = not ready).
_SHIP_F = r"(?:cell|phone|mobile|contact number|postal|zip|post code|address|delivery details)"
_SHIP_GAP = r"(?:[A-Za-z']+[ ,/+-]+){0,4}?"          # same clause only: no '.', ';', '(' in between
_SHIP_NEG = [re.compile(r"\b(?:missing|no|without|lacks?|not yet|still needs?|asks? for|asked for|asking for)\b[ ,/+-]+" + _SHIP_GAP + _SHIP_F, re.I),
             re.compile(r"\bno (?:cell |phone |contact )?number\b", re.I),
             re.compile(_SHIP_F + r"[ ,/+-]+" + _SHIP_GAP + r"(?:is |are )?(?:still )?(?:missing|not (?:yet )?(?:sent|given|shared|included)|incomplete|unclear)", re.I)]
_SHIP_DONE = {"shipped", "delivered", "posted", "declined", "dormant", "issue"}
_SHIP_PHONE = re.compile(r"(?:\+?27|\b0)[ -]?\d{2}[ -]?\d{3}[ -]?\d{4}\b")


def ready_to_ship():
    """card id -> {creator_id, name, why} for open cards whose creator sent every delivery detail and has no shipped order."""
    import csv
    try:
        with (ROOT / "data" / "creators.csv").open(encoding="utf-8") as fh:
            crs = list(csv.DictReader(fh))
        with (ROOT / "data" / "orders.csv").open(encoding="utf-8") as fh:
            orders = {(r.get("creator_id") or "").strip(): r for r in csv.DictReader(fh)}
    except Exception:
        return {}
    by_id = {(r.get("creator_id") or "").strip(): r for r in crs}
    by_e = {(r.get("email") or "").strip().lower(): r for r in crs if (r.get("email") or "").strip()}

    def judge(row, rec):
        st = (row.get("status") or "").strip().lower()
        if st in _SHIP_DONE or st.startswith("followup") or st.startswith("affiliate"):
            return None
        o = orders.get((row.get("creator_id") or "").strip()) or {}
        if (o.get("order_status") or "").strip().lower() not in ("", "to be fulfilled"):
            return None
        txt = " ".join(str(x) for x in ((rec or {}).get("checks") or [])) + " " + str((rec or {}).get("last_msg") or "")
        if any(p.search(txt) for p in _SHIP_NEG):
            return None
        if st == "address_received":
            return "creators.csv status address_received"
        if (rec or {}).get("status_after") == "address_received":
            return "card: status_after address_received"
        if rec and _SHIP_PHONE.search(txt) and re.search(r"\baddress\b", txt, re.I) \
                and re.search(r"\b\d{4}\b", _SHIP_PHONE.sub(" ", txt)) and re.search(r"\b(?:cell|phone|number)\b", txt, re.I):
            return "card text: address, postal code and cell all in"
        return None
    out = {}
    for pre, (kind, folder) in KIND.items():
        for f in (OS / folder).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if r.get("archived"):
                continue
            row = by_id.get((r.get("creator_id") or "").strip()) or by_e.get((r.get("email") or "").strip().lower())
            if not row:
                continue
            why = judge(row, r)
            if why:
                out[f"{pre}-{sanitize(r.get('handle'))}"] = {"creator_id": row.get("creator_id"), "name": row.get("name") or r.get("first_name") or "", "why": why}
    for cid, v in queue_cards().items():          # old queue cards (cNNN): no card file, creators.csv only
        row = by_e.get((v.get("email") or "").lower())
        if row and (row.get("status") or "").strip().lower() == "address_received":
            why = judge(row, None)
            if why:
                out[cid] = {"creator_id": row.get("creator_id"), "name": row.get("name") or "", "why": why}
    return out


def affiliate_questions():
    """Open 'To confirm' questions from affiliate_status.py, minus the ones the user already answered."""
    try:
        d = json.loads(AFFQ.read_text(encoding="utf-8"))
    except Exception:
        return {"built_at": None, "items": []}
    try:
        conf = json.loads(AFFC.read_text(encoding="utf-8"))
    except Exception:
        conf = {}
    d["items"] = [x for x in d.get("items", []) if conf.get(x["email"], {}).get("sig") != x.get("sig")]
    return d


def do_affiliate_answer(d):
    """The user confirms a creator's affiliate status (Affiliate tab -> To confirm). Clear answers update creators.csv
    status right away; 'not invited' or a note goes to Claude."""
    import csv
    email, ans, note = (d.get("email") or "").lower().strip(), d.get("answer") or "", (d.get("note") or "").strip()
    item = next((x for x in affiliate_questions()["items"] if x["email"] == email), None)
    if not item:
        return {"ok": False, "msg": "Question not found (already answered?)"}
    new = AFF_STATUS.get(ans)
    with LOCK:
        changed = ""
        if new:
            path = ROOT / "data" / "creators.csv"
            with path.open(encoding="utf-8", newline="") as fh:
                rd = csv.DictReader(fh)
                fields = rd.fieldnames
                rows = list(rd)
            for r in rows:
                if (r.get("email") or "").strip().lower() == email:
                    if r.get("status") != new:
                        changed = f"{r.get('status')} -> {new}"
                        r["status"] = new
                        r["notes"] = ((r.get("notes") or "") + f" | {now()[:10]}: The user confirmed {new} (local app)").strip(" |")
                    break
            if changed:
                tmp = path.with_suffix(".csv.tmp")
                with tmp.open("w", encoding="utf-8", newline="") as fh:
                    w = csv.DictWriter(fh, fieldnames=fields)
                    w.writeheader()
                    w.writerows(rows)
                tmp.replace(path)
        try:
            conf = json.loads(AFFC.read_text(encoding="utf-8"))
        except Exception:
            conf = {}
        conf[email] = {"sig": item["sig"], "answer": ans, "note": note, "at": now(), "changed": changed}
        AFFC.write_text(json.dumps(conf, ensure_ascii=False, indent=1), encoding="utf-8")
        with (QUEUE / "status_log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": now(), "email": email, "name": item["name"], "answer": ans, "note": note,
                                 "changed": changed}, ensure_ascii=False) + "\n")
    to_claude = ans == "not_invited" or bool(note)
    if to_claude:
        queue({"action": "affiliate_status", "id": email, "who": item["name"], "email": email,
               "text": f"The user: {ans}" + (f" | note: {note}" if note else "") + f" | ours was {item['csv_status']}, Saral {item['saral_stage']}"})
    return {"ok": True, "msg": (f"Saved: {item['name']} {changed}" if changed else f"Saved: {item['name']} (status unchanged)")
            + (" · sent to Claude" if to_claude else "")}


# ---- Round 1 (the user 27 Nov 2026): daily routine buttons, each its own background job ----
# Separate buttons (NOT one combined run). Each job type has its own lock (orders + new orders share one: same file),
# so a running story check never blocks Track orders. Live progress = the last line the script printed; a summary
# when it ends. They write LOCAL files only (+ the glootnu.pages.dev stories site deploy). Never the online sheet,
# never glootideas.pages.dev (site/ or site-test/), never Saral writes. STAGING: nothing runs (POSTs are refused); the
# page shows the exact command instead.
# THE ONE EXCEPTION (the user 29 Nov): "Generate codes" writes to Saral, ONLY via tools/sathi/saral_codes.py and ONLY after
# two clicks by the user: 1) preview (dry run, reads Saral, writes nothing), 2) "Confirm: generate N code(s)" which runs
# --live for exactly the previewed creator_ids (never re-planned; preview must be < 15 min old and is used up once),
# then refreshes the local Sathi list (sathi_read.py --apply, read-only on Sathi). Own lock group "saral".
# SECOND EXCEPTION (the user 29 Nov): "Publish to online sheet" writes the online sheet "Glootnu Creator Order", ONLY via
# tools/registry/publish_sheet.py (never the Paid partnership tab: the publisher refuses it) and ONLY after two clicks:
# 1) preview (dry run, reads the sheet, writes nothing), 2) "Confirm: publish to online sheet" (--apply), allowed only
# after a successful preview < 15 min old, once per preview. Own lock group "sheet".
# THIRD EXCEPTION (the user 29 Nov): "Check for active affiliates" writes Saral stages (-> ACTIVE AFFILIATE), ONLY via
# tools/sathi/saral_set_active_fast.py and ONLY after two clicks: 1) preview = refresh the local Sathi list
# (sathi_read.py --apply, read-only on Sathi) + dry run (reads Saral, writes nothing), 2) "Confirm: move N to Active
# affiliate" (--live for exactly the previewed ids, preview < 15 min old, used once). Same lock group "saral" as
# Generate codes, so the two never run at once.
# FOURTH EXCEPTION (the user 29 Nov): "Check stages" fixes Saral stages (Onboarded/Posted/INVITED) ONLY via
# tools/sathi/saral_stages.py and ONLY after two clicks: 1) preview = Sathi refresh (read-only on Sathi) + dry run --all
# (reads Saral, writes nothing), 2) "Confirm: move N" (--live for exactly the previewed ids, < 15 min, once). Group "saral".
DAILY = {
    "orders": {"label": "Track orders", "group": "orders", "usual": "about 1.5 min", "timeout": 1200,
               "cmd": ["tools/order_status/fast_orders.py", "--live", "--no-new"],
               "what": "Order status from the courier tracking links; writes the LOCAL order tab only"},
    "orders_new": {"label": "New onboarded orders", "group": "orders", "usual": "about 2 min", "timeout": 1200,
                   "cmd": ["tools/order_status/fast_orders.py", "--live"],
                   "what": "Adds new Onboarded creators to the LOCAL order tab + tracking status"},
    "stories": {"label": "Story check", "group": "instagram", "usual": "10-20 min", "timeout": 3600,
                "cmd": ["tools/order_status/story_check.py", "--all-delivered", "--tagged-only"],
                "recheck": ["tools/order_status/story_check.py", "--all-delivered", "--tagged-only", "--only"],
                "what": "Tagged stories of every delivered creator + @glootgirl reposts; flagged creators rechecked once"},
    "posts": {"label": "Post check", "group": "instagram", "usual": "5-10 min", "timeout": 2400,
              "cmd": ["tools/order_status/post_check.py", "--tagged-only"],
              "what": "Tagged Gloot posts on delivered creators' grids"},
    "deploy": {"label": "Deploy stories site", "group": "deploy", "usual": "about 1 min", "timeout": 900,
               "cmd": ["tools/order_status/build_stories_site.py", "--deploy"],
               "what": "Rebuilds and deploys glootnu.pages.dev (the stories site only)"},
    "codes": {"label": "Generate codes", "group": "saral", "usual": "preview about 30 s, codes about 1-2 min", "timeout": 1800,
              "cmd": None, "two_step": True, "env": {"PYTHONUNBUFFERED": "1"},   # unbuffered: live progress line          # commands built in _codes_cmds() (report paths live in DAILY_DIR)
              "what": "Discount codes for counted posters (Saral WRITE, only after preview + confirm), then the local Sathi list"},
    "active": {"label": "Check for active affiliates", "group": "saral", "usual": "preview about 1 min, moves about 1 min", "timeout": 1800,
               "cmd": ["tools/sathi/sathi_read.py", "--apply"], "two_step": True, "env": {"PYTHONUNBUFFERED": "1"},
               "what": "Moves creators who are active in Sathi to Active affiliate in Saral (Saral WRITE, only after preview + confirm)"},
    "stages": {"label": "Check stages", "group": "saral", "usual": "preview about 1.5 min, moves about 1 min", "timeout": 1800,
               "cmd": ["tools/sathi/sathi_read.py", "--apply"], "two_step": True, "env": {"PYTHONUNBUFFERED": "1"},
               "what": "Fixes Onboarded / Posted / INVITED stages in Saral from local records (Saral WRITE, only after preview + confirm)"},
    "publish": {"label": "Publish to online sheet", "group": "sheet", "usual": "preview about 30 s, publish about 1 min", "timeout": 1200,
                "cmd": ["tools/registry/publish_sheet.py"], "two_step": True, "env": {"PYTHONUNBUFFERED": "1"},
                "what": "Copies the LOCAL data to the online sheet (never Paid partnership); writes only after preview + confirm"},
}
DAILY_DIR = QUEUE / "daily"
CODES_MAX_AGE = 15 * 60                              # a preview older than this can't be confirmed (ask for a new one)
_CID_RE = re.compile(r"^C\d+$")


def _rel(p):
    try:
        return str(pathlib.Path(p).resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except Exception:
        return str(p)


def _codes_cmds(ids=None):
    """-> (preview cmd, live cmd, sathi refresh cmd). ids=None: the live command with placeholders (for display)."""
    prev = ["tools/sathi/saral_codes.py", "--report", _rel(DAILY_DIR / "codes_preview.json")]
    live = ["tools/sathi/saral_codes.py", "--live", "--max", str(len(ids)) if ids else "N",
            "--only", ",".join(ids) if ids else "<previewed ids>", "--report", _rel(DAILY_DIR / "codes_live.json")]
    return prev, live, ["tools/sathi/sathi_read.py", "--apply"]


DAILY["codes"]["cmd"] = _codes_cmds()[0]


def _codes_preview(key="codes"):
    """The last preview (read-only): {planned, skipped, already, flags, stopped, stop_reason, at, age, fresh} or None
    (missing / used / unreadable). key: codes / active (both written by the script's --report)."""
    f = DAILY_DIR / f"{key}_preview.json"
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
        age = time.time() - f.stat().st_mtime
    except Exception:
        return None
    if r.get("live"):
        return None
    return {"planned": r.get("planned") or [], "skipped": r.get("skipped") or [], "flags": r.get("flags") or [],
            "already": r.get("already") or [], "stopped": bool(r.get("stopped")), "stop_reason": r.get("stop_reason") or "",
            "at": dt.datetime.fromtimestamp(f.stat().st_mtime, IST).strftime("%Y-%m-%dT%H:%M:%S+05:30"),
            "age": round(age), "fresh": age <= CODES_MAX_AGE}


SATHI_CSV = ROOT / "data" / "sathi_affiliates.csv"


def _active_cmds(ids=None, key="active"):
    """-> (refresh, dry run, live) for Check for active affiliates / Check stages. ids=None: live with placeholders."""
    script = {"active": "tools/sathi/saral_set_active_fast.py", "stages": "tools/sathi/saral_stages.py"}[key]
    return (["tools/sathi/sathi_read.py", "--apply"],
            [script] + (["--all"] if key == "stages" else []) + ["--report", _rel(DAILY_DIR / f"{key}_preview.json")],
            [script, "--live", "--max", str(len(ids)) if ids else "N",
             "--only", ",".join(ids) if ids else "<previewed ids>", "--report", _rel(DAILY_DIR / f"{key}_live.json")])


def _stages_summary(reports, log):
    out = {"headline": "", "items": [], "flags": []}
    rep = reports.get("report")
    if reports.get("mode") == "preview":
        m = re.search(r"^WRITTEN .*\((\d+) rows\)", log, re.M)
        sathi_t = f"Sathi list refreshed ({m.group(1)} ambassadors)" if m else "Sathi list NOT refreshed (see the log)"
        if not rep:
            out["headline"] = sathi_t + " · no dry-run report (see the log)"
            out["flags"] = [l.strip() for l in log.splitlines() if l.strip().startswith("STOPPED")]
            return out
        fl = [str(x) for x in rep.get("flags") or []]
        out["headline"] = (f"Checked {rep.get('checked', 0)} · {rep.get('ok', 0)} already right · {len(rep.get('planned') or [])} to move · "
                           f"{len(fl)} flag(s) · " + sathi_t + (" · STOPPED" if rep.get("stopped") else ""))
        out["flags"] = (["STOPPED: " + (rep.get("stop_reason") or "see the log")] if rep.get("stopped") else []) + fl
        return out
    n = reports.get("n") or 0
    if not rep:
        out["headline"] = "No report was written (see the log)"
        out["flags"] = [l.strip() for l in log.splitlines() if l.strip().startswith("STOPPED")]
        return out
    res = [str(x).strip() for x in rep.get("results") or []]
    moved = [l for l in res if l.startswith(("MOVED ", "DONE "))]
    out["headline"] = f"{len(moved)} stage(s) fixed"
    for l in res:
        if l.startswith(("MOVED ", "DONE ")):
            out["items"].append(l.split(" ", 1)[1])
        elif l.startswith("SKIP "):
            out["items"].append("skipped " + l[5:])
        elif l.startswith("FLAG "):
            out["flags"].append(l[5:])
    if rep.get("stopped"):
        why = rep.get("stop_reason") or next((l.strip() for l in reversed(log.splitlines()) if l.strip().startswith("STOPPED")), "see the log")
        out["flags"].insert(0, f"Stopped early: {len(moved)} of {n} done – {why}")
    out["flags"] += [str(x) for x in rep.get("flags") or []]
    return out


def _sathi_counts():
    """'Sathi: X active · Y not active' from the local Sathi list (display only)."""
    try:
        import csv
        with SATHI_CSV.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        a = sum(1 for r in rows if (r.get("sathi_status") or "").strip().lower() == "active")
        return f"Sathi: {a} active · {len(rows) - a} not active"
    except Exception:
        return ""


def _active_summary(reports, log):
    out = {"headline": "", "items": [], "flags": []}
    rep = reports.get("report")
    m = re.search(r"^WRITTEN .*\((\d+) rows\)", log, re.M)
    if reports.get("mode") == "preview":
        sathi_t = f"Sathi list refreshed ({m.group(1)} ambassadors)" if m else "Sathi list NOT refreshed (see the log)"
        if not rep:
            out["headline"] = sathi_t + " · no dry-run report (see the log)"
            out["flags"] = [l.strip() for l in log.splitlines() if l.strip().startswith("STOPPED")]
            return out
        pl = rep.get("planned") or []
        out["headline"] = ((f"Preview: {len(pl)} would move to Active affiliate" if pl else "Preview: nobody to move right now")
                           + f" · {len(rep.get('already') or [])} already active · {len(rep.get('skipped') or [])} skipped · " + sathi_t
                           + (" · STOPPED" if rep.get("stopped") else ""))
        out["items"] = [f"{x.get('creator_id', '')} {x.get('name', '')}: already Active affiliate in Saral" for x in rep.get("already") or []] + \
            [f"skipped {x.get('creator_id', '')} {x.get('name', '')}: {x.get('why', '')}" for x in rep.get("skipped") or []]
        out["flags"] = ([f"STOPPED: {rep.get('stop_reason') or 'see the log'}"] if rep.get("stopped") else []) + [str(x) for x in rep.get("flags") or []]
        return out
    n = reports.get("n") or 0
    if not rep:
        out["headline"] = "No report was written (see the log)"
        out["flags"] = [l.strip() for l in log.splitlines() if l.strip().startswith("STOPPED")]
        return out
    res = [str(x).strip() for x in rep.get("results") or []]
    ch = [l for l in res if l.startswith("CHANGED ")]
    al = rep.get("already") or []
    out["headline"] = f"{len(ch)} moved to Active affiliate" + (f" · {len(al)} already active (record updated)" if al else "")
    for l in ch:
        mm = re.match(r"^CHANGED (.+?): (\S+(?: \S+)?) -> ACTIVE AFFILIATE", l)
        out["items"].append(f"{mm.group(1)}: {mm.group(2)} → Active affiliate" if mm else l[8:])
    out["items"] += [f"{x.get('creator_id', '')} {x.get('name', '')}: already active (record updated)" for x in al]
    if rep.get("stopped"):
        out["flags"].append(f"Stopped early: {len(ch)} of {n} done – {rep.get('stop_reason') or 'see the log'}")
    out["flags"] += [str(x) for x in rep.get("flags") or []]
    return out


def _active_run(key, j, st, t0, mode, ids):
    refresh, dry, live = _active_cmds(ids, key)
    reports = {"mode": mode, "n": len(ids or [])}
    with (DAILY_DIR / f"{key}.log").open("w", encoding="utf-8") as logf:
        if mode == "preview":
            f = DAILY_DIR / f"{key}_preview.json"
            code = _step(key, refresh, logf, st, 300)
            if code == 0:           # the dry run plans from the local Sathi list: only on a fresh list
                st.update(step="Step 2/2 Dry run (reads Saral, writes nothing)", cmd2=_cmd_text(dry))
                _dsave(key, st)
                code = _step(key, dry, logf, st, j["timeout"])
                if _fresh(f, t0):
                    reports["report"] = json.loads(f.read_text(encoding="utf-8"))
                    if reports["report"].get("stopped") and code == 0:
                        code = 1            # a stopped dry run is not a successful preview: no confirm
                elif code == 0:
                    code = 1
            else:
                logf.write(f"\n{now()} STOPPED: the Sathi refresh failed, so no dry run\n")
        else:
            f = DAILY_DIR / f"{key}_live.json"
            st.update(step="Moving to Active affiliate" if key == "active" else "Moving stages", cmd=_cmd_text(live))
            _dsave(key, st)
            code = _step(key, live, logf, st, j["timeout"])
            if _fresh(f, t0):
                reports["report"] = json.loads(f.read_text(encoding="utf-8"))
    log = (DAILY_DIR / f"{key}.log").read_text(encoding="utf-8", errors="replace")
    return code, _summary(key, t0, log, reports)


REG = pathlib.Path(os.environ["GLOOT_PUBLISH_REG"]) if os.environ.get("GLOOT_PUBLISH_REG") else ROOT / "tools" / "registry"   # env: TESTS ONLY (publish_log/history are only read)
PUBLISH_APPLY = ["tools/registry/publish_sheet.py", "--apply"]


def _publish_parse(text):
    """publish_sheet.py output (after the last RUN line) -> {tabs: [line], problems: [{line, details}], dry, stopped}.
    A problem = a line with 'NOT published' or starting 'PUBLISH STOPPED'; its details are the lines indented under it."""
    runs = [m.start() for m in re.finditer(r"^.* RUN python ", text, re.M)]
    lines = (text[runs[-1]:].splitlines()[1:] if runs else text.splitlines())
    tabs, probs, cur = [], [], None
    for l in lines:
        s_ = l.strip()
        if not s_:
            cur = None
            continue
        if "NOT published" in l or s_.startswith("PUBLISH STOPPED"):
            cur = {"line": s_, "details": []}
            probs.append(cur)
        elif l.startswith("    ") and cur is not None:
            cur["details"].append(s_)
        else:
            cur = None
            if l.startswith("  ") and not l.startswith("    "):
                tabs.append(s_)
    return {"tabs": tabs, "problems": probs, "dry": any(l.startswith("PUBLISH DRY RUN") for l in lines),
            "stopped": any(l.strip().startswith("PUBLISH STOPPED") for l in lines)}


def _publish_preview():
    """The last publish preview (server-written, read-only here) + age/fresh, or None (missing / used)."""
    f = DAILY_DIR / "publish_preview.json"
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
        age = time.time() - f.stat().st_mtime
    except Exception:
        return None
    return {**r, "age": round(age), "fresh": age <= CODES_MAX_AGE}


def _publish_last():
    """'Last published' for the box: the latest last_published across tabs in publish_log.json (display only)."""
    try:
        log = json.loads((REG / "publish_log.json").read_text(encoding="utf-8"))
        return max((v.get("last_published") or "" for v in log.values() if isinstance(v, dict)), default="")
    except Exception:
        return ""


def _publish_history_since(t0):
    """The publisher's last publish_history.jsonl entry, only if it was written after this job started."""
    try:
        last = (REG / "publish_history.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1]
        r = json.loads(last)
        return r if dt.datetime.fromisoformat(r["at"]).timestamp() >= t0 - 1 else None
    except Exception:
        return None


def _publish_summary(reports, log):
    out = {"headline": "", "items": [], "flags": []}
    p = _publish_parse(log)
    flags = [x["line"] + ("" if not x["details"] else " | " + " | ".join(x["details"][:8])) for x in p["problems"]]
    if reports.get("mode") == "preview":
        out["items"], out["flags"] = p["tabs"], flags
        out["headline"] = ("Preview STOPPED (nothing can be published)" if p["stopped"] else
                           f"Preview: {len(p['tabs'])} part(s) listed · {len(p['problems'])} problem(s)" if p["dry"] else
                           "Preview did not finish (see the log)")
        return out
    h = reports.get("history")
    out["flags"] = flags
    if not h:
        out["headline"] = "Nothing was recorded as published (see the log)"
        return out
    tabs = h.get("tabs") or {}
    bad = [t for t, v in tabs.items() if not (v or {}).get("ok")]
    out["headline"] = f"Published {len(tabs) - len(bad)} of {len(tabs)} parts" + (f" · {len(bad)} not published ({', '.join(bad)})" if bad else "")
    out["items"] = [f"{t}: {(v or {}).get('detail') or 'published'}" if (v or {}).get("ok") else
                    f"{t}: NOT published" + (f" ({v.get('detail')})" if (v or {}).get("detail") else "") for t, v in tabs.items()]
    return out


def _publish_run(key, j, st, t0, mode, ids=None):
    reports = {"mode": mode}
    with (DAILY_DIR / f"{key}.log").open("w", encoding="utf-8") as logf:
        if mode == "preview":
            code = _step(key, j["cmd"], logf, st, j["timeout"])
        else:
            st.update(step="Publishing to online sheet", cmd=_cmd_text(PUBLISH_APPLY))
            _dsave(key, st)
            code = _step(key, PUBLISH_APPLY, logf, st, j["timeout"])
            reports["history"] = _publish_history_since(t0)
    log = (DAILY_DIR / f"{key}.log").read_text(encoding="utf-8", errors="replace")
    if mode == "preview":
        p = _publish_parse(log)
        ok = code == 0 and p["dry"] and not p["stopped"]
        rec = {"ok": ok, "at": now(), "tabs": p["tabs"], "problems": p["problems"]}
        f = DAILY_DIR / "publish_preview.json"
        f.with_suffix(".tmp").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        f.with_suffix(".tmp").replace(f)
        if not ok and code == 0:
            code = 1
    return code, _summary(key, t0, log, reports)


def _publish_check(d):
    """Publish: -> (mode, None, error). confirm only after a successful preview < 15 min old, the one the page showed."""
    mode = d.get("mode") or "preview"
    if mode == "preview":
        return mode, None, ""
    if mode != "confirm":
        return mode, None, "Unknown mode."
    st_ = _dstate("publish")
    pv = _publish_preview()
    if not pv or st_.get("mode") != "preview" or st_.get("status") != "done":
        return mode, None, "No preview to confirm. Click \"Publish to online sheet – preview\" first."
    if not pv.get("ok"):
        return mode, None, "The last preview did not succeed; run a new preview."
    if not pv["fresh"]:
        return mode, None, f"The preview is {pv['age'] // 60} min old (more than {CODES_MAX_AGE // 60} min). Run a new preview first."
    if d.get("at") != pv.get("at"):
        return mode, None, "The preview changed since the page showed it; look at the new preview and confirm again."
    return mode, None, ""
DAILY_STUB = os.environ.get("GLOOT_DAILY_STUB")      # TESTS ONLY: a stub script run instead of the real one (gets the job key first)
_DLOCK = threading.Lock()
_DTHREADS = {}                                       # group -> running thread


def _cmd_text(args):
    return "python " + " ".join(a if " " not in a else f'"{a}"' for a in args)


def _pid_alive(pid):
    try:
        pid = int(pid)
    except Exception:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259          # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _dstate(key):
    try:
        return json.loads((DAILY_DIR / f"{key}.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _dsave(key, st):
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DAILY_DIR / f"{key}.json.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(DAILY_DIR / f"{key}.json")


def _tail(key, n=1):
    try:
        lines = [l.strip() for l in (DAILY_DIR / f"{key}.log").read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except Exception:
        return []
    return lines[-n:]


_HANDLE_LINE = re.compile(r"^\s{2}(?:FLAG )?@([A-Za-z0-9._]+):")
STORY_BRAND = "glootgirl"


def daily_progress(key, text):
    """Step-level progress from the job's own output (read-only): {n, total, step, x, y, text}. Story check: 1 opening
    Instagram, 2 creators X/Y ('Watching N creator(s)', then one '  @handle:' / '  FLAG @handle:' line per creator),
    3 @glootgirl reposts, 4 saving + local refresh ('New tagged stories:'), 5 recheck of flagged creators X/Y.
    Post check: 1 opening Instagram, 2 creators X/Y ('Checking latest N posts of M'), 3 saving + local refresh."""
    runs = [m.start() for m in re.finditer(r"^.* RUN python ", text, re.M)]
    part = text[runs[-1]:] if runs else text
    lines = part.splitlines()
    def creators(total_re):
        y = next((int(m.group(1)) for l in lines for m in [re.search(total_re, l)] if m), None)
        seen = []
        for l in lines:
            m = _HANDLE_LINE.match(l)
            if m and m.group(1).lower() != STORY_BRAND and m.group(1) not in seen:
                seen.append(m.group(1))
        return len(seen), y
    if key == "stories":
        total = 5
        if len(runs) > 1:
            x, y = creators(r"Watching (\d+) creator")
            return {"n": 5, "total": total, "step": "rechecking flagged creators", "x": x, "y": y,
                    "text": f"step 5 of 5: rechecking flagged creators {x}/{y if y is not None else '?'}"}
        if any(l.startswith("New tagged stories:") for l in lines):
            return {"n": 4, "total": total, "step": "saving results and refreshing local files", "text": "step 4 of 5: saving results and refreshing local files"}
        if any(re.match(r"^\s{2}@" + STORY_BRAND + r":", l) for l in lines):
            return {"n": 3, "total": total, "step": "checking @glootgirl reposts", "text": "step 3 of 5: checking @glootgirl reposts"}
        x, y = creators(r"Watching (\d+) creator")
        if y is not None:
            return {"n": 2, "total": total, "step": "checking creators", "x": x, "y": y, "text": f"step 2 of 5: checking creators {x}/{y}"}
        return {"n": 1, "total": total, "step": "opening Instagram", "text": "step 1 of 5: opening Instagram"}
    if key == "posts":
        if any(l.startswith("New Gloot posts:") for l in lines):
            return {"n": 3, "total": 3, "step": "saving results and refreshing local files", "text": "step 3 of 3: saving results and refreshing local files"}
        x, y = creators(r"Checking latest \d+ posts of (\d+) delivered")
        if y is not None:
            return {"n": 2, "total": 3, "step": "checking creators", "x": x, "y": y, "text": f"step 2 of 3: checking creators {x}/{y}"}
        return {"n": 1, "total": 3, "step": "opening Instagram", "text": "step 1 of 3: opening Instagram"}
    if key in ("active", "stages"):     # preview = 1 sathi_read --apply, 2 dry run; confirm = one --live run
        head = text[runs[-1]:].splitlines()[0] if runs else ""
        if " --live " in head:
            return {"n": 1, "total": 1, "step": "Moving", "text": "moving to Active affiliate" if key == "active" else "moving stages"}
        if "saral_set_active_fast.py" in head or "saral_stages.py" in head:
            return {"n": 2, "total": 2, "step": "Dry run", "text": "step 2 of 2: dry run (reads Saral, writes nothing)"}
        return {"n": 1, "total": 2, "step": "Refreshing local Sathi list", "text": "step 1 of 2: refreshing local Sathi list"}
    if key == "codes":          # preview = one dry run; confirm = step 1 saral_codes --live, step 2 sathi_read --apply
        if len(runs) > 1 or (runs and "sathi_read.py" in text[runs[-1]:].splitlines()[0]):
            return {"n": 2, "total": 2, "step": "Refreshing local Sathi list", "text": "step 2 of 2: refreshing local Sathi list"}
        if runs and " --live " in text[runs[-1]:].splitlines()[0]:
            return {"n": 1, "total": 2, "step": "Generating codes", "text": "step 1 of 2: generating codes"}
        return {"n": None, "total": None, "step": "Preview (dry run, reads Saral, writes nothing)",
                "text": "preview (dry run, reads Saral, writes nothing)"}
    last = next((l.strip() for l in reversed(lines) if l.strip() and " RUN python " not in l), "")
    return {"n": None, "total": None, "step": "", "text": last[:160]}


def _log_text(key):
    try:
        return (DAILY_DIR / f"{key}.log").read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _busy_msg(key, other):
    """The rule, in words: why this button can't start now."""
    st_ = _dstate(other)
    el = round(time.time() - st_["t0"]) if st_.get("t0") else None
    pr = daily_progress(other, _log_text(other))["text"]
    el_t = (f"{el // 60} min {el % 60} s" if el >= 60 else f"{el} s") if el is not None else ""
    why = {"instagram": "same Instagram session", "saral": "same Saral session", "sheet": "same online sheet"}.get(DAILY[key]["group"], "same order file")
    return (f"{DAILY[key]['label']} can't start while {DAILY[other]['label']} is running ({why}"
            + (f"; {pr}" if pr else "") + (f", {el_t}" if el_t else "") + "). It will be clickable again when that finishes.")


def _step(key, args, logf, st, timeout):
    full = [DAILY_STUB, key, *args] if DAILY_STUB else [str(ROOT / args[0]), *args[1:]]
    logf.write(f"\n{now()} RUN {_cmd_text(args)}\n")
    logf.flush()
    p = subprocess.Popen([sys.executable, *full], cwd=str(ROOT), env={**os.environ, **ENV, **(DAILY[key].get("env") or {})}, stdin=subprocess.DEVNULL,
                         stdout=logf, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    st["pid"] = p.pid
    _dsave(key, st)
    try:
        return p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        logf.write(f"\n{now()} STOPPED: ran longer than {timeout // 60} min\n")
        return -9


def _fresh(path, t0):
    try:
        return path.stat().st_mtime >= t0 - 1
    except Exception:
        return False


def _summary(key, t0, log, reports):
    """-> {headline, items, flags} for the finished job (reads the job's own report files, read-only)."""
    out = {"headline": "", "items": [], "flags": []}
    if key in ("orders", "orders_new"):
        f = OS / "last_fast_run.json"
        if not _fresh(f, t0):
            out["headline"] = "No new order report was written (see the log)."
            return out
        r = json.loads(f.read_text(encoding="utf-8"))
        out["headline"] = (f"{len(r.get('changed') or [])} status change(s) · {len(r.get('added') or [])} new onboarded · "
                           f"{len(r.get('tracking_found') or [])} tracking link(s) found · {r.get('checked_by_link', 0)} checked by link")
        out["items"] = [str(x) for x in (r.get("added") or [])] + [str(x) for x in (r.get("changed") or [])] + \
            ["tracking: " + str(x) for x in (r.get("tracking_found") or [])]
        out["flags"] = [str(x) for x in (r.get("flags") or [])]
    elif key == "stories":
        first, again = reports.get("first") or {}, reports.get("recheck") or {}
        if not first:
            out["headline"] = "No new story report was written (see the log)."
            return out
        t = first.get("totals") or {}
        t2 = again.get("totals") or {}
        per = {}
        for rep in (first, again):
            for c in rep.get("creators") or []:
                n = len(c.get("recorded") or [])
                if n:
                    per[c.get("handle")] = per.get(c.get("handle"), 0) + n
        gg = len(((first.get("glootgirl") or {}).get("new_reposts")) or [])
        rech = first.get("recheck_handles") or []
        out["headline"] = (f"{t.get('new_tagged', 0) + t2.get('new_tagged', 0)} new tagged stories from {len(per)} creator(s) · "
                           f"{gg} new @glootgirl repost(s) · {t.get('creators_watched', 0)} creators watched"
                           + (f" · {len(rech)} flagged creator(s) rechecked" if rech else "")
                           + ("" if first.get("ok", True) and again.get("ok", True) else " · REPORT SAYS NOT OK (see problems)"))
        out["items"] = [f"@{h}: {n} new" for h, n in sorted(per.items(), key=lambda x: -x[1])]
        rechecked = set(rech) if again else set()
        out["flags"] = [x for x in (first.get("flags") or []) if not any(x.startswith("@" + h + ":") for h in rechecked)] + \
            [x + " (after recheck)" for x in (again.get("flags") or [])] + [str(x) for x in (first.get("problems") or []) + (again.get("problems") or [])]
    elif key == "posts":
        m = re.search(r"New Gloot posts: (\d+)\s+Waiting for review: (\d+)", log)
        out["headline"] = f"{m.group(1)} new Gloot post(s) · {m.group(2)} waiting for review" if m else "No post summary line in the log."
        out["flags"] = [l.strip()[5:] for l in log.splitlines() if l.strip().startswith("FLAG ")]
    elif key == "codes":
        return _codes_summary(reports, log)
    elif key == "publish":
        return _publish_summary(reports, log)
    elif key == "active":
        return _active_summary(reports, log)
    elif key == "stages":
        return _stages_summary(reports, log)
    elif key == "deploy":
        urls = re.findall(r"https://[^\s'\"]+\.pages\.dev[^\s'\"]*", log)
        out["headline"] = ("Deployed: " + urls[-1]) if urls else "Deploy finished (no URL in the output, see the log)."
    return out


def _codes_summary(reports, log):
    """Generate codes: preview -> who would get a code / skipped / flags; confirm -> counts from report["results"]."""
    out = {"headline": "", "items": [], "flags": []}
    rep = reports.get("report")
    if reports.get("mode") == "preview":
        if not rep:
            out["headline"] = "Preview failed: no preview report was written (see the log)."
            return out
        pl = rep.get("planned") or []
        out["headline"] = (f"Preview: {len(pl)} would get a code" if pl else "Preview: nobody needs a code right now") + \
            f" · {len(rep.get('skipped') or [])} skipped · {len(rep.get('flags') or [])} flag(s)"
        out["items"] = [f"skipped {x.get('creator_id', '')} {x.get('name', '')}: {x.get('why', '')}".strip() for x in rep.get("skipped") or []]
        out["flags"] = [str(x) for x in rep.get("flags") or []]
        return out
    n = reports.get("n") or 0
    sathi = reports.get("sathi")
    m = re.search(r"^WRITTEN .*\((\d+) rows\)", log, re.M)
    sathi_t = (f"Sathi list refreshed ({m.group(1)} ambassadors)" if m else
               "Sathi list NOT refreshed (see the log)" if sathi is not None else "Sathi list not refreshed (step 1 did not start)")
    if not rep:
        out["headline"] = "No code report was written (see the log) · " + sathi_t
        out["flags"] = [l.strip() for l in log.splitlines() if l.strip().startswith("STOPPED:")]
        return out
    res = [str(x).strip() for x in rep.get("results") or []]
    gen = invited = moved = skipped = 0
    for l in res:
        c = re.search(r"code (\S+) generated", l)
        tag = re.match(r"^(?:DONE|FLAG|MOVED|SKIP)\s+(C\d+ [^:]*):", l)
        if c:
            gen += 1
            out["items"].append(f"{tag.group(1) if tag else l[:40]}: {c.group(1)}" + ("" if l.startswith("DONE ") else " (stage NOT moved to INVITED)"))
        if l.startswith("DONE "):
            invited += 1
        elif l.startswith("MOVED "):
            moved += 1
            out["items"].append(l[6:])
        elif l.startswith("SKIP "):
            skipped += 1
            out["items"].append("skipped " + l[5:])
        if l.startswith("FLAG "):
            out["flags"].append(l[5:])
    parts = [f"{gen} code(s) generated", f"{invited} moved to INVITED"]
    if moved:
        parts.append(f"{moved} stage(s) fixed (code already there)")
    if skipped:
        parts.append(f"{skipped} skipped")
    out["headline"] = " · ".join(parts + [sathi_t])
    if rep.get("stopped"):
        why = next((l.strip() for l in reversed(log.splitlines()) if l.strip().startswith("STOPPED:")), "")
        out["flags"].insert(0, f"Stopped early: {len(res)} of {n} done - see log" + (f" ({why})" if why else ""))
    out["flags"] += [str(x) for x in rep.get("flags") or []]
    return out


def _codes_run(key, j, st, t0, mode, ids):
    """Generate codes job body. preview: one dry run. confirm: step 1 --live for the previewed ids, step 2 sathi_read."""
    prev_cmd, live_cmd, sathi_cmd = _codes_cmds(ids)
    reports = {"mode": mode, "n": len(ids or [])}
    with (DAILY_DIR / f"{key}.log").open("w", encoding="utf-8") as logf:
        if mode == "preview":
            f = DAILY_DIR / "codes_preview.json"
            code = _step(key, prev_cmd, logf, st, j["timeout"])
            if _fresh(f, t0):
                reports["report"] = json.loads(f.read_text(encoding="utf-8"))
            elif code == 0:
                code = 1
                logf.write(f"\n{now()} no preview report was written\n")
        else:
            f = DAILY_DIR / "codes_live.json"
            st.update(step="Step 1/2 Generating codes", cmd=_cmd_text(live_cmd))
            _dsave(key, st)
            try:
                code = _step(key, live_cmd, logf, st, j["timeout"])
            except Exception as e:          # failed to START: nothing ran in Saral, so no Sathi refresh either
                logf.write(f"\n{now()} STOPPED: step 1 could not start: {type(e).__name__}: {e}\n")
                logf.flush()
                code = None
            if code is not None:
                if _fresh(f, t0):
                    reports["report"] = json.loads(f.read_text(encoding="utf-8"))
                st.update(step="Step 2/2 Refreshing local Sathi list", cmd2=_cmd_text(sathi_cmd))
                _dsave(key, st)
                reports["sathi"] = _step(key, sathi_cmd, logf, st, 300)
                code = code or reports["sathi"]
            else:
                code = 1
    log = (DAILY_DIR / f"{key}.log").read_text(encoding="utf-8", errors="replace")
    return code, _summary(key, t0, log, reports)


def _daily_run(key, mode=None, ids=None):
    j = DAILY[key]
    t0 = time.time()
    st = {"job": key, "status": "running", "started": now(), "t0": t0, "cmd": _cmd_text(j["cmd"]), "step": j["label"]}
    if j.get("two_step"):
        first = {"codes": ("Preview (dry run, reads Saral, writes nothing)", "Step 1/2 Generating codes"),
                 "publish": ("Preview (dry run, reads the online sheet, writes nothing)", "Publishing to online sheet"),
                 "active": ("Step 1/2 Refreshing local Sathi list", "Moving to Active affiliate"),
                 "stages": ("Step 1/2 Refreshing local Sathi list", "Moving stages")}[key]
        st.update(mode=mode, ids=ids or [], step=first[0] if mode == "preview" else first[1])
        _dsave(key, st)
        code = 1
        try:
            code, summ = {"codes": _codes_run, "publish": _publish_run, "active": _active_run, "stages": _active_run}[key](key, j, st, t0, mode, ids)
        except Exception as e:
            summ, code = {"headline": f"{type(e).__name__}: {e}"[:300], "items": [], "flags": []}, code or 1
        st.update(status="done" if code == 0 else "failed", finished=now(), exit=code, summary=summ, seconds=round(time.time() - t0))
        if code != 0:
            st["error"] = (_tail(key, 1) or ["no output"])[0][:300]
        st.pop("pid", None)
        _dsave(key, st)
        with _DLOCK:
            _DTHREADS.pop(j["group"], None)
        return
    _dsave(key, st)
    code, reports = 1, {}
    try:
        with (DAILY_DIR / f"{key}.log").open("w", encoding="utf-8") as logf:
            code = _step(key, j["cmd"], logf, st, j["timeout"])
            if key == "stories" and code == 0:
                f = OS / "story_run_report.json"
                if _fresh(f, t0):
                    reports["first"] = json.loads(f.read_text(encoding="utf-8"))
                    hs = [h for h in (reports["first"].get("recheck_handles") or []) if re.match(r"^[A-Za-z0-9._]+$", str(h))]
                    if hs:          # the user: the recheck the run prints, but tagged-only like the daily check
                        st["step"] = f"Rechecking {len(hs)} flagged creator(s)"
                        st["cmd2"] = _cmd_text(j["recheck"] + hs)
                        _dsave(key, st)
                        t1 = time.time()
                        code = _step(key, j["recheck"] + hs, logf, st, j["timeout"])
                        if _fresh(f, t1):
                            reports["recheck"] = json.loads(f.read_text(encoding="utf-8"))
        log = (DAILY_DIR / f"{key}.log").read_text(encoding="utf-8", errors="replace")
        summ = _summary(key, t0, log, reports)
    except Exception as e:
        summ, code = {"headline": f"{type(e).__name__}: {e}"[:300], "items": [], "flags": []}, code or 1
    st.update(status="done" if code == 0 else "failed", finished=now(), exit=code, summary=summ,
              seconds=round(time.time() - t0))
    if code != 0:
        st["error"] = (_tail(key, 1) or ["no output"])[0][:300]
    st.pop("pid", None)
    _dsave(key, st)
    with _DLOCK:
        _DTHREADS.pop(j["group"], None)


def _codes_check(d, key="codes"):
    """Generate codes: -> (mode, ids, error). confirm = exactly the previewed ids (never re-planned), preview < 15 min old,
    the ids the page showed must be the ids in the preview file."""
    mode = d.get("mode") or "preview"
    if mode == "preview":
        return mode, None, ""
    if mode != "confirm":
        return mode, None, "Unknown mode."
    st_ = _dstate(key)
    pv = _codes_preview(key)
    if not pv or st_.get("mode") != "preview" or st_.get("status") != "done":
        return mode, None, f"No preview to confirm. Click \"{DAILY[key]['label']} – preview\" first."
    if pv.get("stopped"):
        return mode, None, "The preview stopped early; run a new preview."
    if not pv["fresh"]:
        return mode, None, f"The preview is {pv['age'] // 60} min old (more than {CODES_MAX_AGE // 60} min). Run a new preview first."
    ids = [str(x.get("creator_id") or "") for x in pv["planned"]]
    if not ids:
        return mode, None, ("Nobody needs a code right now (the preview planned no one)." if key == "codes"
                            else "Everyone is in the right stage (the preview planned no one)." if key == "stages"
                            else "Nobody to move right now (the preview planned no one).")
    if not all(_CID_RE.match(i) for i in ids) or len(set(ids)) != len(ids):
        return mode, None, "The preview has an unexpected creator id list; run a new preview."
    if list(d.get("ids") or []) != ids:
        return mode, None, "The preview changed since the page showed it; look at the new preview and confirm again."
    return mode, ids, ""


def daily_start(key, d=None):
    if key not in DAILY:
        return {"ok": False, "error": "Unknown job."}
    j = DAILY[key]
    extra = ()
    with _DLOCK:
        th = _DTHREADS.get(j["group"])
        if th and th.is_alive():
            other = next((k for k, v in DAILY.items() if v["group"] == j["group"] and _dstate(k).get("status") == "running"), key)
            return {"ok": False, "busy": True, "error": (f"{j['label']} is already running." if other == key else _busy_msg(key, other))}
        for k, v in DAILY.items():      # a run left by an earlier server process that is still going
            s_ = _dstate(k)
            if v["group"] == j["group"] and s_.get("status") == "running" and _pid_alive(s_.get("pid")):
                return {"ok": False, "busy": True, "error": (f"{j['label']} is already running." if k == key else _busy_msg(key, k))}
        if j.get("two_step"):
            mode, ids, err = (_publish_check(d or {}) if key == "publish" else _codes_check(d or {}, key))
            if err:
                return {"ok": False, "error": err}
            if mode == "confirm":       # the preview is used up: a second confirm needs a new preview
                pf = DAILY_DIR / f"{key}_preview.json"
                pf.replace(DAILY_DIR / f"{key}_preview.used.json")
            extra = (mode, ids)
        th = threading.Thread(target=_daily_run, args=(key, *extra), daemon=True)
        _DTHREADS[j["group"]] = th
        try:
            th.start()
        except Exception as e:          # never started: free the lock and give the preview back (not used)
            _DTHREADS.pop(j["group"], None)
            if extra and extra[0] == "confirm":
                (DAILY_DIR / f"{key}_preview.used.json").replace(DAILY_DIR / f"{key}_preview.json")
            return {"ok": False, "error": f"could not start ({type(e).__name__})"}
    if j.get("two_step"):
        return {"ok": True, "started": True, "msg": ("Preview started (dry run, nothing is written)." if extra[0] == "preview"
                                                     else f"Started: {len(extra[1])} code(s), then the Sathi list refresh." if key == "codes"
                                                     else f"Started: moving {len(extra[1])} to Active affiliate." if key == "active"
                                                     else f"Started: moving {len(extra[1])} stage(s)." if key == "stages"
                                                     else "Publishing to the online sheet started.")}
    return {"ok": True, "started": True, "msg": f"{j['label']} started ({j['usual']})."}


def _report_time(key):
    """Last run from the job's own report file (runs made outside the app, and the staging copy)."""
    try:
        if key in ("orders", "orders_new"):
            return dt.datetime.fromtimestamp((OS / "last_fast_run.json").stat().st_mtime, IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")
        if key == "stories":
            return json.loads((OS / "story_run_report.json").read_text(encoding="utf-8")).get("finished") or ""
        if key == "posts":
            return dt.datetime.fromtimestamp((OS / "post_seen.json").stat().st_mtime, IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")
    except Exception:
        return ""
    return ""


def daily_view():
    out = []
    for key, j in DAILY.items():
        st = _dstate(key)
        status = st.get("status") or ""
        if status == "running":
            th = _DTHREADS.get(j["group"])
            if not (th and th.is_alive()) and not _pid_alive(st.get("pid")):
                status = "interrupted"
        bk = next((k for k, v in DAILY.items() if k != key and v["group"] == j["group"] and _dstate(k).get("status") == "running"
                   and ((_DTHREADS.get(v["group"]) and _DTHREADS[v["group"]].is_alive()) or _pid_alive(_dstate(k).get("pid")))), "")
        busy = DAILY[bk]["label"] if bk else ""
        prog = daily_progress(key, _log_text(key)) if status == "running" else {}
        out.append({"key": key, "label": j["label"], "usual": j["usual"], "what": j["what"], "cmd": _cmd_text(j["cmd"]),
                    "cmd2": _cmd_text(j["recheck"]) + " <flagged handles>" if j.get("recheck") else "",
                    "status": status, "started": st.get("started", ""), "finished": st.get("finished", ""),
                    "elapsed": round(time.time() - st["t0"]) if status == "running" and st.get("t0") else st.get("seconds"),
                    "step": st.get("step", ""), "progress": (_tail(key, 1) or [""])[0][:200] if status == "running" else "",
                    "summary": st.get("summary"), "error": st.get("error", ""), "busy_with": busy,
                    "busy_msg": _busy_msg(key, bk) if bk else "", "prog": prog,
                    "last_run": st.get("finished") or _report_time(key), "last_run_from": "app" if st.get("finished") else "report file"})
        if key == "codes":          # two clicks: the preview (and its confirm button) + the commands each click runs
            _, live_cmd, sathi_cmd = _codes_cmds()
            pv = _codes_preview() if st.get("mode") == "preview" and status == "done" else None
            out[-1].update(two_step=True, mode=st.get("mode") or "", preview=pv, max_age_min=CODES_MAX_AGE // 60,
                           cmd2=_cmd_text(live_cmd) + "\nthen: " + _cmd_text(sathi_cmd))
        if key in ("active", "stages"):
            refresh, dry, live = _active_cmds(None, key)
            pv = _codes_preview(key) if st.get("mode") == "preview" and status in ("done", "failed") else None
            out[-1].update(two_step=True, mode=st.get("mode") or "", preview=pv, max_age_min=CODES_MAX_AGE // 60,
                           cmd=_cmd_text(refresh) + "\nthen: " + _cmd_text(dry), cmd2=_cmd_text(live), sathi=_sathi_counts())
        if key == "publish":
            pv = _publish_preview() if st.get("mode") == "preview" and status in ("done", "failed") else None
            out[-1].update(two_step=True, mode=st.get("mode") or "", preview=pv, max_age_min=CODES_MAX_AGE // 60,
                           cmd2=_cmd_text(PUBLISH_APPLY), last_published=_publish_last())
    return {"jobs": out, "staging": STAGING}


# ---- Round 1: "Today" panel (read-only, live data; reuses filters_data) ----
_TODAY = {"at": 0.0, "data": None}
_TLOCK = threading.Lock()
FU_DUE_DAYS = ("4-7", "8-14", "15+")          # filters_data.DAY_BUCKETS from 4 days on


def today():
    """Served from the last build (fast); a build older than 5 s is redone in the background (stale for at most a poll).
    Only the very first call (or one after 5 min idle) waits for a build."""
    d, age = _TODAY["data"], time.time() - _TODAY["at"]
    if d and age < 300:
        if age >= 5 and _TLOCK.acquire(blocking=False):
            def bg():
                try:
                    _today_build()
                except Exception as e:
                    print(f"{now()} today build failed: {e}", flush=True)
                finally:
                    _TLOCK.release()
            threading.Thread(target=bg, daemon=True).start()
        return d
    with _TLOCK:
        if _TODAY["data"] and time.time() - _TODAY["at"] < 5:
            return _TODAY["data"]
        return _today_build()


def _today_build():
    if True:
        t0 = time.time()
        fd = filters_data.build(LIVE_QUEUE if STAGING else QUEUE)
        rows = fd["creators"]
        name = {r["id"]: r["name"] or r["email"] or r["id"] for r in rows}
        ready = [r for r in rows if r["draft"] == "ready"]
        fu = [r for r in rows if r["v"]["order"] == "Delivered" and r["v"]["days"] in FU_DUE_DAYS and r["v"]["posted"] == "no"
              and r["wrote"] != "she" and r["draft"] == "none"]
        nod_all = [r for r in rows if r["wrote"] == "she" and r["draft"] == "none"]
        nod = [r for r in nod_all if not r["colleague"]]          # the user 27 Nov: colleague stages (Reached out / In conversation) left out
        old = [r for r in rows if r["draft"] == "outdated"]          # QA 27 Nov: "answered" (we wrote after her) is not outdated
        pend = {}
        try:
            import csv
            with (ROOT / "data" / "stories.csv").open(encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    if (r.get("decision") or "").strip() == "pending":
                        c = (r.get("creator_id") or "").strip() or "(no creator ID)"
                        pend[c] = pend.get(c, 0) + 1
        except Exception:
            pass
        try:
            lf = json.loads((OS / "last_fast_run.json").read_text(encoding="utf-8"))
        except Exception:
            lf = {}
        fl = failed_jobs()
        lst = lambda rs: [{"id": r["id"], "name": name[r["id"]]} for r in rs]
        items = [
            {"key": "ready", "label": "Ready to send", "n": len(ready), "hint": "creators with a draft written after her last message",
             "filter": [{"k": "draft", "sel": ["ready"]}], "group": "now"},
            {"key": "followups", "label": "Follow-ups due", "n": len(fu),
             "hint": "delivered 4+ days, not posted, she did not write last, no open draft",
             "filter": [{"k": "order", "sel": ["Delivered"]}, {"k": "days", "sel": list(FU_DUE_DAYS)}, {"k": "posted", "sel": ["no"]},
                        {"k": "wrote", "sel": ["we", ""]}, {"k": "draft", "sel": ["none"]}], "group": "now"},
            {"key": "nodraft", "label": "Wrote, no draft", "n": len(nod),
             "hint": "she wrote last and has no open draft; colleague stages left out" + (f" ({len(nod_all) - len(nod)} of them)" if len(nod_all) > len(nod) else ""),
             "filter": [{"k": "wrote", "sel": ["she"]}, {"k": "draft", "sel": ["none"]}, {"k": "colleague", "sel": ["no"]}], "group": "now"},
            {"key": "outdated", "label": "Outdated drafts", "n": len(old), "hint": "she wrote after the draft was made",
             "filter": [{"k": "draft", "sel": ["outdated"]}], "group": "check"},
            {"key": "stories", "label": "Stories to review", "n": sum(pend.values()), "group": "check",
             "ntext": f"{sum(pend.values())} stor{'y' if sum(pend.values()) == 1 else 'ies'} · {len(pend)} creator{'' if len(pend) == 1 else 's'}",
             "hint": f"{len(pend)} creator(s) with a pending story (data/stories.csv decision = pending)",
             "list": [{"id": c, "name": name.get(c, c), "n": n} for c, n in sorted(pend.items(), key=lambda x: -x[1])]},
            {"key": "orders", "label": "Order flags", "n": len(lf.get("flags") or []), "group": "check",
             "hint": "last order check " + str(lf.get("started") or "never"), "list": [{"text": str(x)} for x in (lf.get("flags") or [])]},
            {"key": "failed", "label": "Failed jobs", "n": len(fl), "group": "check", "hint": "background jobs that failed: Retry runs them again", "jobs": fl},
        ]
        for it, rs in (("ready", ready), ("followups", fu), ("nodraft", nod), ("outdated", old)):
            next(x for x in items if x["key"] == it)["ids"] = [r["id"] for r in rs]
        data = {"asof": fd.get("asof"), "items": items, "staging": STAGING, "ms": round((time.time() - t0) * 1000)}
        _TODAY.update(at=time.time(), data=data)
        return data


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            html = PAGE.read_text(encoding="utf-8")
            tag = f'<script src="/app.js?v={(HERE / "app.js").stat().st_mtime}"></script>'      # the page knows which app.js it runs
            tag += f'<script src="/filters.js?v={(HERE / "filters.js").stat().st_mtime}"></script>'      # stacked creator filters (the user 26 Nov)
            tag += f'<script src="/today.js?v={(HERE / "today.js").stat().st_mtime}"></script>'          # Today panel + daily buttons (Round 1, 27 Nov)
            if STAGING:
                tag += ('<div style="position:fixed;left:8px;bottom:8px;z-index:99;background:#b42318;color:#fff;font:600 12px system-ui;'
                        'padding:4px 10px;border-radius:999px;pointer-events:none">STAGING copy · read-only · nothing is saved</div>')
            html = html.replace("</body>", tag + "</body>") if "</body>" in html else html + tag
            self.send(200, html, "text/html; charset=utf-8")
        elif p == "/app.js":
            self.send(200, (HERE / "app.js").read_text(encoding="utf-8"), "text/javascript; charset=utf-8")
        elif p == "/filters.js":
            self.send(200, (HERE / "filters.js").read_text(encoding="utf-8"), "text/javascript; charset=utf-8")
        elif p == "/today.js":
            self.send(200, (HERE / "today.js").read_text(encoding="utf-8"), "text/javascript; charset=utf-8")
        elif p == "/api/today":          # Round 1: Today panel, read-only, live data
            try:
                data = today()
            except Exception as e:
                data = {"error": str(e)[:300]}
            self.send(200, json.dumps(data, ensure_ascii=False))
        elif p == "/api/daily":          # Round 1: daily routine jobs (state, progress, summary, last run, commands)
            self.send(200, json.dumps(daily_view(), ensure_ascii=False))
        elif p == "/api/filters":        # stacked creator filters (the user 26 Nov): read-only, live from data/*.csv
            try:
                data = filters_data.build(LIVE_QUEUE if STAGING else QUEUE)     # queue files are only read
                data["staging"] = STAGING      # staging: the page shows the draft request instead of posting it
            except Exception as e:
                data = {"error": str(e)[:300]}
            self.send(200, json.dumps(data, ensure_ascii=False))
        elif p == "/api/page":
            self.send(200, PAGE.read_text(encoding="utf-8"), "text/html; charset=utf-8")
        elif p == "/api/checklog":
            pd = pending()          # Round 1: routine drafting is the worker's; only non-routine requests wait for the main chat
            self.send(200, json.dumps({"log": read_log(), "pending": [x for x in pd if x.get("action") not in ROUTINE],
                                       "pending_routine": sum(1 for x in pd if x.get("action") in ROUTINE),
                                       "claude": claude_state()}, ensure_ascii=False))
        elif p == "/api/notifications":
            self.send(200, json.dumps(notifications()[::-1][:150], ensure_ascii=False))
        elif p == "/api/fresh":
            self.send(200, json.dumps(fresh()))
        elif p == "/api/stages":
            self.send(200, json.dumps(stages(), ensure_ascii=False))
        elif p == "/api/ready_ship":
            self.send(200, json.dumps(ready_to_ship(), ensure_ascii=False))
        elif p == "/api/affiliate_questions":
            self.send(200, json.dumps(affiliate_questions(), ensure_ascii=False))
        elif p == "/api/archived_no_reply":
            try:
                data = json.loads((RQ / "stamp_result.json").read_text(encoding="utf-8")).get("archived_no_reply", [])
            except Exception:
                data = []
            self.send(200, json.dumps(data, ensure_ascii=False))
        elif p == "/api/logged":
            self.send(200, json.dumps(undo_sent.listing(UNDO), ensure_ascii=False))
        elif p == "/api/queue_cards":
            self.send(200, json.dumps(queue_cards(), ensure_ascii=False))
        elif p == "/api/questions":
            self.send(200, json.dumps(load_q(), ensure_ascii=False))
        elif p == "/api/profiles":
            self.send(200, json.dumps(profiles()))
        elif p == "/api/personalize_pending":
            self.send(200, json.dumps({c: x.get("at", "") for c, x in pers_pending().items()}))
        elif p == "/api/worker_jobs":
            self.send(200, json.dumps(worker_jobs_view(), ensure_ascii=False))
        elif p == "/api/templates":      # Ready-made emails panel (the user 24 Nov): read live from reply-blocks.json, read-only
            try:
                tp = json.loads((ROOT / "knowledge" / "templates" / "reply-blocks.json").read_text(encoding="utf-8")).get("templates") or {}
                data = [{"key": k, "title": v.get("title") or k, "text": v.get("text") or ""} for k, v in tp.items() if isinstance(v, dict) and v.get("text")]
            except Exception as e:
                data = {"error": str(e)}
            self.send(200, json.dumps(data, ensure_ascii=False))
        elif p == "/api/scripts":        # Scripts panel (the user 25 Nov): reusable paragraphs, read live from reply-blocks.json "scripts", read-only
            try:
                sc = json.loads((ROOT / "knowledge" / "templates" / "reply-blocks.json").read_text(encoding="utf-8")).get("scripts") or {}
                data = [{"key": k, "title": v.get("title") or k, "text": v.get("text") or "", "group": v.get("group") or "Other"}
                        for k, v in sc.items() if isinstance(v, dict) and v.get("text")]
            except Exception as e:
                data = {"error": str(e)}
            self.send(200, json.dumps(data, ensure_ascii=False))
        elif p == "/api/version":
            self.send(200, json.dumps({"v": PAGE.stat().st_mtime, "app": max((HERE / x).stat().st_mtime for x in ("app.js", "filters.js", "today.js"))}))   # app: lets an open page see that app.js changed
        else:
            self.send(404, '{"error":"not found"}')

    def do_POST(self):
        if self.client_address[0] != "127.0.0.1":
            return self.send(403, '{"error":"local only"}')
        if STAGING:      # read-only copy: no button saves, logs, queues or reads Saral
            return self.send(200, json.dumps({"ok": False, "error": "Staging copy (read-only): nothing was saved. Use the real app on port 8765."}))
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except Exception:
            return self.send(400, '{"error":"bad json"}')
        p = self.path
        t0 = time.time()
        what = f"{p} {d.get('action') or ''} {d.get('id') or d.get('creator_id') or d.get('email') or d.get('stage_id') or ''}".strip()
        if p != "/api/notif_read":      # one line per click that reaches the server (so "never arrived" is provable)
            print(f"{now()} POST {what} received", flush=True)
        try:
            if p == "/api/sent":
                res = do_sent(d)
            elif p == "/api/notif_read":
                res = notif_read(d)
            elif p == "/api/answer":
                res = do_answer(d)
            elif p == "/api/affiliate_answer":
                res = do_affiliate_answer(d)
            elif p == "/api/check_one":
                res = do_check_one(d)
            elif p == "/api/check_posted":
                res = do_check_posted(d)
            elif p == "/api/unsent":
                res = do_unsent(d)
            elif p == "/api/refresh":
                res = do_refresh(d)
            elif p == "/api/personalize":
                res = do_personalize(d)
            elif p == "/api/draft_for_email":
                res = do_draft_for_email(d)
            elif p == "/api/quick_edit":
                res = do_quick_edit(d)
            elif p == "/api/detailed_edit" or (p == "/api/queue" and d.get("action") == "detailed_edit"):
                res = do_detailed_edit(d)
            elif p == "/api/worker_retry":
                res = do_worker_retry(d)
            elif p == "/api/daily_start":
                res = daily_start(d.get("job"), d)
            elif p == "/api/queue" and d.get("action") == "no_reply_needed":
                res = do_no_reply(d)
            elif p == "/api/queue":
                queue({k: d.get(k) for k in ("action", "id", "who", "text", "email")})
                res = {"ok": True, "msg": "Queued for Claude. The card updates when it's done."}
            else:
                return self.send(404, '{"error":"not found"}')
        except Exception as e:
            res = {"ok": False, "error": str(e)[:400]}
        if p != "/api/notif_read":
            print(f"{now()} POST {what} answered in {time.time() - t0:.1f}s: {'ok' if res.get('ok') else 'FAILED ' + str(res.get('error') or res.get('msg') or '')[:120]}", flush=True)
        self.send(200, json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
    if not STAGING:
        threading.Thread(target=_worker_watch, daemon=True).start()     # worker jobs -> notifications / worker_failed
    print(f"Reply Queue local app: http://127.0.0.1:{PORT}  (Ctrl+C to stop)", flush=True)
    srv.serve_forever()
