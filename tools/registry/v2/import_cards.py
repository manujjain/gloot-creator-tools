"""v2 importer (the user 17 Nov): ONE permanent card per creator (C136 -> K136), built from the CURRENT system.

READ-ONLY on the current system. Reads:
  data/creators.csv, data/orders.csv, data/stories.csv, data/posts.csv
  tools/order_status/{invites,followups,recent_replies,conv_replies,to_review}/*.json   (current card files)
  tools/learning/reply_queue/live_stamps.json                                         (her Saral threads, live)
Writes ONLY under data/v2/:
  registry.json            creators + emails + cards (K-ids), validated before saving (atomic)
  cards/K###.json          one file per creator: current draft, earlier drafts, history, revisions, threads, status
  old_ids.json             every old page id (p-/f-/r-/v-/t- + handle) and old file -> its K card (history stays linked)
  import_report.md         what needs the user's eye (2+ open drafts, unmatched cards, rule breaks)

Re-runnable any time: every run rebuilds data/v2 from the current files (nothing in the current system changes, no ID is
ever renumbered: card_id is derived from creator_id, which never changes). Files only v2 owns later (e.g. decisions.json)
are never touched by this script.

  python tools/registry/v2/import_cards.py            build / refresh data/v2
  python tools/registry/v2/import_cards.py --check    validate data/v2 only
"""
import csv
import datetime as dt
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
OUT = DATA / "v2"
CARDS = OUT / "cards"
OS_DIR = ROOT / "tools" / "order_status"
FOLDERS = {"invites": ("p", "invite"), "followups": ("f", "follow_up"), "recent_replies": ("r", "reply"),
           "conv_replies": ("v", "reply"), "to_review": ("t", "reply")}
LIVE = ROOT / "tools" / "learning" / "reply_queue" / "live_stamps.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CID_RX, KID_RX = re.compile(r"^C(\d{3,})$"), re.compile(r"^K(\d{3,})$")
PHONE_RX = re.compile(r"(\+?27|0)[\s-]?\d{2}[\s-]?\d{3}[\s-]?\d{4}")


def now():
    return dt.datetime.now(IST).replace(microsecond=0).isoformat()


def sanitize(h):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", h or "")


def card_id(cid):
    return "K" + CID_RX.match(cid).group(1)


def read_csv(name):
    p = DATA / name
    return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []


def t(s):
    """parse a time (IST if no zone) -> aware datetime, or None"""
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=IST)
    except ValueError:
        return None


def draft_time(r, f):
    """when this card's current draft was written: revisions > draft_id date > file time"""
    times = [t(x.get("at")) for x in r.get("revisions") or [] if isinstance(x, dict)]
    times = [x for x in times if x]
    if times:
        return max(times)
    if t(r.get("drafted_at")):                     # new drafts carry their exact time
        return t(r.get("drafted_at"))
    # older drafts: the file's CREATION time (exact to the second; the draft_id only has the day, which made
    # same-day drafts tie - the 16 Nov follow-up vs invite mix-up). Restamps/edits don't change creation time.
    return dt.datetime.fromtimestamp(f.stat().st_ctime, IST)


def ensure_ids():
    """Every email that has a Saral thread gets a Creator ID (the user 17 Nov: nobody who writes to us is missed).
    IDs are created ONLY by tools/registry/creators_lib.get_creator_id (the one ID authority, writes data/creators.csv)."""
    try:
        live = json.loads(LIVE.read_text(encoding="utf-8")).get("threads") or {}
    except Exception:
        return []
    known = {(r.get("email") or "").strip().lower() for r in read_csv("creators.csv")}
    new = []
    sys.path.insert(0, str(ROOT / "tools" / "registry"))
    import creators_lib as cl
    for v in live.values():
        em = (v.get("email") or "").strip().lower()
        if em and "@" in em and em not in known:
            cid = cl.get_creator_id(em, name=v.get("name") or "", source="v2 import: wrote in Saral, no creator yet")
            known.add(em)
            if cid:
                new.append(f"{cid} {em}")
    if new:
        cl.propagate()
    return new


