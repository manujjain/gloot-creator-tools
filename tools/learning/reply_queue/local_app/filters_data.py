"""Stacked creator filters for the Reply Queue local app (the user 26 Nov 2026). STAGING: served on port 8766 only.

GET /api/filters -> every creator of data/creators.csv with one value per filter dimension, plus the list of
dimensions and their options. READ-ONLY: only reads data/*.csv (through tools/registry/creators_lib.py, the same join
the cards use), live_stamps.json (inside creators_lib), the card files, reply-queue.html and the app's queue files.
Nothing is written, nothing leaves the PC.

Draft status (the user 26-27 Nov), one of three per creator:
  "ready"    she has an OPEN card with a written draft and has NOT written since that draft was made
  "outdated" she has an open draft, but her latest message (live_stamps.json her_last) is newer than the draft
  "answered" an open draft is outdated, but WE wrote after her latest message (QA 27 Nov): the card should close
  "none"     no open card with a draft
Open = a card file in tools/order_status/{recent_replies,conv_replies,followups,invites,to_review}/*.json without
"archived" (the same test the page and server.py find_card use); draft = a non-empty body / body_b / body_c / body_d.
Draft time = drafted_at, else written_at; a date without a time is compared by day, and on the same day by the message
the draft answered (the card's stamp.her_last). Plus the older Reply queue cards (cNNN) still above the archive in
reply-queue.html (their time = the message they answered, tools/learning/output/drafts/<N>.json her_last, +6 h like
server.py queue_cards). A card belongs to its creator_id; only a card without one is placed by its email.

Follow-ups done (27 Nov) = the highest of: status followup_N, logged follow-up notes, and her follow-up cards that
were closed as sent ("Sent A/B/C ..." or "Replied ..." in the card's archived.how), in followups/ AND followups/_archive/
(where the follow-up worker moves an earlier card before it writes her next one).

What "Write draft" would ask for (27 Nov): she wrote last -> "reply" (the reply worker); she has not posted, has a
delivery and did not write last -> "followup" (27 Nov: the background worker too, draft_worker.py followup, about
40 s; before that a draft_followups request for the main chat); anything else -> nothing to write (the reason is given).

Rules kept (knowledge/rules/data-ownership.md):
- a creator is her creator_id (C-number); nothing here is matched by Instagram handle.
- no hard-coded statuses or labels: the options of "Order status", "Our status", "Saral stage" and "Sathi status"
  are whatever values are in the files right now. Only the day ranges (DAY_BUCKETS) are a setting.
"""
import datetime as dt
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[4]
RQ = ROOT / "tools" / "learning" / "reply_queue"
SAST = dt.timezone(dt.timedelta(hours=2))            # same clock as the cards' "delivered N days ago" (posted_tab.py)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))  # the clock of every stamp in the card files / live_stamps.json
DAY_BUCKETS = [(0, 3), (4, 7), (8, 14), (15, None)]   # days since delivered; None = and more
FU_NOTE = re.compile(r"^\d{4}-\d\d-\d\d: followup ")   # the note mark_sent.py adds for a logged follow-up
UNDONE = re.compile(r"^\d{4}-\d\d-\d\d: log undone")   # the note undo_sent.py adds
SENT_HOW = re.compile(r"^(Sent [A-D]\b|Replied\b)")    # archived.how of a card that was closed because a message went out
OS_DIR = ROOT / "tools" / "order_status"
PAGE = RQ / "reply-queue.html"
OLD_DRAFTS = ROOT / "tools" / "learning" / "output" / "drafts"
CARD_FOLDERS = [("recent_replies", "reply"), ("conv_replies", "reply"), ("followups", "follow-up"),      # folder, what the draft is
                ("invites", "ambassador invite"), ("to_review", "reply")]
BODY_KEYS = ("body", "body_b", "body_c", "body_d")
WSTALE = 1800                                         # server.py WSTALE: an older waiting/running worker record is stale


def _lib():
    p = str(ROOT / "tools" / "registry")
    if p not in sys.path:
        sys.path.insert(0, p)
    import creators_lib as cl
    return cl


