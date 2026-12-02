"""Conversation stamps for Reply Queue cards (the user 15 Nov).

Every draft card carries a STAMP = the thread's state when the draft was written:
  her_last  = time of her newest message, our_last = time of our newest email (all stored in IST).
A Refresh scans the Saral inbox ONCE (inbox view only, no thread opened, read-only) and compares each open
card's stamp with the live values:
  - same     -> card stays, "Still current · checked <IST time>"
  - changed  -> card moves to the bottom of its tab ("New activity · rewriting"), with what changed;
               Claude then reads that thread live and rewrites (or archives if the user already replied).
The baseline stamp only changes when the card is (re)drafted; every refresh updates the LIVE values.

Usage:
  python stamp_check.py scan                      # inbox scan + compare all open cards (writes live_stamps.json)
  python stamp_check.py restamp <folder> <handle> # after a redraft: baseline = cached thread just read
Inbox fields used (Saral node): latest_received_on (her newest message), latest_received_email_id,
follow_up_email_date (our newest email while awaiting her reply), snippet.
"""
import datetime as dt
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(r"C:/projects/Glootnu agent/gloot-influence-os")
LEARN = ROOT / "tools" / "learning"
OS = ROOT / "tools" / "order_status"
THREADS = LEARN / "output" / "threads"
LIVE = LEARN / "reply_queue" / "live_stamps.json"
FOLDERS = ["recent_replies", "followups", "conv_replies", "to_review", "invites"]
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def ist(s):
    """Saral UTC string -> IST ISO string with seconds. None stays None."""
    if not s:
        return None
    d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def nice(s):
    """IST ISO -> '15 Nov 14:05 IST'."""
    if not s:
        return ""
    d = dt.datetime.fromisoformat(s)
    return d.strftime("%d %b %H:%M IST").lstrip("0")


def now_ist():
    return dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def tid_of(r):
    m = re.search(r"threadId=([0-9a-f]+)", r.get("thread_url") or "")
    return m.group(1) if m else None


def stamp_from_thread(email, tid=None):
    """Baseline from the cached live read of the thread (what the draft was written from)."""
    p = THREADS / f"{(email or '').lower()}.json"
    if not email or not p.exists():
        return None
    ts = json.loads(p.read_text(encoding="utf-8")).get("threads") or []
    t = next((x for x in ts if x.get("thread_id") == tid), None) if tid else None
    t = t or (ts[-1] if ts else None)
    if not t:
        return None
    hm = sorted([m for m in t["messages"] if not m["ours"] and m.get("date")], key=lambda m: m["date"])
    our = [m["date"] for m in t["messages"] if m["ours"] and m.get("date")]
    # every thread under her email (a creator can have 2+ threads): tid -> her newest message (IST)
    others = {}
    for x in ts:
        h = [m["date"] for m in x["messages"] if not m["ours"] and m.get("date")]
        others[x["thread_id"]] = ist(max(h)) if h else None
    return {"her_last": ist(hm[-1]["date"]) if hm else None, "her_last_id": hm[-1].get("id") if hm else None,
            "our_last": ist(max(our)) if our else None, "threads": others,
            "from": "thread read", "set_at": now_ist()}


def open_cards():
    for d in FOLDERS:
        for f in sorted((OS / d).glob("*.json")):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not r.get("archived"):
                yield d, f, r


