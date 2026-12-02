"""DRAFTING PACK (the user 24 Nov 2026: one-shot drafting). Builds ONE brief with everything the communication agent
needs, from LOCAL files only (thread files from read_fast.py / read_one.py, creators.csv, orders.csv, sathi file).
The agent then writes ALL drafts in one answer without opening any file; cards_from_drafts.py turns that answer into
cards (fixed blocks from knowledge/templates/reply-blocks.json + data fields).

  python draft_pack.py --wrote-last                 # creators from the last read_fast.py run where she wrote last
  python draft_pack.py --emails a@b.com c@d.com
Writes: tools/learning/output/draft_pack.json (machine) + draft_brief.md (paste into the agent prompt).
Skips (listed): Saral stage Reached out / In conversation (colleague handles them), no thread file, we wrote last.
Case per creator: code = her new messages ask about her code/discount; affiliate = Posted / INVITED / Active affiliate
(Saral stage or our status affiliate_*); other = not an affiliate yet (pre-ship/delivered) -> no code note.

FULL HISTORY (the user 26 Nov): every creator is drafted from ALL her threads (every thread file under her email(s),
both directions). Per creator the brief carries: ALREADY TOLD HER (ideas link, tagging @glootgirl, tag tip, code note,
dashboard link ... found in OUR sent emails), TERMS AND PROMISES (every sentence of ours with %, money, paid/free,
products, dates or a promise: full, never cut), SHE ASKS, and the whole history oldest first (shortened lines).
The user's --note overrides a skip ("send her the ideas link again") or suppresses a block ("don't add the ideas link"). The same facts go to draft_pack.json ("already", "asks") so
cards_from_drafts.py skips fixed blocks she already got. All in Python from the cached thread files: no browser, no
extra file reads for the drafting agent.
  python draft_pack.py --history a@b.com            # print one creator's history summary (writes nothing)
  python draft_pack.py ... --out <folder>           # write draft_pack.json / draft_brief.md there (tests)
"""
import csv, json, re, sys, pathlib, datetime as dt
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "tools" / "learning" / "output"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
# she ASKS about / has a problem with her code (24 Nov: a mere mention of "code" or "10%" is not a code question)
CODE_RE = re.compile(r"\b(code|coupon|promo)\b[^.?!\n]{0,80}(work|error|invalid|valid|appl|not |n't|\?)"
                     r"|\b(issue|problem|help|work|error|invalid|appl|not |n't)[^.?!\n]{0,40}\b(code|coupon|promo)\b", re.I)
EARLY = ("reached out", "in conversation", "prospects")

# ---------- full history + "already told her" (the user 26 Nov; reviewed + tightened 27 Nov) ----------
IDEAS_URL = re.compile(r"gloot(ideas|test)\.pages\.dev", re.I)
# he usually hyperlinks the word "here", so the saved text has no URL: wording counts too (only when the thread file
# has no saved link targets; a file read after 26 Nov has "links" and then the URL itself is required)
IDEAS_SENT = re.compile(r"ideas?\b[^.!?\n]{0,90}\bhere\b|\bhere\b[^.!?\n]{0,60}\bideas?\b|creative ideas|creator ideas"
                        r"|examples to guide your content|\b(this|the|our) brief\b[^.!?\n]{0,40}(inspiration|ideas)", re.I)
IDEAS_OFFER = re.compile(r"want me to send|shall i send|would you like|i['’]?ll send|i will send|will send (them|it|some|you)"
                         r"|putting together|will share (them|it|some)|send (them|some|a few)[^.!?\n]{0,40}(soon|over|shortly)", re.I)
OFF = r"(switched off|turned off|paused|disabled|deactivated|on hold|not active|(are|is)( actually| currently)? off)"
# 27 Nov: ONE sentence of ours must say all three: code(s) + Cyber Monday + off/paused/... (C095's 25 Nov campaign
# correction "discount codes are actually paused until Cyber Monday" counts; "your code is ABC10 ... until Cyber
# Monday" or "Quick correction: your parcel ships Monday" do not).
CODE_NOTE = re.compile(r"^(?=.*\b(codes?|coupons?)\b)(?=.*\b(cyber monday|30(th)? nov(ember)?)\b)(?=.*\b" + OFF + r"\b)", re.I)
TILL_THEN = re.compile(r"^(?=.*\b(codes?|coupons?)\b)(?=.*\b" + OFF + r"\b)(?=.*\b(till|until) then\b)", re.I)
THANK_TAG = re.compile(r"\b(thank|thanks|appreciate|loved?|so happy|saw)\b[^.!?\n]{0,60}\btag", re.I)
TOPICS = [   # key, label for the user / the agent, pattern on ONE sentence of OUR sent text, show the quote in the brief?
    ("tag", "gave her our handle to tag: @glootgirl", re.compile(r"@?\s?glootgirl", re.I), True),
    ("tag_tip", "tagging tip (no 'thanks for the PR' / 'thank you Gloot')",
     re.compile(r"thanks? for the pr\b|thank you,? gloot", re.I), False),
    ("code_note", "code note / apology (discount codes off until Cyber Monday)", CODE_NOTE, True),
    ("dashboard", "her ambassador dashboard / login link", re.compile(r"mysathi\.app|dashboard link", re.I), False),
    ("boost", "25% commission for Black Friday (until 30 Nov)",
     re.compile(r"boosted (to )?25%|25%[^.!?\n]{0,90}(until (cyber monday|30)|black friday)"
                r"|(until (cyber monday|30(th)? nov)|black friday)[^.!?\n]{0,90}25%", re.I), False),
    ("amb_invite", "invited her to the ambassador programme",
     re.compile(r"(invite you|welcome you|onboard you|get you (all )?set up|set you up|added)[^.!?\n]{0,60}ambassador program"
                r"|ambassador program[^.!?\n]{0,60}(profile has|dashboard|get you (all )?set up|onboard you)"
                r"|your profile has already been added", re.I), False),
]
TAG_ASK = re.compile(r"\btag(ging)? (us|gloot)\b|\btag @", re.I)          # asked to tag, maybe without the handle
PROMISE = re.compile(
    r"\b(i['’]ll|i will|we['’]ll|we will|you['’]ll (get|earn|receive|have|be)|you will (get|earn|receive|have|be)"
    r"|i['’]?m (also |just |now )?(putting|arranging|checking|sending|getting|sorting|looking|placing|ordering|adding|including)"
    r"|we['’]?re (also |just |now )?(putting|arranging|checking|sending|getting|sorting|looking|placing|ordering|adding|including)"
    r"|we['’]d (be happy|love) to|i['’]d (be happy|love) to (send|offer|set|get|onboard|invite)|we can (explore|offer|arrange|send|pay|look)"
    r"|let you know|get back to you|coming your way|in your next|(should|will) (be )?(ship|shipped|go out|arrive|reach)"
    r"|on its way|i['’]ve (arranged|added|ordered|placed|sent)|we['’]ve (arranged|added|ordered|placed|sent))\b", re.I)