def days_since(delivered_at, iso_date="", now=None):
    """Days since delivery, counted like the cards do (posted_tab.py order_state): '9 Nov, 9:52AM' in the order file has
    no year, so this year, or last year when that would be in the future. Falls back to creators.csv delivered_date
    (ISO) when the order file has no readable time. None = no delivery date."""
    now = now or dt.datetime.now(SAST)
    try:
        d = dt.datetime.strptime((delivered_at or "").strip(), "%d %b, %I:%M%p").replace(year=now.year, tzinfo=now.tzinfo)
        if d > now + dt.timedelta(days=1):
            d = d.replace(year=now.year - 1)
        return max(0, (now - d).days)
    except ValueError:
        pass
    try:
        d = dt.datetime.strptime((iso_date or "").strip(), "%Y-%m-%d").replace(tzinfo=now.tzinfo)
        return max(0, (now - d).days)
    except ValueError:
        return None


def bucket(days):
    if days is None:
        return ""
    for lo, hi in DAY_BUCKETS:
        if days >= lo and (hi is None or days <= hi):
            return f"{lo}+" if hi is None else f"{lo}-{hi}"
    return ""


def followups_logged(status, notes):
    """Follow-ups logged in creators.csv: her status followup_N (kept by the app's Sent / Undo) while she is still in
    follow-up; once her status has moved on, the logged follow-up notes (one directly followed by 'log undone' doesn't count)."""
    m = re.match(r"followup_(\d+)$", status or "")
    if m:
        return int(m.group(1))
    parts = [x.strip() for x in (notes or "").split(" | ")]
    return sum(1 for i, x in enumerate(parts) if FU_NOTE.match(x) and not (i + 1 < len(parts) and UNDONE.match(parts[i + 1])))


def _ts(v):
    """ISO stamp from a card / live_stamps -> aware datetime (no zone = IST), or None. Date only -> None (see _date)."""
    v = str(v or "").strip()
    if len(v) < 16:
        return None
    try:
        d = dt.datetime.fromisoformat(v)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=IST)


def _date(v):
    try:
        return dt.date.fromisoformat(str(v or "").strip()[:10])
    except ValueError:
        return None


def _day(d):
    return d.strftime("%d %b").lstrip("0") if d else ""


def _by_email(creators):
    out = {}
    for cid, r in creators.items():
        e = (r.get("email") or "").strip().lower()
        if e and e not in out:
            out[e] = cid
    return out