def build():
    added = ensure_ids()
    creators = read_csv("creators.csv")
    orders = {r["creator_id"]: r for r in read_csv("orders.csv")}
    report = {"new_ids": added, "no_creator": [], "two_open": [], "email_clash": [], "handle_clash": [], "bad_json": [], "profile_clash": []}

    # ---------------- registry: creators, emails, cards ----------------
    reg = {"schema_version": 1, "built_at": now(), "source": "data/creators.csv + current card files", "creators": {}, "emails": {}, "cards": {}}
    by_email = {}
    for r in creators:
        cid = (r.get("creator_id") or "").strip()
        if not CID_RX.match(cid):
            continue
        handle = (r.get("handle") or "").strip().lower().lstrip("@") or None
        prof = (r.get("saral_profile") or "").strip()
        reg["creators"][cid] = {"name": (r.get("name") or "").strip(), "platform": r.get("platform") or "instagram",
                                "instagram_handle": handle, "previous_handles": [],
                                "saral_profile_urls": [prof] if prof else [], "status": "active", "merged_into": None,
                                "csv_status": r.get("status") or "", "tier": r.get("tier") or None}
        notes = r.get("notes") or ""
        for old in re.findall(r"handle @([\w.]+) -> @", notes):           # earlier handle corrections kept in notes
            if old.lower() != handle:
                reg["creators"][cid]["previous_handles"].append(old.lower())
        em = (r.get("email") or "").strip().lower()
        if em:
            if em in reg["emails"]:
                report["email_clash"].append(f"{em}: {reg['emails'][em]['creator_id']} and {cid}")
            else:
                reg["emails"][em] = {"creator_id": cid, "is_primary": True}
                by_email[em] = cid
        reg["cards"][card_id(cid)] = {"creator_id": cid, "status": "active", "merged_into": None}

    # ---------------- current card files -> per creator ----------------
    per = {}            # cid -> list of (folder, file, r, kind, oldid, time)
    old_ids = {}
    for folder, (pre, purpose) in FOLDERS.items():
        for f in sorted((OS_DIR / folder).glob("*.json")):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except Exception as ex:
                report["bad_json"].append(f"{folder}/{f.name}: {ex}")
                continue
            if not isinstance(r, dict):
                continue
            cid = (r.get("creator_id") or "").strip() or by_email.get((r.get("email") or "").strip().lower(), "")
            if cid not in reg["creators"]:
                report["no_creator"].append(f"{folder}/{f.name} (creator_id {r.get('creator_id')!r}, email {r.get('email')!r})")
                continue
            oid = f"{pre}-{sanitize(r.get('handle'))}"
            old_ids.setdefault(oid, []).append(card_id(cid))
            old_ids[f"{folder}/{f.stem}"] = [card_id(cid)]
            per.setdefault(cid, []).append((folder, f, r, purpose, oid, draft_time(r, f)))

    # ---------------- live threads (Saral) by email ----------------
    live_by_email = {}
    try:
        for tid, v in (json.loads(LIVE.read_text(encoding="utf-8")).get("threads") or {}).items():
            em = (v.get("email") or "").strip().lower()
            if em:
                live_by_email.setdefault(em, {})[tid] = {"email": em, "her_last": v.get("her_last"), "our_last": v.get("our_last"),
                                                         "saral_stage": (v.get("stage") or "").lower(), "saral_tags": v.get("tags") or [],
                                                         "snippet": (v.get("snippet") or "")[:200]}
    except Exception:
        pass

    # ---------------- posted (a Gloot story or feed post, by creator_id) ----------------
    posted = {}
    for r in read_csv("stories.csv"):
        if r.get("decision") == "gloot" and not (r.get("reshare") or "").strip():
            posted[r.get("creator_id")] = True
    for r in read_csv("posts.csv"):
        if r.get("decision") == "gloot":
            posted[r.get("creator_id")] = True

    # ---------------- write one card per creator ----------------
    CARDS.mkdir(parents=True, exist_ok=True)
    tmp_cards = {}
    for cid, c in reg["creators"].items():
        kid = card_id(cid)
        ems = [e for e, v in reg["emails"].items() if v["creator_id"] == cid]
        threads = {}
        for e in ems:
            threads.update(live_by_email.get(e, {}))
        items = sorted(per.get(cid, []), key=lambda x: x[5])
        open_ = [x for x in items if not x[2].get("archived")]
        closed = [x for x in items if x[2].get("archived")]
        card = {"schema_version": 1, "card_id": kid, "creator_id": cid, "threads": threads, "draft": None,
                "earlier_open_drafts": [], "history": [], "revisions": [], "sources": [f"{x[0]}/{x[1].name}" for x in items],
                "imported_at": now()}
        def as_draft(x):
            folder, f, r, purpose, oid, tm = x
            return {"draft_id": r.get("draft_id") or "", "purpose": purpose, "source": f"{folder}/{f.name}", "old_page_id": oid,
                    "written_at": tm.isoformat(), "A": r.get("body") or "", "B": r.get("body_b") or None, "C": r.get("body_c") or None,
                    "labels": {k: r.get(f"{k.lower()}_label") for k in "ABC" if r.get(f"{k.lower()}_label")},
                    "checks": r.get("checks") or [], "thread_url": r.get("thread_url") or "",
                    "stamp": r.get("stamp"), "stamp_status": r.get("stamp_status") or "", "stamp_why": r.get("stamp_why") or "",
                    "last_msg": r.get("last_msg") or ""}
        if open_:
            card["draft"] = as_draft(open_[-1])                      # newest open draft is the current one
            card["earlier_open_drafts"] = [as_draft(x) for x in open_[:-1]]
            if len(open_) > 1:
                report["two_open"].append(f"{kid} {c['name']}: current = {open_[-1][0]}/{open_[-1][1].name}; earlier = "
                                          + ", ".join(f"{x[0]}/{x[1].name}" for x in open_[:-1]))
        for x in closed:
            folder, f, r, purpose, oid, tm = x
            a = r.get("archived")
            a = a if isinstance(a, dict) else {"how": str(a)}
            card["history"].append({"draft_id": r.get("draft_id") or "", "purpose": purpose, "source": f"{folder}/{f.name}",
                                    "old_page_id": oid, "how": a.get("how") or "", "at": a.get("at") or "",
                                    "sent_text": a.get("sent_text") or "", "page_text": a.get("logged_text") or ""})
        for x in items:
            for rv in x[2].get("revisions") or []:
                if isinstance(rv, dict):
                    card["revisions"].append({**rv, "source": f"{x[0]}/{x[1].name}"})
        for i, h in enumerate(card["history"]):
            if re.fullmatch(r"\d{4}-\d\d-\d\d", str(h.get("at") or "")):
                h["at"], h["time_unknown"] = h["at"] + "T00:00:00+05:30", True      # old entries kept only the day
            elif t(h.get("at")):
                h["at"] = t(h["at"]).isoformat()
            h["_n"] = i
        card["history"].sort(key=lambda h: (t(h.get("at")) or dt.datetime.min.replace(tzinfo=IST), h["_n"]))
        for h in card["history"]:
            h.pop("_n", None)
        card["revisions"].sort(key=lambda h: str(h.get("at") or ""))
        st, why = status_of(card, posted.get(cid, False), reg["creators"][cid]["csv_status"])
        card["status"], card["status_why"] = st, why
        o = orders.get(cid) or {}
        card["order"] = {k: o.get(k, "") for k in ("order_status", "products", "delivered_at", "last_updated")} if o else None
        tmp_cards[kid] = card

    # ---------------- validate (integrity rules) ----------------
    problems = validate(reg, tmp_cards, report)
    if problems:
        print("NOT SAVED - integrity rules failed:")
        for p in problems[:30]:
            print("  -", p)
        sys.exit(1)

    # ---------------- save (atomic per file) ----------------
    for kid, card in tmp_cards.items():
        save(CARDS / f"{kid}.json", card)
    for f in CARDS.glob("K*.json"):                     # a card file whose creator no longer exists is never deleted: flag it
        if f.stem not in tmp_cards:
            report.setdefault("orphan_card_files", []).append(f.name)
    save(OUT / "registry.json", reg)
    save(OUT / "old_ids.json", old_ids)
    write_report(reg, tmp_cards, report)
    n_draft = sum(1 for c in tmp_cards.values() if c["draft"])
    sts = {}
    for c in tmp_cards.values():
        sts[c["status"]] = sts.get(c["status"], 0) + 1
    print(f"OK creators {len(reg['creators'])} | cards {len(tmp_cards)} | with an open draft {n_draft} | "
          f"2+ open drafts {len(report['two_open'])} | status {sts} | unmatched card files {len(report['no_creator'])}")