MONTHS = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
OUTREACH_FACT = re.compile(r"\d\s?%|\bR\s?\d|\b(paid|pay|fee|retainer|commission|free|re-?supply|monthly|discount)\b", re.I)
FACT = re.compile(
    r"\d\s?%|\bR\s?\d|\b(paid|unpaid|pay|payment|fee|fees|retainer|usage rights?|commission|free|complimentary"
    r"|re-?supply|budget|rates?|partnership ads?|discount code|referrals?)\b"
    r"|\b(protein water|loaded water|flat tummy|kick ?start|fibre|collagen|gummies|whey|snooze|hydrate|toner|bundle|shaker)\b"
    r"|\b\d{1,2}(st|nd|rd|th)?\s+" + MONTHS + r"\b|\b" + MONTHS + r"\s+\d{1,2}\b"
    r"|\b(tomorrow|next week|this week|working (days?|hours)|business days?|\d+\s?-?\s?\d*\s?(hours|days|weeks))\b"
    r"|\b(mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I)
# low-value sentences that match the patterns above but say nothing she can hold us to (27 Nov: brief size)
NOISE = re.compile(r"full name|take care of the rest|any questions|can['’]?t wait|hope you|happy to hear|let me know (if|what|how)"
                   r"|love how|i['’]ll keep adding|my name is|head of partnerships?", re.I)
SIGNOFF = re.compile(r"^\s*(best|best wishes|warm regards|kind regards|kindest regards|regards|thanks|thanks again|thank you"
                     r"|many thanks|lots of love|love|cheers|yours sincerely|sincerely|xx+|sent from my \w+)[,!. ]*$", re.I)
GREET = re.compile(r"^\s*(?i:hi|hey|hello|dear|good (?:morning|afternoon|evening)|greetings)(?: there)?[ ,]*(?:[A-Z][a-z'’-]+)?\s*[,!.:;-]*\s*")
LOG_NOTE = re.compile(r"order sheet|creators_sync|saral stage|added to campaign|\bsent [abc]\b|row added|get_creator_id|\bD-20\d{6}"
                      r"|saral thread|proof reports|saral profile|personali[sz]ation|check_posted|handle_source", re.I)
ALIAS = re.compile(r"(second|other|another|alternat\w*|alt|also (writes|replies|emails) from|new|personal|work)\s+(e-?mail|address)"
                   r"(\s+(is|address))?\W{0,3}$", re.I)
NO_OURS_NOTE = ("no email from us is saved in this thread (an automated Saral campaign email, e.g. the ambassador invite "
                "sent when her code was generated: its text is NOT in our files)")


def one_line(t, n=0):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if not n or len(t) <= n else t[:n - 1].rstrip() + "…"


def sentences(text):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text or "") if x.strip()]


def mid(m):
    """Message id (older thread files have none: date + start of the text is the key then)."""
    return m.get("id") or f"{m.get('date')}|{(m.get('text') or '')[:60]}"


def norm(t):
    return re.sub(r"\W+", "", (t or "").lower())