def read_cards(creators):
    """-> (open cards per creator, follow-up cards closed as sent per creator, open cards nobody could be given). Read-only.
    open card = {kind, folder, file, date, at, answered, draft}; creators = creator_id -> creators.csv row."""
    by_email = _by_email(creators)
    out, fu_sent, unplaced = {}, {}, []

    def who(cid, email):
        cid = (cid or "").strip()
        if cid not in creators:                       # no creator ID on the card: her email decides (never her handle)
            cid = by_email.get((email or "").strip().lower(), "")
        return cid

    for folder, kind in CARD_FOLDERS:
        for f in sorted((OS_DIR / folder).glob("*.json")):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(r, dict):
                continue
            cid = who(r.get("creator_id"), r.get("email"))
            a = r.get("archived")
            if a:
                how = (a.get("how") if isinstance(a, dict) else "") or ""
                if folder == "followups" and cid and SENT_HOW.match(how):
                    fu_sent[cid] = fu_sent.get(cid, 0) + 1
                continue
            made = r.get("drafted_at") or r.get("written_at") or ""
            st = r.get("stamp") if isinstance(r.get("stamp"), dict) else {}
            rec = {"kind": kind, "folder": folder, "file": f.name, "date": str(_date(made) or ""), "at": str(made) if _ts(made) else "",
                   "answered": st.get("her_last") or "", "draft": any(str(r.get(k) or "").strip() for k in BODY_KEYS), "old": False}
            if cid:
                out.setdefault(cid, []).append(rec)
            else:
                unplaced.append(folder + "/" + f.name)
    # 27 Nov: a closed follow-up card is MOVED to followups/_archive/ when the follow-up worker writes her next one there
    # (followup_pack.py): it still counts as a follow-up done
    for f in sorted((OS_DIR / "followups" / "_archive").glob("*.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        a = r.get("archived") if isinstance(r, dict) else None
        cid = who(r.get("creator_id"), r.get("email")) if isinstance(a, dict) else ""
        if cid and SENT_HOW.match(a.get("how") or ""):
            fu_sent[cid] = fu_sent.get(cid, 0) + 1
    try:                                              # older Reply queue cards (cNNN) that are still open on the page
        html = PAGE.read_text(encoding="utf-8")
        arch = html.find('id="archlist"')
        for m in re.finditer(r'<article class="card[^"]*" id="c(\d+)"([^>]*)>', html):
            if arch > 0 and m.start() > arch:
                continue
            em = re.search(r'data-email="([^"]+)"', m.group(2))
            cid = who("", em.group(1) if em else "")
            if not cid:
                unplaced.append("reply-queue.html/c" + m.group(1))
                continue
            base = None                               # the message this old card answered (same reading as server.py queue_cards)
            for name in (f"{int(m.group(1))}.json", f"{int(m.group(1)):03d}.json"):
                if (OLD_DRAFTS / name).exists():
                    try:
                        txt = json.loads((OLD_DRAFTS / name).read_text(encoding="utf-8")).get("her_last") or ""
                        mm = re.match(r"\s*(\d{1,2} [A-Z][a-z]{2})(?: (\d{1,2}:\d{2}))?", txt)
                        if mm:
                            base = dt.datetime.strptime(mm.group(1) + " 2026 " + (mm.group(2) or "23:59"), "%d %b %Y %H:%M").replace(tzinfo=IST)
                    except Exception:
                        base = None
                    break
            out.setdefault(cid, []).append({"kind": "reply", "folder": "reply-queue.html", "file": "c" + m.group(1), "old": True, "draft": True,
                                            "date": str(base.date()) if base else "", "at": "",
                                            "answered": (base + dt.timedelta(hours=6)).isoformat() if base else ""})
    except Exception:
        pass
    return out, fu_sent, unplaced


def card_outdated(card, her_last):
    """True when she wrote after this draft was made. her_last = her newest message (aware datetime) or None."""
    if not her_last:
        return False
    made, day, ans = _ts(card.get("at")), _date(card.get("date")), _ts(card.get("answered"))
    if card.get("old"):
        return bool(ans and her_last > ans)
    if made:
        return her_last > made
    if day:                                           # draft time known by day only
        hd = her_last.astimezone(IST).date()
        return hd > day or (hd == day and bool(ans) and her_last > ans)
    return bool(ans and her_last > ans)               # no draft time at all: newer than the message it answered


def colleague_stages():
    """Saral stages the drafting pipeline skips (colleague handles them): read from draft_pack.py EARLY, never copied."""
    try:
        m = re.search(r"^EARLY\s*=\s*\(([^)]*)\)", (RQ / "draft_pack.py").read_text(encoding="utf-8"), re.M)
        return {x.lower() for x in re.findall(r"[\"']([^\"']+)[\"']", m.group(1))}
    except Exception:
        return set()


def outstanding(queue_dir, creators):
    """creator_id -> 'followup' | 'reply': draft requests still open in the app's queue. Read-only.
    requests.jsonl entries not in done.json (server.py pending): draft_followups (creator ID = id, or the last field of
    each line) and draft_for_email (her email); worker_jobs.jsonl: draft jobs still waiting / running (her email)."""
    out = {}
    if not queue_dir:
        return out
    q, by_email = pathlib.Path(queue_dir), _by_email(creators)
    try:
        done = set(json.loads((q / "done.json").read_text(encoding="utf-8")).get("ats", []))
    except Exception:
        done = set()
    try:
        for line in (q / "requests.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            if f"{r.get('at')}|{r.get('action')}|{r.get('id')}" in done:
                continue
            if r.get("action") == "draft_followups":
                for ln in (r.get("text") or "").splitlines():
                    cid = ln.rsplit("|", 1)[-1].strip()
                    if cid in creators:
                        out[cid] = "followup"
            elif r.get("action") == "draft_for_email":
                cid = by_email.get(str(r.get("email") or r.get("id") or "").strip().lower())
                if cid:
                    out.setdefault(cid, "reply")
    except Exception:
        pass
    try:
        latest = {}
        for line in (q / "worker_jobs.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                latest[r["id"]] = r
            except Exception:
                continue
        now = dt.datetime.now(IST)
        for r in latest.values():
            at = _ts(r.get("at"))
            if r.get("kind") in ("draft", "followup") and r.get("status") in ("waiting", "running") and at and (now - at).total_seconds() < WSTALE:
                for e in r.get("args") or []:
                    cid = by_email.get(str(e).strip().lower())
                    if cid:
                        out.setdefault(cid, "followup" if r.get("kind") == "followup" else "reply")
    except Exception:
        pass
    return out


def _pretty(v):
    return (v or "").replace("_", " ").strip()


def build(queue_dir=None):
    cl = _lib()
    data = cl.load_all()
    now = dt.datetime.now(SAST)
    sathi = {}
    try:
        for r in cl._read(ROOT / "data" / "sathi_affiliates.csv"):
            if (r.get("creator_id") or "").strip():
                sathi[r["creator_id"].strip()] = (r.get("sathi_status") or "").strip()
    except Exception:
        pass
    pend_story = {}
    try:
        for r in cl._read(ROOT / "data" / "stories.csv"):
            if (r.get("decision") or "").strip() == "pending" and (r.get("creator_id") or "").strip():
                pend_story[r["creator_id"].strip()] = pend_story.get(r["creator_id"].strip(), 0) + 1
    except Exception:
        pass
    talk = {}                          # her email -> [her newest message, our newest message] over ALL her threads
    thread = {}                        # her email -> (newest activity, thread id): the "Saral thread" link (the user 27 Nov)
    try:
        for tid, v in json.loads((RQ / "live_stamps.json").read_text(encoding="utf-8")).get("threads", {}).items():
            e = (v.get("email") or "").strip().lower()
            if e:
                act = max([x for x in (_ts(v.get("her_last")), _ts(v.get("our_last"))) if x] or [None], key=lambda x: x or dt.datetime.min.replace(tzinfo=IST))
                if act and (e not in thread or act > thread[e][0]):
                    thread[e] = (act, tid)
                t = talk.setdefault(e, [None, None])
                for i, k in enumerate(("her_last", "our_last")):
                    x = _ts(v.get(k))
                    if x and (t[i] is None or x > t[i]):
                        t[i] = x
    except Exception:
        pass
    cards, fu_sent, unplaced = read_cards(data["creators"])
    early = colleague_stages()
    asked = outstanding(queue_dir, data["creators"])
    rows = []
    for cid, raw in data["creators"].items():
        c = cl.creator(cid, data)
        if not c:
            continue
        o = c.get("order") or {}
        # delivery: the order file's time; creators.csv delivered_date (ISO) only when the order is Delivered but has no readable time
        days = days_since(o.get("delivered_at"), raw.get("delivered_date") if o.get("order_status") == "Delivered" else "", now) if o else None
        ns, npo = c["stories"]["gloot"], c["posts"]["gloot"]          # counted Gloot stories (not reshares) / Gloot posts
        fu = max(followups_logged(c.get("stored_status"), c.get("notes")), fu_sent.get(cid, 0))
        sar = c.get("saral") or {}
        her, our = talk.get((c.get("email") or "").strip().lower(), [None, None])
        wrote = "" if not (her or our) else "she" if her and (not our or her > our) else "we"
        last = max([x for x in (her, our) if x], default=None)
        mine = cards.get(cid, [])
        for x in mine:
            x["outdated"] = bool(x["draft"]) and card_outdated(x, her)
        drafts = sorted([x for x in mine if x["draft"]], key=lambda x: (not x["outdated"], x["at"] or x["date"]), reverse=True)
        fresh = [x for x in drafts if not x["outdated"]]
        dstate = "ready" if fresh else "outdated" if drafts else "none"
        if dstate == "outdated" and her and our and our > her:
            dstate = "answered"                       # QA 27 Nov: we wrote after her latest message -> answered, the card should close
        if drafts:
            top = drafts[0]
            when = _day(_date(top["date"]))
            dnote = top["kind"] + (" · old queue card" if top["old"] else "") + \
                (" · " + ("answers her " + when + " message" if top["old"] else when) if when else "") + \
                (f" · {len(drafts)} open drafts" if len(drafts) > 1 else "") + \
                (" · she wrote " + _day(her.astimezone(IST)) + ", after the draft" if dstate == "outdated" and her else "") +                 (" · we wrote " + _day(our.astimezone(IST)) + ", after her last message: card should close" if dstate == "answered" else "")
        else:
            dnote = "open card without a draft (To review)" if mine else ""
        posted = bool(ns or npo)
        stage = (sar.get("stage") or "").strip()
        if wrote == "she":
            kind, why = "reply", ""
        elif not posted and days is not None:
            kind, why = "followup", ""
        else:
            kind, why = "", ("she has posted and did not write last" if posted else "not delivered yet and she did not write last")
        rows.append({
            "id": cid, "name": c.get("name") or "", "email": (c.get("email") or "").strip().lower(),
            "handle": c.get("handle") if c.get("handle_verified") else "",      # only for the follow-up request line (same line as sheet_check.py)
            "profile": c.get("saral_profile") or "",
            "thread": ("https://app.getsaral.com/dashboard/inbox?threadId=" + thread[(c.get("email") or "").strip().lower()][1])
                      if (c.get("email") or "").strip().lower() in thread else "",
            "order": o.get("order_status", ""), "delivered_at": o.get("delivered_at", ""), "days": days,
            "stories": ns, "posts": npo, "fu": fu, "status": c.get("status") or "",
            "draft": dstate, "draft_note": dnote, "cards": mine, "products": str(o.get("products") or ""),
            "wrote": wrote, "last_contact": _day(last.astimezone(IST)) if last else "",
            "write": kind, "write_why": why, "colleague": stage.lower() in early, "stage": stage,
            "story_pending": pend_story.get(cid, 0), "asked": asked.get(cid, ""),
            "v": {"order": o.get("order_status", ""), "days": bucket(days), "posted": "yes" if posted else "no",
                  "followup": str(fu), "draft": dstate, "wrote": wrote, "status": c.get("status") or "", "saral": stage,
                  "sathi": sathi.get(cid, ""), "colleague": "yes" if stage.lower() in early else "no"}})

    def seen(key):                     # values present in the data right now, most common first
        n = {}
        for r in rows:
            n[r["v"][key]] = n.get(r["v"][key], 0) + 1
        return sorted(n, key=lambda v: (v == "", -n[v], v))

    dims = [
        {"key": "order", "label": "Order status", "source": "data/orders.csv order_status (her latest order row)",
         "options": [{"v": v, "label": v or "No order yet"} for v in seen("order")]},
        {"key": "days", "label": "Days since delivered", "source": "data/orders.csv delivered_at (same count as the cards)",
         "options": [{"v": b, "label": b + " days"} for b in (bucket(lo) for lo, _ in DAY_BUCKETS)] + [{"v": "", "label": "No delivery date"}]},
        {"key": "posted", "label": "Posted", "source": "data/stories.csv (decision gloot, not a reshare) + data/posts.csv (decision gloot)",
         "options": [{"v": "yes", "label": "Posted"}, {"v": "no", "label": "Not posted yet"}]},
        {"key": "followup", "label": "Follow-up", "source": "highest of: data/creators.csv status followup_N, logged follow-up notes, follow-up cards closed as sent / replied",
         "options": [{"v": v, "label": "No follow-up yet" if v == "0" else f"Follow-up {v} done"} for v in sorted(seen("followup"), key=int)]},
        {"key": "wrote", "label": "Who wrote last", "source": "live_stamps.json (last inbox check): her newest message vs our newest, over all her threads",
         "options": [{"v": "she", "label": "She wrote last"}, {"v": "we", "label": "We wrote last"}, {"v": "", "label": "No conversation in the inbox copy"}]},
        {"key": "draft", "label": "Draft", "source": "open card files in tools/order_status/{recent_replies,conv_replies,followups,invites,to_review} (not archived, with a written draft) + open older queue cards; outdated = she wrote after the draft was made",
         "options": [{"v": "ready", "label": "Draft ready"}, {"v": "outdated", "label": "Draft outdated"},
                     {"v": "answered", "label": "Answered, card should close"}, {"v": "none", "label": "No draft"}]},
        {"key": "status", "label": "Status", "source": "creators_lib.computed_status: the facts first (posted, delivered, affiliate), else data/creators.csv status",
         "options": [{"v": v, "label": _pretty(v) or "No status"} for v in seen("status")]},
        {"key": "saral", "label": "Saral stage", "source": "live_stamps.json: stage of her newest thread at the last inbox check",
         "options": [{"v": v, "label": v or "Not in the inbox copy"} for v in seen("saral")]},
        {"key": "sathi", "label": "Affiliate (Sathi)", "source": "data/sathi_affiliates.csv sathi_status",
         "options": [{"v": v, "label": _pretty(v) or "Not in Sathi"} for v in seen("sathi")]},
        {"key": "colleague", "label": "Colleague stage", "source": "Saral stage in draft_pack.py EARLY (your colleague handles her; no drafts)",
         "options": [{"v": "no", "label": "Not a colleague stage"}, {"v": "yes", "label": "Colleague stage"}]},
    ]
    rows.sort(key=lambda r: (r["days"] is None, -(r["days"] or 0), r["name"].lower()))
    return {"asof": now.astimezone(IST).strftime("%d %b %H:%M IST"), "dims": dims, "creators": rows, "cards_unplaced": unplaced}


if __name__ == "__main__":
    out = build()
    print(json.dumps({"creators": len(out["creators"]), "dims": [(d["key"], [o["label"] for o in d["options"]]) for d in out["dims"]]}, ensure_ascii=False, indent=1))