def scan_inbox(stop_before=None):
    """stop_before (IST ISO): quick mode - stop paging once a page's oldest 'her newest message' is older than this.
    The inbox is sorted by her newest message, so nothing below can have a new message from her."""
    sys.path.insert(0, str(LEARN)); sys.path.insert(0, str(OS))
    import learn_guard as lg
    import check_orders as co
    from read_threads import Reader, email_of
    from playwright.sync_api import sync_playwright
    nodes = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
        lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
        page = ctx.new_page(); rd = Reader(page); rd.open_inbox()
        first = rd.lists[-1][1]; total = first["data"]["emails"]["totalCount"]

        def add(dd):
            n0 = 0
            for e in dd["data"]["emails"]["edges"]:
                n = e["node"]
                if n["thread_id"] not in nodes:
                    nodes[n["thread_id"]] = n; n0 += 1
            return n0
        def old_enough(dd):
            if not stop_before:
                return False
            ts = [e["node"].get("latest_received_on") for e in dd["data"]["emails"]["edges"] if e["node"].get("latest_received_on")]
            return bool(ts) and _t(ist(min(ts))) < _t(stop_before)
        add(first)
        last = first
        while len(nodes) < total and not old_enough(last):
            with page.expect_response(lambda r: "/inbox/all-email?after=" in r.url and "relationshipStageIds" not in r.url,
                                      timeout=60000) as resp:
                lg.safe_click(page.locator(".arrow-pagination-component > .box").last, "next_page")
            last = resp.value.json()
            if add(last) == 0:
                raise lg.Stop("next page added nothing")
        lg.check(); b.close()
    live = {}
    for tid, n in nodes.items():
        live[tid] = {"email": email_of(n.get("display_name")), "name": n.get("display_name_parsed"),
                     "her_last": ist(n.get("latest_received_on")), "her_last_id": n.get("latest_received_email_id"),
                     "our_last": ist(n.get("follow_up_email_date")),
                     "stage": ((n.get("relationshipStage") or {}).get("title") or ""), "tags": n.get("tags") or [],
                     "snippet": re.sub(r"\s+", " ", (n.get("snippet") or ""))[:220], "unread": n.get("unread")}
    return live


def _t(s):
    return dt.datetime.fromisoformat(s) if s else None


def compare(stamp, lv, others=None, tid=None):
    """-> (status, reason). status: current | changed.
    lv = this card's thread (live); others = [(tid, live)] for her OTHER threads under the same email."""
    why = []
    if lv.get("her_last") and (not stamp.get("her_last") or _t(lv["her_last"]) > _t(stamp["her_last"])):
        why.append(f"She wrote again {nice(lv['her_last'])}")
    elif (stamp.get("her_last_id") and lv.get("her_last_id") and lv["her_last_id"] != stamp["her_last_id"]
          # 16 Nov: Saral's inbox and thread view give the SAME email different IDs; same time = same email (not new)
          and not (lv.get("her_last") and stamp.get("her_last") and _t(lv["her_last"]) == _t(stamp["her_last"]))):
        why.append(f"She wrote again (new email; Saral time {nice(lv.get('her_last'))})")
    known_threads = stamp.get("threads") or {}
    for otid, ov in others or []:
        if otid == tid or not ov.get("her_last"):
            continue
        if otid not in known_threads:
            if known_threads:     # a thread that didn't exist when the draft was written
                why.append(f"She started another thread {nice(ov['her_last'])}")
        elif not known_threads[otid] or _t(ov["her_last"]) > _t(known_threads[otid]):
            why.append(f"She wrote in her other thread {nice(ov['her_last'])}")
    known = max([_t(x) for x in (stamp.get("our_last"), stamp.get("her_last")) if x] or [None], key=lambda x: x or dt.datetime.min.replace(tzinfo=IST))
    if lv.get("our_last") and (not known or _t(lv["our_last"]) > known):
        why.append(f"You replied {nice(lv['our_last'])}")
    return ("changed", "; ".join(why)) if why else ("current", "")


