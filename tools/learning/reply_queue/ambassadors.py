"""Ambassador list for the Reply Queue "Ambassadors" tab (the user 15 Nov).
Who: every creators.csv row with an affiliate_* status (dashboard link sent).
Thread link from the card JSONs or the cached live thread; 'ideas' = whether the Creative Ideas link went out
(archived sent_text or our messages in the cached live thread), or a card with it is waiting on the page."""
import csv, json, glob, os, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[3]


def _load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def build():
    rows = [r for r in csv.DictReader(open(ROOT / "data/creators.csv", encoding="utf-8")) if r["status"].startswith("affiliate")]
    cards = {}
    for d in ["invites", "recent_replies", "followups", "conv_replies", "to_review"]:
        for f in glob.glob(str(ROOT / f"tools/order_status/{d}/*.json")):
            j = _load(f)
            if j:
                for k in {(j.get("email") or "").strip().lower(), (j.get("creator_id") or "").strip()} - {""}:      # by creator ID or email, never by handle
                    cards.setdefault(k, []).append((d, os.path.basename(f), j))
    thr = {}
    for f in glob.glob(str(ROOT / "tools/learning/output/threads/*.json")):
        j = _load(f)
        if j and j.get("threads"):
            thr[j["email"].lower()] = j["threads"][-1]
    out = []
    for r in rows:
        e = r["email"].lower()
        cs = cards.get(e, []) + [c for c in cards.get(r["creator_id"], []) if c not in cards.get(e, [])]     # her cards: by email + by creator ID
        t = thr.get(e)
        url = next((c[2].get("thread_url") for c in cs if c[2].get("thread_url")), None) or (t or {}).get("thread_url")
        inv = next((c[2] for c in cs if c[0] == "invites"), None)
        invited = ((inv or {}).get("archived") or {}).get("at", "")[:10]
        ideas = "no"
        for d, fn, j in cs:
            a = j.get("archived") or {}
            if "Creative Ideas" in (a.get("sent_text") or "") or "glootideas" in (a.get("sent_text") or ""):
                ideas = "sent"
            elif "Creative Ideas" in (j.get("body") or "") and not a and ideas != "sent":
                ideas = "card waiting"
        if t:
            for m in t["messages"]:
                if m["ours"]:
                    low = m["text"].lower()
                    if ideas != "sent" and ("creative ideas" in low or "glootideas" in low):
                        ideas = "sent"
                    if not invited and "ambassador" in low and ("dashboard" in low or "login" in low):
                        invited = m["date"][:10]
        first = (inv or {}).get("first_name") or (r["name"].split() or [r["handle"]])[0]
        out.append(dict(id=r["creator_id"], name=r["name"] or first, first=first, handle=r["handle"], status=r["status"],
                        tier=r.get("tier", ""), invited=invited, ideas=ideas, thread=url or "",
                        profile=(inv or {}).get("saral_profile", "")))
    out.sort(key=lambda o: (o["invited"] or "9", o["name"].lower()))
    return out


if __name__ == "__main__":
    for o in build():
        print(o["id"], o["handle"], o["invited"], o["ideas"], bool(o["thread"]))