def status_of(card, posted, csv_status):
    """ONE status from facts only (the user 17 Nov root fix):
    Saral thread times (who wrote last), our sent history, the draft's exact time, posted + invite sent.
    -> (to_write | ready | needs_rewrite | sent | no_reply | none, why)"""
    th = [v for v in card["threads"].values() if not any(str(x).lower() == "rejected" for x in v.get("saral_tags") or [])]
    rejected_only = bool(card["threads"]) and not th
    her = max([t(v["her_last"]) for v in th if t(v.get("her_last"))] or [None], key=lambda x: x or dt.datetime.min.replace(tzinfo=IST))
    ours = max([t(v["our_last"]) for v in card["threads"].values() if t(v.get("our_last"))] or [None], key=lambda x: x or dt.datetime.min.replace(tzinfo=IST))
    hist = card["history"]
    sent_at = max([t(h["at"]) for h in hist if t(h.get("at")) and "no reply" not in h["how"].lower()] or [None], key=lambda x: x or dt.datetime.min.replace(tzinfo=IST))
    noreply_at = max([t(h["at"]) for h in hist if t(h.get("at")) and any(k in h["how"].lower() for k in ("no reply", "skip", "reject"))] or [None], key=lambda x: x or dt.datetime.min.replace(tzinfo=IST))
    last_ours = max([x for x in (ours, sent_at) if x] or [None], key=lambda x: x or dt.datetime.min.replace(tzinfo=IST))
    she_waits = bool(her and (not last_ours or her > last_ours) and not (noreply_at and noreply_at >= her))
    invited = any(h.get("purpose") == "invite" for h in hist) or csv_status.startswith("affiliate")
    invite_due = posted and not invited
    d = card["draft"]
    if d:
        w = t(d["written_at"])
        base = t(((d.get("stamp") or {}).get("her_last"))) or w
        if last_ours and her and last_ours > her and last_ours > w:
            return "sent", "you replied in Saral after this draft was written"
        if last_ours and not her and last_ours > w:
            return "sent", "you emailed her after this draft was written"
        if her and base and her > base:
            return "needs_rewrite", "she wrote again after this draft"
        if invite_due and d["purpose"] != "invite":
            return "needs_rewrite", "she posted: invite due"
        return "ready", ""
    if rejected_only:
        return "no_reply", "Rejected tag in Saral"
    if she_waits:
        return "to_write", "she wrote last and nothing is drafted"
    if invite_due:
        return "to_write", "she posted: invite due"
    if noreply_at and (not sent_at or noreply_at >= sent_at):
        return "no_reply", ""
    if hist or last_ours:
        return "sent", ""
    return "none", ""