def creator_emails(c, em, all_creator_emails=()):
    """Her main email + another address ONLY when her notes clearly call it hers ("Second email x@y") and it is not any
    other creator's email in creators.csv. (27 Nov: C007's notes name a DIFFERENT creator's address; never merge that.)
    creators.csv has no alias column, so this is the strict rule."""
    out, notes = [em], (c or {}).get("notes") or ""
    for m in re.finditer(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", notes):
        x = m.group(0).lower()
        if x in out or "gloot" in x or x in all_creator_emails:
            continue
        if ALIAS.search(notes[max(0, m.start() - 40):m.start()]) and (OUT / "threads" / f"{x}.json").exists():
            out.append(x)
    return out


def load_threads(emails):
    """All threads of all her addresses (deduped by thread id) + age of the oldest file used, in hours."""
    th, seen, age = [], set(), 0.0
    for e in emails:
        f = OUT / "threads" / f"{e}.json"
        if not f.exists():
            continue
        age = max(age, (dt.datetime.now().timestamp() - f.stat().st_mtime) / 3600)
        for t in json.loads(f.read_text(encoding="utf-8"))["threads"]:
            if t["thread_id"] not in seen:
                seen.add(t["thread_id"]); th.append(t)
                for m in t["messages"]:              # Saral's campaign sender is ours too (older files say ours: false)
                    if any(x in (m.get("from") or "").lower() for x in OUR_DOMAINS):
                        m["ours"] = True
    return th, age


def already_told(msgs):
    """What OUR sent emails (all threads) already gave her: {key: {label, first, date, quote, how, times, show}} (date =
    the latest time). Also returns `facts`: EVERY sentence of ours that carries a term or a promise (%, money, paid /
    free / fee / retainer, product names, dates, "I'll ...") - full sentences, never shortened or dropped."""
    got, facts, offered, fseen = {}, [], None, {}
    first_her = next((i for i, (_, m) in enumerate(msgs) if not m["ours"]), len(msgs))

    def add(key, label, m, quote, how, show=True):
        g = got.setdefault(key, {"label": label, "first": m.get("date"), "times": 0})
        g.update({"date": m.get("date"), "quote": quote, "how": how, "show": show}); g["times"] += 1
        if m.get("campaign"):
            g["source"] = m["campaign"]
        else:
            g.pop("source", None)

    for i, (_, m) in enumerate(msgs):
        if not m["ours"]:
            continue
        text = m.get("text") or ""
        has_links = "links" in m                              # file read after 26 Nov: link targets are saved
        links = " ".join(m.get("links") or [])
        sns = sentences(text)
        used = set()
        worded = next((x for x in sns if IDEAS_SENT.search(x) and not IDEAS_OFFER.search(x) and not x.endswith("?")), None)
        if IDEAS_URL.search(text) or IDEAS_URL.search(links):
            q = next((x for x in sns if IDEAS_URL.search(x)), None) or worded or \
                next((x for x in sns if re.search(r"\bideas?\b|inspiration", x, re.I)), text)
            add("ideas_link", "content-ideas link (glootideas page)", m, one_line(q, 110), "link"); used.add(q)
        elif worded and not has_links:
            add("ideas_link", "content-ideas link (glootideas page)", m, one_line(worded, 110), "wording"); used.add(worded)
        elif worded:                                          # talks about ideas "here" but the email has no ideas URL
            add("ideas_nolink", "an email of ours mentions ideas but has NO ideas link in it", m, one_line(worded, 110), "wording")
            used.add(worded)
        else:
            off = next((x for x in sns if re.search(r"\bideas?\b", x, re.I) and (IDEAS_OFFER.search(x) or x.endswith("?"))), None)
            if off:
                offered = {"date": m.get("date"), "quote": one_line(off, 200)}
        for key, label, rx, show in TOPICS:
            if key == "amb_invite" and i < first_her:         # the outreach template only mentions the programme
                continue
            hit = next((x for x in sns if rx.search(x)), None)
            if key == "code_note" and not hit:
                hit = next((sns[n] for n in range(1, len(sns)) if TILL_THEN.search(sns[n])
                            and re.search(r"cyber monday|30(th)? nov", sns[n - 1], re.I)), None)
            if hit or (key == "dashboard" and "mysathi.app" in links):
                add(key, label, m, one_line(hit or "", 110), "wording", show)
                if key in ("code_note", "tag_tip"):
                    used.add(hit)
        if "tag" not in got:
            hit = next((x for x in sns if TAG_ASK.search(x) and not THANK_TAG.search(x)), None)
            if hit:
                add("tag_ask", "asked her to tag us, WITHOUT giving the handle @glootgirl", m, "", "wording", False)
        cm = re.search(r"(?:discount |your )code(?: is)?:?\s+([A-Z][A-Z0-9]{3,15})\b", text)
        if cm:
            add("code_given", f"her discount code {cm.group(1)}", m, "", "wording", False)
        for x in sns:                                         # terms + promises: full sentence, deduped, never capped
            if x in used or len(x) < 20 or NOISE.search(x) or not (FACT.search(x) or PROMISE.search(x)):
                continue
            if i < first_her and not OUTREACH_FACT.search(x):     # outreach template: only its offer / terms
                continue
            k = norm(x)
            if k in fseen:
                fseen[k]["times"] += 1; fseen[k]["mids"].append(mid(m))
            else:
                fseen[k] = {"date": m.get("date"), "text": one_line(x), "times": 1, "outreach": i < first_her, "mids": [mid(m)]}
                facts.append(fseen[k])
    if "tag" in got:
        got.pop("tag_ask", None)
    if offered and not ("ideas_link" in got and (got["ideas_link"]["date"] or "") >= (offered["date"] or "")):
        got["ideas_offered"] = {"label": "we OFFERED / promised to send content ideas (not sent yet)", "first": offered["date"],
                                "date": offered["date"], "quote": offered["quote"], "how": "wording", "times": 1, "show": True}
    return got, facts


# ---- what SHE asks now (the context is different then: a block she already got may go in again) ----
IDIOM = re.compile(r"\b(any|no|an?|good|great|rough|the faintest) idea\b|\bidea (when|what|how|if|why|where)\b", re.I)
IDEA_NOUN = re.compile(r"\bideas?\b|\binspo\b|\binspiration\b|\b(content|creative) (brief|guidelines?|suggestions?|requirements?|direction)\b"
                       r"|\bbrief\b|talking points|\bscripts?\b", re.I)
WHAT_POST = re.compile(r"what (should|can|do|must|would you like me to) i? ?(post|share|film|make|say|create)"
                       r"|what (kind|type|sort) of (content|posts?|videos?|stor)"
                       r"|how (should|do|can|must) i (post|share|film|create|make)"
                       r"|(content|videos?|posts?)[^.?!\n]{0,40}(you prefer|performs? best|works? best|you(['’]d| would) like)", re.I)
RESEND = re.compile(r"\bresend\b|send (it|that|the (link|page|ideas?)|them)[^.?!\n]{0,20}again|(lost|can['’]?t find|cannot find)[^.?!\n]{0,30}(link|ideas|page)", re.I)
WANT = re.compile(r"\?|\b(please|pls|kindly|send|share|give|provide|need|want|looking for|(would|i['’]?d) appreciate|would (love|like)|happy for"
                  r"|can i (get|have|see)|could (you|i)|can you|do you have|you can|feel free)\b", re.I)
PAST_THANKS = re.compile(r"\bthank(s| you)\b[^.!?]{0,40}\bfor\b|looking forward to (explor|us|try|incorporat|check|going through)"
                         r"|\bwill (definitely |certainly )?(explore|use|check|look|take|go through)|\blove[ds]? (the|these|your)"
                         r"|i['’]?(ve| have) (seen|received|looked|gone through|checked)"
                         # 27 Nov (Joy C194: "I appreciate you sharing the brief" read as an ask -> ideas link repeated)
                         r"|\b(really |truly |so )?appreciate[ds]? (you|your|the|that|this|how)\b[^.!?]{0,40}\b(shar|send|for|giv|provid)"
                         r"|\btake (these|them|it|this|that) into (consideration|account)", re.I)
OTHER_LINK = re.compile(r"log ?in|dashboard|\bcode\b|tracking|checkout|affiliate|my link|referral", re.I)
ASK_TAG = re.compile(r"\b(who|whom|what|which|where|how)\b[^.?!\n]{0,50}\btag|\btag\b[^.?!\n]{0,60}\?|\bhashtags?\b[^.?!\n]{0,60}\?"
                     r"|so (that )?i can tag|\bto tag (you|the brand|gloot)|\bhandles?\b[^.?!\n]{0,40}(tag|you['’]?d like|use)"
                     r"|(official |your )(social media |social )?(pages?|handles?|accounts?)", re.I)
NEG = re.compile(r"\b(don['’]?t|do not|no|not|without|skip|remove|leave out|drop)\b", re.I)


OUR_DOMAINS = ("glootinfluencers.com", "trysaral.com")       # trysaral.com = Saral's campaign sender (ambassadors@trysaral.com)
# reply headers of the common mail apps: "On <date> <name> <addr> wrote:" (Gmail / Apple), "-----Original Message-----",
# "From: ... Sent|Date: ..." (Outlook)
Q_HEAD = re.compile(r"(?:^|\n)[ \t]*On\s+(?P<on>[^\n]{4,200}?(?:\n[^\n]{0,120}?)?)\s*wrote:"
                    r"|(?:^|\n)[ \t]*(?:-{2,}\s*Original Message\s*-{2,}\s*\n\s*)?From:[ \t]*(?P<from>[^\n]+)\n"
                    r"(?:[ \t]*(?:To|Cc|Subject|Reply-To):[^\n]*\n)*[ \t]*(?:Sent|Date):[ \t]*(?P<sent>[^\n]+)"
                    r"(?:\n[ \t]*(?:To|Cc|Subject|Reply-To):[^\n]*)*", re.I)
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
GLOOT_NAME = re.compile(r"gloot|\bgigi\b|saral|\bteam\b", re.I)
GLOOT_TEXT = re.compile(r"\bgloot|glootgirl|glootnu|glootideas|ambassador program", re.I)
GLOOT_SIGN = re.compile(r"\n\s*(gigi|the gloot team|roxy)\b[^\n]{0,40}(\n|$)", re.I)
MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def quote_date(when):
    """'25 Nov 2026, at 21:59' / 'Tue, Nov 25, 2026 at 9:59 PM' -> ISO UTC string (the time is read as IST), or None."""
    w = when.lower()
    dm = re.search(r"(\d{1,2})\s+([a-z]{3})[a-z]*\.?,?\s+(\d{4})", w) or None
    md = re.search(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", w)
    tm = re.search(r"(\d{1,2})[:.](\d{2})\s*([ap]\.?m)?", w)
    try:
        if dm and dm.group(2) in MON:
            day, mon, yr = int(dm.group(1)), MON[dm.group(2)], int(dm.group(3))
        elif md and md.group(1) in MON:
            day, mon, yr = int(md.group(2)), MON[md.group(1)], int(md.group(3))
        else:
            return None
        hh, mm = (int(tm.group(1)), int(tm.group(2))) if tm else (12, 0)
        if tm and tm.group(3):
            hh = hh % 12 + (12 if tm.group(3).startswith("p") else 0)
        return dt.datetime(yr, mon, day, hh, mm, tzinfo=IST).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    except Exception:
        return None


def quoted_messages(msgs, her_emails=()):
    """The user 27 Nov (Jada C114): an email of OURS that exists only as the quote inside HER reply (Saral's automated
    campaign invite from ambassadors@trysaral.com is not stored as a message). Each such quote becomes one of our
    messages ("quoted in her reply, from <sender>"), unless we already have that email (near-identical text): her
    quoted copies of normal emails are not counted twice.
    It is OURS when the sender is NOT one of her own addresses AND it is clearly from Gloot (sender name with Gloot /
    Gigi / Saral / team, or the text mentions Gloot / glootgirl / the ambassador programme ...): no fixed list of our
    sender addresses. A quote from an unknown sender that is not clearly Gloot (another brand) is ignored.
    Needs a thread file read after 27 Nov (read_fast.py then saves "quoted")."""
    hers = {e.lower() for e in her_emails} | {a.lower() for _, m in msgs if not m["ours"] for a in EMAIL.findall(m.get("from") or "")}
    have = [norm(GREET.sub("", m.get("text") or "", count=1)) for _, m in msgs if m["ours"]]
    out = []
    for t, m in msgs:
        q = (m.get("quoted") or "") if not m["ours"] else ""
        heads = list(Q_HEAD.finditer(q))
        for h in heads[:1]:                                   # only the email she answers; deeper levels are older copies
            head = h.group("on") or h.group("from") or ""
            addr = (EMAIL.search(head).group(0).lower() if EMAIL.search(head) else "")
            name = re.sub(r"[<>\"']", " ", EMAIL.sub("", re.split(r"\d{1,2}[:.]\d{2}(?:\s*[ap]\.?m\.?)?,?", head)[-1])).strip(" ,")
            body = q[h.end():(heads[1].start() if len(heads) > 1 else len(q))].strip()
            if addr in hers:                                  # she quotes her own earlier email
                continue
            clearly = bool(GLOOT_NAME.search(name) or GLOOT_TEXT.search(body)) if addr else \
                bool(GLOOT_NAME.search(name) or GLOOT_SIGN.search("\n" + body))   # no address shown: name or sign-off must say it
            if not clearly:                                   # unknown sender, not clearly Gloot (another brand): ignore
                continue
            key = norm(GREET.sub("", body, count=1))
            if len(key) < 40 or any(key[:150] in x or (len(x) > 40 and x[:150] in key) for x in have):
                continue
            have.append(key)
            date = quote_date(h.group("on") or h.group("sent") or "")
            if not date or date > (m.get("date") or "9"):      # unreadable date (or a time-zone slip): just before her reply
                date = m.get("date")
            src = addr or name or "sender not shown"
            out.append((t, {"id": f"quoted|{mid(m)}", "date": date, "ours": True, "text": body, "from": f"{name} <{addr}>",
                            "quoted_from": src, "campaign": f"quoted in her reply, from {src}",
                            **({"links": m["quoted_links"]} if "quoted_links" in m else {})}))
    return out


def load_campaign_sends(path):
    """data/campaign_sends.csv (built read-only from Saral by another tool): which campaign emails Saral really SENT
    her. Columns: creator_id, email, campaign_name, campaign_id, step, step_name, subject, sent_at (ISO, IST),
    status (sent / scheduled / skipped / stopped / unknown), body_text. Returns (rows by creator_id, rows by email)
    or None when the file does not exist."""
    if not path.exists():
        return None
    by_id, by_em = {}, {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if (r.get("creator_id") or "").strip():
                by_id.setdefault(r["creator_id"].strip(), []).append(r)
            elif (r.get("email") or "").strip():
                by_em.setdefault(r["email"].strip().lower(), []).append(r)
    return by_id, by_em


def campaign_messages(rows, th, real_msgs):
    """Every campaign email with status "sent" becomes one of OUR messages in her history (marked "Saral campaign:
    <name> step <n>"), so the normal already-told detection runs on its real text. It is put into her thread with the
    same subject when there is one (her reply to the invite), else into its own campaign thread. A campaign email that
    is already saved in a thread is not added twice."""
    out, have = [], {norm(m.get("text"))[:300] for _, m in real_msgs if m["ours"]}
    for r in rows:
        if (r.get("status") or "").strip().lower() != "sent" or not (r.get("body_text") or "").strip():
            continue
        if norm(r["body_text"])[:300] in have:
            continue
        try:
            at = dt.datetime.fromisoformat(r["sent_at"].strip().replace(" IST", "").replace(" ", "T"))
            at = (at if at.tzinfo else at.replace(tzinfo=IST)).astimezone(dt.timezone.utc)
            date = at.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        except Exception:
            date = None
        sub = (r.get("subject") or "").strip()
        t = next((x for x in th if sub and norm(x.get("subject")) == norm(sub)), None) or \
            {"thread_id": f"campaign:{r.get('campaign_id')}", "thread_url": "", "subject": sub or r.get("campaign_name"), "messages": []}
        label = f"Saral campaign: {r.get('campaign_name')} step {r.get('step')}".strip()
        out.append((t, {"id": f"campaign|{r.get('campaign_id')}|{r.get('step')}|{r.get('sent_at')}", "date": date, "ours": True,
                        "text": r["body_text"], "campaign": label}))
    return out


def campaign_fallback(memberships, rows, already):
    """No sent campaign email is loaded for her (27 Nov, the user). "BFCM (Fresh Affiliates)": its invite includes the BF
    code note and the ideas link (he confirmed), so a member added in the past counts as told, with a note that names
    the campaign. Any other BFCM campaign ("BFCM Affiliate Main": only its follow-up step had them, and not everyone
    got it): NO skip on membership alone, only a CHECK. Returns (source text or "", check text or "")."""
    if rows:                                         # the file has rows for her (even if none was sent): trust the file
        return "", ""
    src = chk = ""
    for c in memberships:
        try:
            at = dt.datetime.strptime(c["added_at"].replace(" IST", ""), "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        except Exception:
            continue
        if at > dt.datetime.now(IST):
            continue
        if "fresh" in c["campaign_name"].lower():
            src = f"BFCM campaign invite ({c['campaign_name']}, added {at:%d %b}) - email not in saved thread"
            for key, label in (("code_note", "code note / apology (discount codes off until Cyber Monday)"),
                               ("ideas_link", "content-ideas link (glootideas page)")):
                if key not in already:
                    already[key] = {"label": label, "first": at.isoformat(), "date": at.isoformat(), "quote": src,
                                    "how": "campaign", "times": 1, "show": True}
            off = already.get("ideas_offered")
            if off and already["ideas_link"]["how"] == "campaign" and at.astimezone(dt.timezone.utc).isoformat() >= (off["date"] or ""):
                already.pop("ideas_offered")         # the campaign invite delivered the ideas we had offered
        elif "code_note" not in already:
            chk = (f"she is in the campaign '{c['campaign_name']}' (added {at:%d %b}); its emails are not loaded "
                   "(data/campaign_sends.csv has nothing for her) - check whether she got the BF code note / ideas link there")
    return src, ("" if "code_note" in already and "ideas_link" in already else chk)


def her_asks(texts):
    """A thank-you that only mentions the ideas / tagging ("love the ideas link", "looking forward to exploring the
    ideas") is NOT an ask; "any idea when the package comes" and a problem with her affiliate / login link neither."""
    out = {}
    for t in texts:
        for x in sentences(t):
            bare = IDIOM.sub(" ", x)
            if "ideas" not in out and not PAST_THANKS.search(x) and (
                    (IDEA_NOUN.search(bare) and WANT.search(x) and not (OTHER_LINK.search(x) and not re.search(r"\bideas?\b|inspo|inspiration", bare, re.I)))
                    or WHAT_POST.search(x)
                    or (RESEND.search(x) and not OTHER_LINK.search(x))):
                out["ideas"] = one_line(x, 160)
            if "tag" not in out and ASK_TAG.search(x) and WANT.search(x) and not PAST_THANKS.search(x):
                out["tag"] = one_line(x, 160)
            if "code" not in out and CODE_RE.search(x):
                out["code"] = one_line(x, 160)
    return out


def note_wants(note):
    """The user's --note for this message overrides the no-repeat skips: a note that mentions the ideas link / tagging /
    the code apology re-enables it ("send her the ideas link again"); "don't ..." suppresses it instead."""
    force, suppress = {}, {}
    for x in sentences(note):
        for key, rx in (("ideas", r"\bideas?\b|inspiration|glootideas|ideas? (link|page)|content page"),
                        ("tag", r"\btag|glootgirl|\btip\b|\bhandle\b"),
                        ("code_note", r"apolog|\bcodes?\b[^.!?]{0,40}(off|paused|cyber|note)|code note|cyber monday")):
            m = re.search(rx, x, re.I)
            if m:
                neg = NEG.search(x[:m.start()])
                (suppress if neg else force)[key] = one_line(x, 140)
    return force, suppress


def signature_lines(msgs):
    """Lines that end several of HER emails (name, job title, phone, links): her signature block."""
    cnt, n = {}, 0
    for _, m in msgs:
        if not m["ours"]:
            n += 1
            for x in {norm(l) for l in (m.get("text") or "").rstrip().split("\n")[-7:] if norm(l)}:
                cnt[x] = cnt.get(x, 0) + 1
    return {x for x, c in cnt.items() if c >= 2 and c >= 0.4 * n}


def strip_sig(body, sig=()):
    """Cut her sign-off + signature block (history lines only; the new messages are shown as she wrote them)."""
    ls = body.rstrip().split("\n")
    while len(ls) > 1 and (not norm(ls[-1]) or norm(ls[-1]) in sig):
        ls.pop()
    body = "\n".join(ls)
    for i in range(len(ls) - 1, 0, -1):
        if SIGNOFF.match(ls[i]) and len(ls) - i <= 8 and "\n".join(ls[:i]).strip():
            return "\n".join(ls[:i])
    return body


def clean_notes(notes, n=320):
    """creators.csv notes without the tool log lines (order sheet sync, stage moves, 'Sent A with edits' ...)."""
    keep = [x.strip() for x in re.split(r"\s\|\s", notes or "") if x.strip() and not LOG_NOTE.search(x)]
    t = " | ".join(keep)
    return t if len(t) <= n else "…" + t[-n:]


def history(msgs, skip_ids, multi, full_last=2, budget=1500):
    """Every message of every thread, oldest first, as short lines. The facts are NOT lost by the shortening: every
    sentence of ours with a term or promise is listed in full in the section above. Messages shown in full elsewhere in
    the brief (skip_ids: our last email, her new ones) are left out; our outreach before her first reply is one line."""
    first_her = next((i for i, (_, m) in enumerate(msgs) if not m["ours"]), len(msgs))
    lines, seen, items = [], set(), []
    sig = signature_lines(msgs)
    with_ours = {t["thread_id"] for t, m in msgs if m["ours"]}
    tno = {}
    for t, _ in msgs:                           # threads numbered in the order they started (T1, T2 ...)
        tno.setdefault(t["thread_id"], (len(tno) + 1, t))
    if multi:
        lines.append("  threads: " + "; ".join(
            f"T{n} '{one_line(t.get('subject') or 'no subject', 45)}'"
            f"{' (NO email from us saved here)' if t['thread_id'] not in with_ours else ''}" for n, t in tno.values()))
    if first_her:
        lines.append(f"- {', '.join(d(m.get('date')) for _, m in msgs[:first_her])} US: outreach"
                     f"{' + ' + str(first_her - 1) + ' follow-up(s)' if first_her > 1 else ''} (gifting offer; its terms are above)")
    for t, m in msgs[first_her:]:
        if mid(m) in skip_ids:
            continue
        body = GREET.sub("", m.get("text") or "", count=1)
        body = strip_sig(body, () if m["ours"] else sig)
        k = norm(body)
        if not k or k in seen:                  # the very same email saved in two threads
            continue
        seen.add(k); items.append((t, m, body))
    n_old = max(0, len(items) - full_last)
    hers = 200
    while hers > 120 and sum(min(len(b), hers) for _, m, b in items[:n_old] if not m["ours"]) > budget:
        hers -= 20
    for i, (t, m, body) in enumerate(items):
        sub = f" T{tno[t['thread_id']][0]}" if multi else ""
        cap = 400 if i >= n_old else (90 if m["ours"] else hers)
        who = f"US ({m['campaign']})" if m.get("campaign") else ("US" if m["ours"] else "HER")
        lines.append(f"- {d(m.get('date'))} {who}{sub}: {one_line(body, 700 if m.get('campaign') else cap)}")
    return lines


def d(s):
    return f"{ist(s):%d %b}" if s else "?"


def dts(s):
    return f"{ist(s):%d %b %H:%M}" if s else "date unknown"


def rd(name):
    with (ROOT / "data" / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def ist(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(IST) if s else None


def main():
    a = sys.argv[1:]
    if "--wrote-last" in a:
        s = json.loads((OUT / "read_fast_last.json").read_text(encoding="utf-8"))
        emails = [r["email"] for r in s["creators"] if r.get("wrote_last")]
    elif "--emails" in a:
        emails = [x.lower() for x in a[a.index("--emails") + 1:] if "@" in x and not x.startswith("--")]
    elif "--history" in a:
        emails = [x.lower() for x in a[a.index("--history") + 1:] if "@" in x and not x.startswith("--")]
    else:
        sys.exit(__doc__)
    hist_only = "--history" in a
    out_dir = pathlib.Path(a[a.index("--out") + 1]) if "--out" in a else OUT
    crs = {r["email"].strip().lower(): r for r in rd("creators.csv") if r["email"].strip()}
    orders = {o["creator_id"]: o for o in rd("orders.csv") if o.get("creator_id")}
    sathi = {r["creator_id"]: r["sathi_status"] for r in rd("sathi_affiliates.csv") if r["creator_id"]}
    blocks = json.loads((ROOT / "knowledge" / "templates" / "reply-blocks.json").read_text(encoding="utf-8"))
    vip = set(blocks.get("vip_creator_ids", []))
    campaigns = {}                                   # creator_id -> her BFCM campaign rows (27 Nov)
    if (ROOT / "data" / "campaign_members.csv").exists():
        for r in rd("campaign_members.csv"):
            if "bfcm" in (r.get("campaign_name") or "").lower() and r.get("creator_id"):
                campaigns.setdefault(r["creator_id"], []).append(r)
    sends = load_campaign_sends(pathlib.Path(a[a.index("--campaign-sends") + 1]) if "--campaign-sends" in a
                                else ROOT / "data" / "campaign_sends.csv")
    force = "--force" in a                       # the user's own message to send (we may have written last)
    note = a[a.index("--note") + 1] if "--note" in a else ""
    if note:
        emails = [e for e in emails if e != note.lower()]
    emails = list(dict.fromkeys(emails))             # the same address twice -> one entry
    force_blocks, suppress_blocks = note_wants(note)
    pack, skipped = [], []
    for em in emails:
        f = OUT / "threads" / f"{em}.json"
        c = crs.get(em)
        if not f.exists():
            skipped.append(f"{em}: no thread file (read it first)"); continue
        main_th = json.loads(f.read_text(encoding="utf-8"))["threads"]
        stage = (main_th[-1].get("stage") or "").lower() if main_th else ""
        if stage in EARLY and not hist_only:
            skipped.append(f"{em}: Saral stage {stage} (colleague handles it)"); continue
        all_emails = creator_emails(c, em, set(crs))          # 26 Nov: ALL her threads, every address clearly hers
        th, cache_age = load_threads(all_emails)
        msgs = sorted(((t, m) for t in th for m in t["messages"]), key=lambda x: x[1]["date"] or "")
        cid0 = (c or {}).get("creator_id", "")
        camp_rows = ((sends[0].get(cid0) or []) + [r for e in all_emails for r in sends[1].get(e, [])]) if sends else []
        quoted = quoted_messages(msgs, all_emails)            # our emails that exist only as a quote in her reply
        allm = sorted(msgs + quoted + campaign_messages(camp_rows, th, msgs + quoted),
                      key=lambda x: (x[1].get("date") or "", not x[1]["ours"]))
        if hist_only:
            got, facts = already_told(allm)
            src, chk = campaign_fallback(campaigns.get(cid0, []), camp_rows, got)
            if chk:
                print("CHECK: " + chk)
            print(f"\n== {em} ({(c or {}).get('creator_id', 'not in creators.csv')}) | {len(th)} thread(s), {len(msgs)} message(s)"
                  f" | thread file read {cache_age:.0f} h ago ==")
            print("ALREADY TOLD HER:" + ("" if got else " nothing found"))
            for g in got.values():
                print(f"- {g['label']}: {d(g['date'])}{' (x' + str(g['times']) + ')' if g['times'] > 1 else ''}"
                      + (f" \"{g['quote']}\"" if g["quote"] else ""))
            print("TERMS AND PROMISES IN OUR EMAILS:" + ("" if facts else " nothing found"))
            for p in facts:
                print(f"- {d(p['date'])}{' (outreach)' if p['outreach'] else ''}: \"{p['text']}\"")
            print("HISTORY:\n" + "\n".join(history(allm, set(), len(th) > 1)))
            continue
        if not msgs or (msgs[-1][1]["ours"] and not force):
            skipped.append(f"{em}: we wrote last"); continue
        last_ours = max((i for i, (_, m) in enumerate(msgs) if m["ours"]), default=-1)
        new = [(t, m) for t, m in msgs[last_ours + 1:] if not m["ours"]]
        reply_thread = new[-1][0] if new else msgs[-1][0]     # campaign emails never decide who wrote last / where we reply
        # The user 25 Nov: check ALL her threads - questions she asked in another thread that we never answered THERE
        # (we may have replied elsewhere later) must be answered in this same email too.
        new_ids = {mid(m) for _, m in new}
        seen_txt = {(m["text"] or "").strip()[:200] for _, m in new}
        elsewhere = []
        for t in th:
            tm = sorted(t["messages"], key=lambda m: m["date"] or "")
            lo = max((i for i, m in enumerate(tm) if m["ours"]), default=-1)
            for m in tm[lo + 1:]:
                key = (m["text"] or "").strip()[:200]
                if not m["ours"] and mid(m) not in new_ids and key and key not in seen_txt:
                    seen_txt.add(key)
                    elsewhere.append({"date": m["date"], "subject": t.get("subject") or "(no subject)",
                                      "text": m["text"][:2500]})
        if not c:
            skipped.append(f"{em}: not in creators.csv (add her row first)"); continue
        cid, status = c["creator_id"], c["status"]
        affiliate = status.startswith("affiliate_") or stage in ("posted", "invited", "active affiliate")
        text = "\n".join(m["text"] for _, m in new)
        case = "code" if CODE_RE.search(text) and affiliate else ("affiliate" if affiliate else "other")
        already, facts = already_told(allm)
        campaign_src, campaign_check = campaign_fallback(campaigns.get(cid, []), camp_rows, already)
        if last_ours >= 0 and len(msgs[last_ours][1].get("text") or "") <= 1800:      # our last email is shown in full
            lo_id = mid(msgs[last_ours][1])                                          # below: don't list its sentences twice
            facts = [x for x in facts if set(x["mids"]) != {lo_id}]
        asks = her_asks([m["text"] for _, m in new] + [e["text"] for e in elsewhere])
        for k, why in force_blocks.items():          # the user's note for this message wins over the no-repeat skips
            if k in ("ideas", "tag"):
                asks[k] = "The user's note: " + why
        # 27 Nov: is the email she answers in our files at all? (Saral's automated invite / campaign emails are not)
        with_ours = {t["thread_id"] for t, m in allm if m["ours"]}
        no_ours = [t for t in th if t["thread_id"] not in with_ours]
        reply_missing = (reply_thread.get("subject") or "(no subject)") if (new and reply_thread in no_ours) else ""
        told = "code_note" in already and "code_note" not in force_blocks
        if case == "affiliate" and told:
            case = "affiliate_told"          # she already got the code note from us: don't repeat it (24 Nov)
        o = orders.get(cid, {})
        delivered = (o.get("order_status") or "").lower() == "delivered"
        first = (c["name"] or "").split()[0] if c["name"].strip() else ""
        pack.append({
            "creator_id": cid, "email": em, "handle": c["handle"].strip().lstrip("@") or em.split("@")[0], "first_name": first,
            "name": c["name"], "our_status": status, "saral_stage": stage, "sathi": sathi.get(cid, ""),
            "case": case, "vip": cid in vip, "delivered": delivered,
            "products": o.get("products", "") or c.get("product_sent", ""), "order_status": o.get("order_status", ""),
            "delivered_at": o.get("delivered_at", ""), "notes": clean_notes(c.get("notes")),
            "thread_id": reply_thread["thread_id"], "thread_url": reply_thread["thread_url"],
            "saral_profile": (c.get("saral_profile") or "").strip(),
            "ig": f"https://www.instagram.com/{c['handle'].strip().lstrip('@')}/" if c["handle"].strip() else "",
            "our_last": ({"date": msgs[last_ours][1]["date"], "text": msgs[last_ours][1]["text"][:1800]} if last_ours >= 0 else None),
            "her_new": [{"date": m["date"], "text": m["text"][:2500]} for _, m in new],
            "unanswered_elsewhere": elsewhere,
            "note": note,
            # 26 Nov: full history of ALL her threads
            "emails": all_emails, "threads_n": len(th), "messages_n": len(allm), "cache_age_h": round(cache_age, 1),
            "already": already, "asks": asks, "facts": facts,
            "force": force_blocks, "suppress": suppress_blocks, "reply_to_missing": reply_missing, "campaign": campaign_src or "",
            "campaign_check": campaign_check, "campaign_emails": sum(1 for _, m in allm if m.get("campaign")),
            "our_last_other_thread": bool(new and last_ours >= 0 and msgs[last_ours][0]["thread_id"] != reply_thread["thread_id"]),
            "history": history(allm, {mid(m) for _, m in new} | ({mid(msgs[last_ours][1])} if last_ours >= 0 else set()),
                               len(th) > 1),
        })
    if hist_only:
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "draft_pack.json").write_text(json.dumps({"built": dt.datetime.now(IST).isoformat(timespec="seconds"),
                                                      "creators": pack, "skipped": skipped}, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = [f"# Drafting brief ({len(pack)} creators)\n"]
    for p in pack:
        lines.append(f"## {p['creator_id']} | {p['first_name'] or p['handle']} (@{p['handle']}) | CASE: {p['case']}"
                     f"{' | VIP' if p['vip'] else ''}")
        lines.append(f"status {p['our_status']} | Saral {p['saral_stage']} | Sathi {p['sathi'] or '-'} | order {p['order_status'] or '-'}"
                     f"{' ' + p['delivered_at'] if p['delivered_at'] else ''} | products: {p['products'] or '-'}")
        if p["notes"]:
            lines.append(f"notes: {p['notes']}")
        if p.get("note"):
            lines.append(f"THE USER'S INSTRUCTIONS FOR THIS MESSAGE (follow exactly): {p['note']}")
        if not p["her_new"]:
            lines.append("(We wrote last: this is a NEW message from us, not a reply to her.)")
        al, asks = p["already"], p["asks"]
        told = [g for k, g in al.items() if k not in ("ideas_offered", "ideas_nolink")]
        if told:
            lines.append("ALREADY TOLD HER (our sent emails, all her threads; don't say again unless she asks now):")
            for g in told:
                lines.append(f"- {g['label']}: {d(g['date'])}{' (x' + str(g['times']) + ')' if g['times'] > 1 else ''}"
                             + (f" [{g['source']}]" if g.get("source") else "")
                             + (f" \"{g['quote']}\"" if g.get("show") and g["quote"] else ""))
        if "ideas" in p["suppress"]:
            lines.append("  (the user's note: no ideas link in this email. The script adds none; don't write one.)")
        elif "ideas_link" in al and "ideas" not in asks:
            lines.append("  (No ideas-link line: she has it. Only if she clearly needs it again: \"resend_ideas\": true.)")
        elif "ideas_link" in al:
            lines.append(f"  (Ideas link wanted again: \"{asks['ideas']}\" -> the script adds the ideas-link line; your text "
                         "can point to it, without the URL.)")
        if "tag" in al and "tag" in asks:
            lines.append(f"  (Tagging wanted again: \"{asks['tag']}\" -> answering it again is right.)")
        elif "tag" not in al and "tag" in asks:
            lines.append(f"  (She asks how to tag: \"{asks['tag']}\" -> give the handle @glootgirl, or set "
                         "\"include_tag_tip\": true and the script adds the approved tagging tip.)")
        if "code_note" in p["force"]:
            lines.append("  (the user's note asks for the code note / apology: the script adds it even if she had it.)")
        if "ideas_offered" in al:
            lines.append(f"OPEN: on {d(al['ideas_offered']['date'])} we offered/promised content ideas and never sent them "
                         f"(\"{al['ideas_offered']['quote']}\"). The script's ideas-link line delivers them now; "
                         "you may say 'as promised' in one short line.")
        if p["facts"]:
            lines.append("TERMS AND PROMISES IN OUR EMAILS (full sentences; never contradict; open promise you can't fulfil -> checks):")
            for x in p["facts"]:
                lines.append(f"- {d(x['date'])}{' outreach' if x['outreach'] else ''}{' (x' + str(x['times']) + ')' if x['times'] > 1 else ''}: {x['text']}")
        if p["history"]:
            lines.append(f"HISTORY before the messages below ({p['messages_n']} messages, {p['threads_n']} thread(s), "
                         "oldest first, shortened):")
            lines += p["history"]
        if p["campaign_check"]:
            lines.append(f"NOTE: {p['campaign_check']}. Don't assume either way; it is on the card's checks for the user.")
        if p["reply_to_missing"]:
            lines.append(f"NOTE: her new message is a reply in the thread '{p['reply_to_missing']}', and {NO_OURS_NOTE}. "
                         "You are NOT seeing the email she answers: don't guess what it said; answer what she wrote and "
                         "put what you had to assume in checks."
                         + (f" Known about it (the user): she is in the {p['campaign'].split(' - ')[0]}; that email already has "
                            "the Black Friday code note and the ideas link." if p["campaign"] else ""))
        if p["cache_age_h"] > 12:
            lines.append(f"(Her thread file was read {p['cache_age_h']:.0f} h ago: anything sent since is not visible here.)")
        if p["our_last"]:
            lines.append(f"OUR LAST EMAIL{' (in ANOTHER thread, not the one she replies in)' if p['our_last_other_thread'] else ''} "
                         f"({dts(p['our_last']['date'])}):\n> " + p["our_last"]["text"].replace("\n", "\n> "))
        for m in p["her_new"]:
            lines.append(f"HER ({dts(m['date'])}):\n> " + m["text"].replace("\n", "\n> "))
        if p.get("unanswered_elsewhere"):
            lines.append("ALSO UNANSWERED IN HER OTHER THREADS (answer these too, in this same email; skip only if the "
                         "reply above already covers them or they are duplicates):")
            for m in p["unanswered_elsewhere"]:
                lines.append(f"HER in '{m['subject']}' ({dts(m['date'])}):\n> "
                             + m["text"].replace("\n", "\n> "))
        lines.append("")
    if skipped:
        lines.append("## Skipped\n" + "\n".join(f"- {s}" for s in skipped))
    (out_dir / "draft_brief.md").write_text("\n".join(lines), encoding="utf-8")
    from collections import Counter
    print(f"PACK {len(pack)} creators {dict(Counter(p['case'] for p in pack))} | skipped {len(skipped)}")
    for s in skipped:
        print("  skip", s)
    for p in pack:
        sk = [g["label"].split(" (")[0] for k, g in p["already"].items() if k not in ("ideas_offered", "ideas_nolink", "tag_ask")]
        print(f"  {p['creator_id']} {p['email']}: {p['messages_n']} msgs / {p['threads_n']} thread(s)"
              f"{' | already told: ' + ', '.join(sk) if sk else ''}{' | she asks: ' + ', '.join(p['asks']) if p['asks'] else ''}")
    print(f"brief: {out_dir / 'draft_brief.md'} ({len(chr(10).join(lines))} chars)")


if __name__ == "__main__":
    main()
