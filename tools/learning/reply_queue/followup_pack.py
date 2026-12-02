"""FOLLOW-UP PACK for the background worker (the user 27 Nov 2026: follow-ups through the worker, not the main chat).
Used by draft_worker.py `followup`. Two steps, both from LOCAL files only (the worker has just read her thread live):

  build(emails, out_dir)            -> followup_pack.json + followup_brief.md (everything the one-shot agent needs)
  cards(pack, answer_file, ...)     -> tools/order_status/followups/<handle>.json  (or a scratch folder for a dry run)

Who gets a follow-up brief (else she is listed under "skipped" with the reason):
  in creators.csv, order Delivered with a delivery time, NO counted Gloot story/post, we wrote last (if she wrote last
  it is a reply, not a follow-up), not a colleague stage (draft_pack.EARLY), no open follow-up card already.
The brief carries: her facts (products from data/orders.csv, days since delivery, follow-up number = follow-ups done
+ 1, counted exactly like the filter bar: local_app/filters_data.py), her FULL HISTORY from draft_pack.py --history
(ALREADY TOLD HER / TERMS AND PROMISES / HISTORY), the approved "Onboarded: three versions" section of
knowledge/templates/delivered-followup.md, the model card tools/order_status/followups/grendelalvarado.json and the
product facts for HER products (knowledge/research/product-brief.json, product-visual-id.md, knowledge/reference/
<product>/wording-patterns.md, and tips that were already SENT in earlier follow-ups for the same products).

Card = same keys as the model card. personal_options / personal_source stay EMPTY (a later "Add personal lines" button
fills them). Greeting = the name she signs her emails with when her thread shows one that fits her name ("Ash" for
Ashleigh), else her creators.csv first name. An earlier card at followups/<handle>.json (closed = archived) is never
lost: a real run MOVES it to followups/_archive/<handle>__<its day>.json and the new card (followups/<handle>.json)
names it in "previous_card" (how C347 was done by hand on 27 Nov). A dry run moves nothing: it only says what it would
move. An OPEN card at that name is never touched (she is skipped). Follow-ups done also counts the sent cards in _archive.
Never sends anything, never writes Saral, the online sheet or data/*.csv.
"""
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "tools" / "learning" / "output"
FU_DIR = ROOT / "tools" / "order_status" / "followups"
MODEL = FU_DIR / "grendelalvarado.json"
TEMPLATE = ROOT / "knowledge" / "templates" / "delivered-followup.md"
TEMPLATE_HEAD = "## Onboarded: three versions"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
for _p in (HERE, HERE / "local_app", ROOT / "tools" / "registry"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

# never in a follow-up (template: no posting / sharing / tagging line, no ambassador invite) + R-14 phrasing + R-11
BANNED = re.compile(r"\b(tag(?:s|ged|ging)?|post(?:s|ed|ing)?(?!-)|shar(?:e|es|ed|ing)|ambassador\w*|affiliate\w*|commission\w*|discount code)\b", re.I)
R14 = re.compile(r"had a chance|got a chance|hope your|hope you(?:'re| are) enjoying|hope (?:the|it) (?:has|have) arrived", re.I)
USE_WORDS = re.compile(r"\b(take|mix|serving|scoop|sachet|how to|bedtime|per day|a day|daily|shake|water bottle|stir)\b", re.I)


def one_line(t, n):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def key_phrases(products):
    """'Gloot Mood Gummies, Loaded Water Gym Stack' -> ['mood gummies', 'loaded water'] (first two words, without 'Gloot')."""
    out = []
    for p in re.split(r",|\band\b", products or ""):
        w = [x for x in re.findall(r"[A-Za-z0-9&#']+", p) if x.lower() != "gloot"]
        if w:
            k = " ".join(w[:2]).lower()
            if k not in out:
                out.append(k)
    return out


def product_facts(products):
    """Text block: what our knowledge files say about HER products. Only existing knowledge; nothing is made up here."""
    keys, plow, parts = key_phrases(products), (products or "").lower(), []
    try:
        pb = json.loads((ROOT / "knowledge" / "research" / "product-brief.json").read_text(encoding="utf-8"))
        for name, sec in pb.items():
            if name.startswith("_") or not isinstance(sec, dict):
                continue
            if all(w in plow for w in name.split("_")):
                for k in ("1_what_it_is", "3_benefits_positioning", "9_marketing_do_nots"):
                    if sec.get(k):
                        parts.append(f"[product-brief.json {name} {k}] " + one_line(json.dumps(sec[k], ensure_ascii=False), 1800))
        found = []

        def walk(x):
            if isinstance(x, dict):
                nm = x.get("name")
                if isinstance(nm, str) and any(k in nm.lower() for k in keys):
                    found.append(one_line(json.dumps(x, ensure_ascii=False), 400))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(pb)
        for f in dict.fromkeys(found):
            parts.append("[product-brief.json related product] " + f)
    except Exception as e:
        parts.append(f"(product-brief.json not readable: {e})")
    try:
        md = (ROOT / "knowledge" / "research" / "product-visual-id.md").read_text(encoding="utf-8")
        for sec in re.split(r"\n(?=## )", md):
            head = sec.splitlines()[0].lower() if sec.strip() else ""
            if any(k in head for k in keys):
                use = [l.strip() for l in sec.splitlines()[1:] if USE_WORDS.search(l)]
                if use:
                    parts.append(f"[product-visual-id.md {sec.splitlines()[0].strip('# ')}] " + one_line(" ".join(use), 900))
    except Exception:
        pass
    ref = ROOT / "knowledge" / "reference"
    for d in sorted(ref.iterdir()) if ref.exists() else []:
        if d.is_dir() and d.name.replace("-", " ") in plow and (d / "wording-patterns.md").exists():
            parts.append(f"[knowledge/reference/{d.name}/wording-patterns.md, how creators really use it] "
                         + one_line((d / "wording-patterns.md").read_text(encoding="utf-8"), 2200))
    tips = []                                        # tips the user already SENT in follow-ups for the same products = approved wording
    for f in sorted(FU_DIR.glob("*.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        a = r.get("archived") if isinstance(r, dict) else None
        if not (isinstance(a, dict) and str(a.get("how") or "").startswith("Sent") and a.get("sent_text")):
            continue
        if not any(k in (r.get("products") or "").lower() for k in keys):
            continue
        for para in a["sent_text"].split("\n\n"):
            if re.search(r"\btip\b", para, re.I) and not BANNED.search(para) and para.strip() not in tips:   # no tagging tips
                tips.append(para.strip())
    for t in tips[:6]:
        parts.append("[tip already sent in an earlier follow-up, approved wording] " + one_line(t, 400))
    return "\n".join("- " + x for x in parts) if parts else "- (nothing in the knowledge files about these products: write B and C WITHOUT a tip and say so in checks)"


def template_section():
    t = TEMPLATE.read_text(encoding="utf-8")
    i = t.find(TEMPLATE_HEAD)
    if i < 0:
        raise RuntimeError(f"'{TEMPLATE_HEAD}' not found in {TEMPLATE.name}")
    j = t.find("\n## ", i + 5)
    return t[i:j if j > 0 else len(t)].strip()


def _msgs(email):
    f = OUT / "threads" / f"{email}.json"
    if not f.exists():
        return None, []
    th = json.loads(f.read_text(encoding="utf-8")).get("threads") or []
    msgs = sorted((m for t in th for m in t.get("messages", [])), key=lambda m: m.get("date") or "")
    return th, msgs


def _d(s):
    try:
        return dt.datetime.fromisoformat((s or "").replace("Z", "+00:00")).astimezone(IST).strftime("%d %b").lstrip("0")
    except ValueError:
        return "?"


SIGNOFF = re.compile(r"^\s*(best|best wishes|warm regards|kind regards|kindest regards|regards|thanks|thanks again|thank you|"
                     r"many thanks|lots of love|love|cheers|xx+|x)\s*[,!.]*\s*(?P<n>[A-Z][A-Za-z'’-]{1,20})?\W*$", re.I)
NAME_LINE = re.compile(r"^\s*(?P<n>[A-Z][A-Za-z'’-]{1,20})\s*[.!,]?\s*(?:x+|[^\w\s]{0,6})\s*$")
NOT_HER = {"gigi", "roxy", "gloot", "team", "best", "thanks", "love", "regards", "cheers", "sent"}


def signed_name(msgs):
    """The first name she signs her emails with ('Best,\nAsh.' -> 'Ash'), newest first; '' when none is clear.
    Only her own text above any quoted reply ('On ... wrote:' / '>' lines) is read."""
    for m in reversed(msgs):
        if m.get("ours"):
            continue
        t = re.split(r"\n\s*On [^\n]{5,200}wrote:|\n\s*-----Original|\n\s*From: ", m.get("text") or "")[0]
        ls = [l.strip() for l in t.split("\n") if l.strip() and not l.strip().startswith(">")][-6:]
        for i, l in enumerate(ls):
            mm = SIGNOFF.match(l)
            if not mm:
                continue
            n = mm.group("n") or ""
            if not n and i + 1 < len(ls):
                m2 = NAME_LINE.match(ls[i + 1])
                n = m2.group("n") if m2 else ""
            if n and n.lower() not in NOT_HER:
                return n
    return ""


def greeting_name(first, signed):
    """(name for 'Hi <name>,', check line or ''). Her signed name wins when it is her name or a short form of it."""
    if not signed or signed.lower() == (first or "").lower():
        return first or signed, ""
    if not first:
        return signed, f"Greeting uses '{signed}', the name she signs with (no name in creators.csv)."
    a, b = signed.lower(), first.lower()
    if b.startswith(a[:3]) or a.startswith(b[:3]):
        return signed, f"Greeting uses '{signed}', the name she signs her emails with (creators.csv: {first})."
    return first, f"She signs her emails as '{signed}', creators.csv says '{first}': the greeting uses '{first}'. Check which she prefers."


def card_day(card, f):
    """The day an earlier card belongs to (drafted_at, else archived.at, else file time) -> '24nov'."""
    arch = card.get("archived") if isinstance(card.get("archived"), dict) else {}
    for v in (card.get("drafted_at"), arch.get("at")):
        try:
            return dt.date.fromisoformat(str(v or "")[:10]).strftime("%d%b").lower().lstrip("0")
        except ValueError:
            continue
    return dt.datetime.fromtimestamp(f.stat().st_mtime).strftime("%d%b").lower().lstrip("0")


def archive_name(handle, old, f):
    """followups/_archive/<handle>__<day>.json, never an existing name."""
    base, k = f"{handle}__{card_day(old, f)}", 1
    while (FU_DIR / "_archive" / f"{base}{'' if k == 1 else '_' + str(k)}.json").exists():
        k += 1
    return FU_DIR / "_archive" / f"{base}{'' if k == 1 else '_' + str(k)}.json"


def archived_sent(cid):
    """Her follow-up cards in followups/_archive closed as sent (filters_data.read_cards counts only followups/*.json)."""
    import filters_data as fd
    n = 0
    for f in (FU_DIR / "_archive").glob("*.json") if (FU_DIR / "_archive").exists() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        a = r.get("archived") if isinstance(r, dict) else None
        if isinstance(a, dict) and r.get("creator_id") == cid and fd.SENT_HOW.match(a.get("how") or ""):
            n += 1
    return n


def build(emails, out_dir=OUT):
    import creators_lib as cl
    import draft_pack as dp                          # only its constants are read; its --history output is taken as it prints it
    import filters_data as fd                        # the filter bar's own counting: days since delivery, follow-ups done
    data = cl.load_all()
    by_email = {(r.get("email") or "").strip().lower(): cid for cid, r in data["creators"].items() if (r.get("email") or "").strip()}
    open_cards, fu_sent, _ = fd.read_cards(data["creators"])
    now = dt.datetime.now(fd.SAST)
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    pack, skipped = [], []
    for em in dict.fromkeys(e.strip().lower() for e in emails):
        cid = by_email.get(em)
        if not cid:
            skipped.append(f"{em}: not in creators.csv (add her row first)"); continue
        c, raw = cl.creator(cid, data), data["creators"][cid]
        th, msgs = _msgs(em)
        if not th or not msgs:
            skipped.append(f"{em}: no thread file (read it first)"); continue
        stage = (th[-1].get("stage") or "").lower()
        if stage in dp.EARLY:
            skipped.append(f"{em}: Saral stage {stage} (colleague handles it)"); continue
        o = c.get("order") or {}
        days = fd.days_since(o.get("delivered_at"), raw.get("delivered_date") if o.get("order_status") == "Delivered" else "", now) if o else None
        if o.get("order_status") != "Delivered" or days is None:
            skipped.append(f"{em}: order is '{o.get('order_status') or 'no order'}', not Delivered: no follow-up"); continue
        if c["stories"]["gloot"] or c["posts"]["gloot"]:
            skipped.append(f"{em}: she has posted ({c['stories']['gloot']} stories, {c['posts']['gloot']} posts): no follow-up"); continue
        if not msgs[-1].get("ours"):
            skipped.append(f"{em}: she wrote last ({_d(msgs[-1].get('date'))}): that needs a reply, not a follow-up"); continue
        if any(x["folder"] == "followups" for x in open_cards.get(cid, [])):
            skipped.append(f"{em}: an open follow-up card already exists"); continue
        r = subprocess.run([sys.executable, str(HERE / "draft_pack.py"), "--history", em], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", cwd=str(ROOT), creationflags=NOWIN, timeout=120)
        hist = (r.stdout or "").strip()
        if r.returncode != 0 or "HISTORY" not in hist:
            skipped.append(f"{em}: history not built ({(r.stderr or r.stdout or '').strip()[-120:]})"); continue
        done = max(fd.followups_logged(c.get("stored_status"), c.get("notes")), fu_sent.get(cid, 0) + archived_sent(cid))
        ours = [m for m in msgs if m.get("ours")]
        hers = [m for m in msgs if not m.get("ours")]
        handle = c.get("handle") or em.split("@")[0]
        prev, prev_to = FU_DIR / f"{handle}.json", None
        if prev.exists():                            # an earlier card under her name: closed -> archived by cards(); open -> leave it
            try:
                old = json.loads(prev.read_text(encoding="utf-8"))
            except Exception:
                skipped.append(f"{em}: followups/{prev.name} is not readable: not touched"); continue
            if not old.get("archived"):
                skipped.append(f"{em}: followups/{prev.name} is an open card (creator {old.get('creator_id') or '?'}): not touched"); continue
            prev_to = archive_name(handle, old, prev)
        first = (c.get("name") or "").split()[0] if (c.get("name") or "").strip() else ""
        greet, greet_check = greeting_name(first, signed_name(hers))
        if not greet:
            skipped.append(f"{em}: no first name in creators.csv and none in her emails"); continue
        pack.append({
            "creator_id": cid, "email": em, "handle": handle, "first_name": first or greet, "greet": greet, "greet_check": greet_check,
            "previous": prev.name if prev_to else "", "previous_to": prev_to.relative_to(FU_DIR).as_posix() if prev_to else "",
            "products": str(o.get("products") or ""), "delivered_at": o.get("delivered_at", ""), "days": days,
            "followup_n": done + 1, "status": c.get("stored_status") or "", "thread_url": th[-1].get("thread_url") or "",
            "saral_profile": c.get("saral_profile") or "", "product_line": c.get("product_line") or "",
            "last_msg": f"Us, {_d(ours[-1].get('date'))}: {one_line(ours[-1].get('text'), 160)} " +
                        (f"Her last ({_d(hers[-1].get('date'))}): {one_line(hers[-1].get('text'), 160)}" if hers else "She has not written."),
            "ideas_link_sent": bool(re.search(r"ALREADY TOLD HER:.*ideas", hist, re.I | re.S) and not re.search(r"ALREADY TOLD HER: nothing found", hist)),
            "history": hist, "facts": product_facts(str(o.get("products") or ""))})
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "followup_pack.json").write_text(json.dumps({"creators": pack, "skipped": skipped}, indent=1, ensure_ascii=False), encoding="utf-8")
    L = ["# FOLLOW-UP BRIEF (delivered, no post yet). One card per creator below.", "",
         "## The approved format (knowledge/templates/delivered-followup.md)", template_section(), "",
         "## The model card the user approved (tools/order_status/followups/grendelalvarado.json): copy its shape, not its words",
         "(It was written before R-14: where its words differ from the format above or style-rules.md, the format and the rules win,"
         " e.g. never 'Have you had a chance', never 'Hope your ... arrived'.)",
         "A:\n" + model.get("body", ""), "", "B:\n" + model.get("body_b", ""), "", "C:\n" + model.get("body_c", ""), ""]
    for p in pack:
        L += [f"## CREATOR {p['creator_id']} | greeting: Hi {p['greet']}, | follow-up number {p['followup_n']}"
              + (" (she already got an earlier check-in, see her history: keep this one shorter, do NOT repeat its wording or its tip)" if p["followup_n"] > 1 else ""),
              f"Her products (name them exactly like this, R-05): {p['products']}",
              f"Delivered: {p['delivered_at']} ({p['days']} days ago). Our status: {p['status']}.",
              "", "### Her full history (never repeat ALREADY TOLD items; never contradict TERMS AND PROMISES)", p["history"],
              "", "### Product facts for HER products (the ONLY source for the tip; no new claims, no health claims)", p["facts"], ""]
    (out_dir / "followup_brief.md").write_text("\n".join(L), encoding="utf-8")
    return {"creators": pack, "skipped": skipped}


PROMPT = (
    "ONE-SHOT FOLLOW-UP DRAFTING (background worker for the user's local app). Read ONLY these two files, nothing else:\n"
    "1. knowledge/style/style-rules.md\n2. {brief}\n"
    "Then write the follow-up for EVERY creator in the brief with ONE Write to {answer} (no other files).\n"
    "FORMAT: JSON array [{{\"creator_id\": \"C123\", \"body\": \"...\", \"body_b\": \"...\", \"body_c\": \"...\", "
    "\"tip_source\": \"which product fact the tip comes from, one line\", \"checks\": [\"...\"]}}]\n"
    "- body / body_b / body_c = versions A / B / C of 'Onboarded: three versions' in the brief: the COMPLETE email, "
    "starting 'Hi <the greeting name given in the brief>,' and ending 'Best,\\nGigi', ready to send as is. Same shape as the model card.\n"
    "- checks = ONLY what the user must decide or know before sending (open promises, unanswered questions, conflicts); do "
    "not list what you did right.\n"
    "- Name her products exactly as given. The tip (B and C only) must come from the product facts in the brief and "
    "be about one of HER products; if the facts give nothing usable, write B and C without a tip and say so in checks.\n"
    "- Follow-up number 2 or more: she already got a check-in. Keep it shorter, use different wording and a different "
    "tip than the earlier one in her history.\n"
    "- NO personal line (the page adds it). NO posting / sharing / tagging line, NO ambassador or commission mention, "
    "no discount code, no content-ideas link.\n"
    "- R-14: never 'have you had a chance', never 'hope' about the products. R-11: no [CHECK], placeholders or notes "
    "in the email text; every open question goes in checks.\n"
    "- Never repeat a point listed under ALREADY TOLD HER. Never contradict TERMS AND PROMISES; an open promise of "
    "ours that this email does not fulfil goes in checks (one line each). If her history shows a problem, a question "
    "we never answered, or that she said she will post, do not paper over it: say it in checks.\n"
    "- the user's style (Gigi): warm, short, plain. Reply: done.")


def check_text(p, name, t):
    """Rule checks for one version -> (hard problems: no card, soft warnings: shown first in the card's checks)."""
    hard, soft = [], []
    if not t:
        return [f"{name}: empty"], []
    if "[CHECK" in t or "{" in t or "}" in t or "<" in t or "[" in t:
        hard.append(f"{name}: placeholder / [CHECK] in the text (R-11)")
    if not t.startswith(f"Hi {p['greet']},\n"):
        soft.append(f"{name}: does not start 'Hi {p['greet']},'")
    if not re.search(r"Best,\s*\nGigi$", t):
        soft.append(f"{name}: does not end 'Best, Gigi'")
    # first check-in: the approved "hear what you think" line; a later one may reword it (she already got that line)
    if "hear what you think" not in t and not (p["followup_n"] > 1 and re.search(r"love to hear", t)):
        soft.append(f"{name}: no 'love to hear what you think' line")
    for rx in (BANNED, R14):
        m = rx.search(t)
        if m:
            soft.append(f"{name}: not allowed in a follow-up: '{m.group(0)}'")
    return hard, soft


def cards(pack, answer_file, out_dir=None):
    """Answer -> card files. out_dir given = DRY RUN (cards go there, nothing else is touched, no earlier card moved).
    Real run: an earlier closed card at followups/<handle>.json is moved to followups/_archive/ first (previous_card).
    Returns (written [(creator, path)], problems [text])."""
    import shutil
    ans = json.loads(pathlib.Path(answer_file).read_text(encoding="utf-8"))
    by = {p["creator_id"]: p for p in pack["creators"]}
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    now = dt.datetime.now(IST)
    target = pathlib.Path(out_dir) if out_dir else FU_DIR
    target.mkdir(parents=True, exist_ok=True)
    written, problems = [], []
    for d in ans if isinstance(ans, list) else []:
        p = by.get(d.get("creator_id")) if isinstance(d, dict) else None
        if not p:
            problems.append(f"{d.get('creator_id') if isinstance(d, dict) else '?'}: not in the follow-up pack"); continue
        bodies = [str(d.get(k) or "").replace(chr(13) + chr(10), chr(10)).strip() for k in ("body", "body_b", "body_c")]
        hard, soft = [], []
        for name, t in zip("ABC", bodies):
            h, w = check_text(p, name, t)
            hard += h; soft += w
        if not any(k in bodies[0].lower() for k in key_phrases(p["products"])):
            soft.append("A: her products are not named")
        if hard:
            problems.append(f"{p['creator_id']}: " + "; ".join(hard)); continue
        auto = [f"Follow-up number {p['followup_n']}" + (f": {p['followup_n'] - 1} already sent (see the thread)." if p["followup_n"] > 1 else " (first check-in).")]
        if p.get("greet_check"):
            auto.append(p["greet_check"])
        if not p["ideas_link_sent"]:
            auto.append("She has not been sent the content-ideas link yet; it is NOT in this copy (add it yourself if you want it).")
        if p["status"] and not p["status"].startswith(("delivered", "followup")):
            auto.append(f"creators.csv status is '{p['status']}', orders.csv says Delivered {p['delivered_at']}.")
        warn = ["RULE CHECK (automatic, fix before sending): " + "; ".join(soft)] if soft else []
        card = {
            "handle": p["handle"], "first_name": p["first_name"], "email": p["email"], "creator_id": p["creator_id"],
            "draft_id": f"D-{now:%Y%m%d}-FU{p['followup_n']}-{p['handle']}",
            "delivered": f"{p['delivered_at']} ({p['days']} days)", "days": p["days"], "thread_url": p["thread_url"],
            "saral_profile": p["saral_profile"], "products": p["products"], "product_line": p["product_line"],
            "last_msg": p["last_msg"],
            "personal_source": "",
            "body": bodies[0], "a_label": model.get("a_label", ""), "body_b": bodies[1], "b_label": model.get("b_label", ""),
            "body_c": bodies[2], "c_label": model.get("c_label", ""),
            "checks": warn + [str(x) for x in (d.get("checks") or [])] + auto,
            "personal_options": [], "openers": model.get("openers", []),
            "tip_source": one_line(d.get("tip_source"), 300),
            "status_after": f"followup_{p['followup_n']}", "followup_n": p["followup_n"],
            "drafted_at": now.isoformat(timespec="seconds"), "drafted_by": "follow-up worker (draft_worker.py followup, one-shot)",
        }
        if p.get("previous_to"):
            card["previous_card"] = "followups/" + p["previous_to"]
        dest = target / f"{p['handle']}.json"
        if out_dir:                                      # dry run: nothing in followups/ is moved or written
            if p.get("previous_to"):
                card["dry_run_would_move"] = f"followups/{p['previous']} -> followups/{p['previous_to']}"
        elif p.get("previous_to"):                       # real run: the earlier closed card goes to _archive first, never lost
            src, to = FU_DIR / p["previous"], FU_DIR / p["previous_to"]
            try:
                old = json.loads(src.read_text(encoding="utf-8"))
            except Exception:
                old = {}
            if not old.get("archived") or to.exists():
                problems.append(f"{p['creator_id']}: followups/{p['previous']} changed since the brief (open again, or the archive name is taken): nothing written"); continue
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(to))
        try:
            with dest.open("x", encoding="utf-8") as fh:  # never overwrite a card
                fh.write(json.dumps(card, indent=1, ensure_ascii=False))
        except FileExistsError:
            problems.append(f"{p['creator_id']}: {dest.name} already exists: nothing written"); continue
        written.append((p, dest))
    missing = [c for c in by if c not in {p["creator_id"] for p, _ in written} and not any(x.startswith(c + ":") for x in problems)]
    problems += [f"{c}: no draft in the answer" for c in missing]
    return written, problems


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    res = build([x for x in a if "@" in x], pathlib.Path(a[a.index("--out") + 1]) if "--out" in a else OUT)
    print(f"{len(res['creators'])} creator(s) in the brief, skipped: {res['skipped']}")