def validate(reg, cards, report):
    """hard rules -> list of problems (nothing is saved if any). Soft findings go to the report."""
    bad = []
    for cid in reg["creators"]:
        if not CID_RX.match(cid):
            bad.append(f"bad creator_id {cid}")
    for kid, v in reg["cards"].items():
        if not KID_RX.match(kid) or card_id(v["creator_id"]) != kid:
            bad.append(f"card id {kid} doesn't match creator {v['creator_id']}")
        if kid not in cards:
            bad.append(f"registry card {kid} has no card")
    if len({v["creator_id"] for v in reg["cards"].values()}) != len(reg["cards"]):
        bad.append("a creator has more than one card")
    for e, v in reg["emails"].items():
        if v["creator_id"] not in reg["creators"]:
            bad.append(f"email {e} points to unknown creator")
    for kid, c in cards.items():
        for k in ("A", "B", "C"):
            txt = (c["draft"] or {}).get(k) or ""
            if "magic_token=" in txt:
                bad.append(f"{kid} draft {k} contains a magic link token")
    # soft: handles shared, profile ids shared, thread in two cards, personal data in names
    seen = {}
    for cid, c in reg["creators"].items():
        h = c["instagram_handle"]
        if h:
            if h in seen:
                report["handle_clash"].append(f"@{h}: {seen[h]} and {cid}")
            seen[h] = cid
        if PHONE_RX.search(c["name"] or ""):
            report.setdefault("personal_data", []).append(cid)
    pids = {}
    for cid, c in reg["creators"].items():
        for u in c["saral_profile_urls"]:
            m = re.search(r"/profile/[a-f0-9]{24}/([a-f0-9]{24})", u)
            if m:
                if m.group(1) in pids and pids[m.group(1)] != cid:
                    report["profile_clash"].append(f"profile {m.group(1)}: {pids[m.group(1)]} and {cid}")
                pids[m.group(1)] = cid
    tids = {}
    for kid, c in cards.items():
        for tid in c["threads"]:
            if tid in tids:
                report.setdefault("thread_clash", []).append(f"thread {tid}: {tids[tid]} and {kid}")
            tids[tid] = kid
    return bad


def save(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def write_report(reg, cards, rep):
    L = [f"# v2 import report ({now()})", "",
         f"- Creators: {len(reg['creators'])} · cards: {len(cards)} (one per creator, K = creator number, permanent)",
         f"- Cards with an open draft: {sum(1 for c in cards.values() if c['draft'])}", ""]
    titles = {"new_ids": "New Creator IDs (wrote in Saral, had no ID)", "two_open": "Creators with 2+ open drafts (newest is the current draft; the others are kept as 'earlier open drafts')",
              "no_creator": "Card files that match no creator (not imported)", "email_clash": "Email used by two creators",
              "handle_clash": "Instagram handle used by two creators", "profile_clash": "Saral profile used by two creators",
              "thread_clash": "Saral thread found under two cards", "personal_data": "Phone-number-like text in a name",
              "bad_json": "Unreadable card files", "orphan_card_files": "v2 card files with no creator (kept, not deleted)"}
    for k, title in titles.items():
        v = rep.get(k) or []
        L.append(f"## {title}: {len(v)}")
        L += [f"- {x}" for x in v[:200]] or ["- none"]
        L.append("")
    (OUT / "import_report.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    if "--check" in sys.argv:
        reg = json.loads((OUT / "registry.json").read_text(encoding="utf-8"))
        cards = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in CARDS.glob("K*.json")}
        rep = {}
        p = validate(reg, cards, rep)
        print("OK" if not p else "PROBLEMS:\n  " + "\n  ".join(p), "| soft:", {k: len(v) for k, v in rep.items()})
    else:
        build()