def scan(quick=False):
    prev = json.loads(LIVE.read_text(encoding="utf-8")) if LIVE.exists() else {}
    seen = None
    if quick and prev.get("checked_at"):
        top = scan_inbox(stop_before=max(x for x in (prev.get("checked_at"), prev.get("quick_checked_at")) if x))
        seen = set(top)
        live = dict(prev.get("threads") or {}); live.update(top)
    else:
        live = scan_inbox()
    checked = now_ist()
    LIVE.write_text(json.dumps({"checked_at": checked if seen is None else prev["checked_at"], "quick_checked_at": checked if seen is not None else None,
                                "threads": live}, indent=1, ensure_ascii=False), encoding="utf-8")
    by_email = {}
    for tid, v in live.items():
        by_email.setdefault(v["email"], []).append((tid, v))
    carded = set()
    out = {"checked_at": checked, "current": [], "changed": [], "missing": []}
    for d, f, r in open_cards():
        tid = tid_of(r)
        lv = live.get(tid) if tid else None
        if not lv and r.get("email"):
            c = by_email.get(r["email"].lower()) or []
            if c:
                tid, lv = max(c, key=lambda x: x[1]["her_last"] or "")
        if not lv:
            out["missing"].append(f"{d}/{r.get('handle')}")
            continue
        carded.add(tid)
        if seen is not None and tid not in seen:
            out["current" if r.get("stamp_status") != "changed" else "changed"].append(
                {"folder": d, "handle": r.get("handle"), "email": r.get("email") or lv["email"], "why": r.get("stamp_why", ""), "not_rechecked": True})
            continue
        mine = by_email.get(lv["email"]) or [(tid, lv)]
        if not r.get("stamp"):
            r["stamp"] = stamp_from_thread(r.get("email") or lv["email"], tid) or {
                "her_last": lv["her_last"], "our_last": lv["our_last"], "from": "first check (no saved read)", "set_at": checked}
        s = r["stamp"]
        # older stamps: start tracking her email ID and her other threads from this check (nothing to compare yet)
        if not s.get("her_last_id") and lv.get("her_last") == s.get("her_last"):
            s["her_last_id"] = lv.get("her_last_id")
        if "threads" not in s or (len(mine) > 1 and not s["threads"]):
            s["threads"] = {t2: v2.get("her_last") for t2, v2 in mine}
        carded.update(t2 for t2, _ in mine)   # her other threads are tracked by this card
        st, why = compare(s, lv, mine, tid)
        allt = sorted(mine, key=lambda x: max(y for y in (x[1].get("her_last"), x[1].get("our_last"), "") if y is not None), reverse=True)
        r["live"] = {"her_last": lv["her_last"], "our_last": lv["our_last"], "snippet": lv["snippet"], "checked_at": checked,
                     "all_threads": [{"thread_id": t2, "url": f"https://app.getsaral.com/dashboard/inbox?threadId={t2}",
                                      "her_last": v2.get("her_last"), "our_last": v2.get("our_last"), "this_card": t2 == tid}
                                     for t2, v2 in allt]}
        if r.get("posted_flag"):          # set by sheet_check (she posted): stays flagged until Claude turns it into an invite
            st, why = "changed", "; ".join(x for x in (why, "She posted (story/post on the sheet): invite due") if x)
        r["stamp_status"], r["stamp_why"] = st, why
        f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        out[st].append({"folder": d, "handle": r.get("handle"), "email": r.get("email") or lv["email"], "why": why})
    # threads where she wrote last and no open card exists (for "Check latest replies")
    # Cards archived on purpose WITHOUT a reply (Rejected / skipped / "no reply needed" / To review "No reply") only come
    # back if she writes AGAIN after the archive time (the user 15 Nov).
    no_reply_until = {}
    for d in FOLDERS:
        for f in (OS / d).glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            a = r.get("archived") or {}
            how = (a.get("how") or "").lower()
            if not a or not r.get("email") or not any(k in how for k in ("skip", "reject", "no reply")):
                continue
            try:
                at = dt.datetime.fromisoformat(str(a.get("at")).replace("Z", "+00:00"))
                at = at if at.tzinfo else at.replace(tzinfo=IST)
            except ValueError:
                continue
            e = r["email"].lower()
            if e not in no_reply_until or at > no_reply_until[e]["at"]:
                no_reply_until[e] = {"at": at, "how": a.get("how", ""), "handle": r.get("handle"),
                                     "name": r.get("first_name") or r.get("handle"), "file": f"{d}/{f.stem}"}
    # original Reply queue cards (cNNN, in reply-queue.html) are cards too: their threads are not "no card"
    try:
        html = (LEARN / "reply_queue" / "reply-queue.html").read_text(encoding="utf-8")
        arch = html.find('id="archlist"')
        for m in re.finditer(r'<article class="card[^"]*" id="c\d+"', html):
            if arch > 0 and m.start() > arch:
                continue
            seg = html[m.start(): html.find("</article>", m.start())]
            t = re.search(r"threadId=([0-9a-f]+)", seg)
            if t:
                carded.add(t.group(1))
                em = (live.get(t.group(1)) or {}).get("email")
                carded.update(t2 for t2, v2 in live.items() if em and v2.get("email") == em)
    except Exception:
        pass
    import csv
    try:
        with (OS.parents[1] / "data" / "creators.csv").open(encoding="utf-8") as fh:
            aff = {(r.get("email") or "").strip().lower() for r in csv.DictReader(fh) if (r.get("status") or "").startswith("affiliate")}
    except Exception:
        aff = set()
    new, archived_nr = [], []
    for tid, v in live.items():
        if tid in carded or not v["her_last"]:
            continue
        if v["our_last"] and v["our_last"] >= v["her_last"]:
            continue
        if any(t.lower() == "rejected" for t in v["tags"]):
            continue
        nr = no_reply_until.get((v.get("email") or "").lower())
        if nr and _t(v["her_last"]) <= nr["at"]:   # archived without reply, she hasn't written since: SHOW, don't draft
            archived_nr.append({"thread_id": tid, "email": v["email"], "stage": v["stage"], "her_last": v["her_last"],
                                "snippet": v["snippet"], "name": nr["name"], "handle": nr["handle"], "how": nr["how"],
                                "archived_at": nr["at"].strftime("%Y-%m-%dT%H:%M:%S%z"), "file": nr["file"]})
            continue
        new.append({"thread_id": tid, "email": v["email"], "stage": v["stage"], "her_last": v["her_last"], "snippet": v["snippet"],
                    # page tab: affiliates (creators.csv affiliate_*) go to the Affiliate tab whatever their Saral stage
                    "tab_stage": "active affiliate" if (v.get("email") or "").lower() in aff else (v["stage"] or "").lower()})
    new.sort(key=lambda x: x["her_last"], reverse=True)
    out["she_wrote_last_no_card"] = new
    out["threads_checked"] = len(seen) if seen is not None else len(live)
    out["archived_no_reply"] = sorted(archived_nr, key=lambda x: x["her_last"], reverse=True)   # the user 15 Nov: visible, never auto-drafted
    (LEARN / "reply_queue" / "stamp_result.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    if seen is not None:
        print(f"QUICK check (top {len(seen)} threads of the inbox)")
    print(f"checked {checked}: current {len(out['current'])}, changed {len(out['changed'])}, "
          f"no live thread {len(out['missing'])}, she-wrote-last without a card {len(new)}")
    for c in out["changed"]:
        print("  CHANGED", c["folder"], c["handle"], "|", c["why"])
    return out


def restamp(folder, handle):
    f = OS / folder / f"{handle}.json"
    r = json.loads(f.read_text(encoding="utf-8"))
    s = stamp_from_thread(r.get("email"), tid_of(r))
    if not s:
        sys.exit(f"no cached thread for {handle}")
    r["stamp"] = s
    r.pop("stamp_status", None); r.pop("stamp_why", None)
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print("restamped", folder, handle, s)


if __name__ == "__main__":
    if sys.argv[1:2] == ["scan"]:
        scan(quick="--quick" in sys.argv)
    elif sys.argv[1:2] == ["restamp"]:
        restamp(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
