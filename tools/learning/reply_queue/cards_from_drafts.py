"""CARD BUILDER (the user 24 Nov 2026: one-shot drafting). Turns the communication agent's ONE answer (JSON) into reply
cards. The agent writes only the PERSONAL part of each option; this script adds the greeting, the approved fixed blocks
(knowledge/templates/reply-blocks.json: code note, story ideas, close, sign-off) and every data field from
tools/learning/output/draft_pack.json. Then: older open cards of the same creator are closed as superseded, the new
cards are stamped (stamp_check.py restamp) and the app page is rebuilt.

Agent answer format (a JSON file):
  [{"creator_id": "C123", "options": [{"label": "...", "text": "..."}, x3], "checks": ["..."]}, ...]
  "text" = what goes between "Hi <name>," and the fixed blocks (no greeting, no code note, no story line, no sign-off).

  python cards_from_drafts.py <answer.json>            dry run: prints the assembled option A of each card
  python cards_from_drafts.py <answer.json> --apply    writes the cards + closes superseded + restamps + rebuilds
  python cards_from_drafts.py <answer.json> --pack <draft_pack.json>    dry run against another pack file (tests)

NO REPEATS (the user 26 Nov): draft_pack.py reads ALL her threads and records what our sent emails already gave her
(pack "already") and what she asks now (pack "asks"). A fixed block she already got is NOT added again (ideas link,
code note), unless she asks about it in her new message. A paragraph of the agent's text that only repeats the tagging
tip she already has is dropped the same way. Overrides (27 Nov): The user's --note (pack "force" / "suppress") and the
drafting agent's flags in its answer ("resend_ideas": true, "include_tag_tip": true) win over a skip, and are noted. Every skip / repeat is written to the card's checks list (shown above the
draft, never inside the email text: R-11).
"""
import json, re, subprocess, sys, pathlib, datetime as dt
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "tools" / "learning" / "output"
CARDS = ROOT / "tools" / "order_status" / "recent_replies"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NL2 = chr(10) * 2
STAGE_LABEL = {"affiliate_active": "Active affiliate", "affiliate_invited": "INVITED", "posted": "Posted"}


EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐❤️]")
SORRY = "\U0001F648"


def clean(text):
    """The user 24 Nov: the ONLY emoji allowed is the sorry one. Others are removed (and reported)."""
    # an emoji ending a sentence before the next one ("well done 🎉 Thank") becomes "!" so the punctuation stays right
    out = re.sub("(?<=[A-Za-z])[ \t]*(?:(?!" + SORRY + ")" + EMOJI.pattern + ")+(?=[ \t]+[A-Z]|[ \t]*\n|[ \t]*$)", "!", text)
    out = re.sub(r"([.!?,:;])!", lambda m: m.group(1), out)
    out = EMOJI.sub(lambda m: m.group(0) if m.group(0) == SORRY else "", out)
    out = re.sub(r"[ \t]+\n", "\n", re.sub(r" {2,}", " ", out))
    return re.sub(r"[ \t]+$", "", out, flags=re.M), out != text


def day(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(IST).strftime("%d %b").lstrip("0")
    except Exception:
        return "?"


def words(t):
    return set(re.findall(r"[a-z0-9%@]+", t.lower()))


def assemble(p, text, b, notes=None, flags=None):
    """Returns the email text. `notes` (a list) collects what was skipped / repeated and why (for the checks list).
    `flags` = the drafting agent's overrides for this creator: resend_ideas, include_tag_tip."""
    notes = notes if notes is not None else []
    flags = flags or {}
    al, asks = p.get("already") or {}, dict(p.get("asks") or {})
    force, suppress = p.get("force") or {}, p.get("suppress") or {}
    if flags.get("resend_ideas") and "ideas" not in asks:
        asks["ideas"] = "the drafting agent set resend_ideas"
    if flags.get("include_tag_tip") and "tag" not in asks:
        asks["tag"] = "the drafting agent set include_tag_tip"

    def note(x):
        if x not in notes:
            notes.append(x)

    def when(key):
        g = al[key]
        if g.get("how") == "campaign":             # 27 Nov: Saral's automated campaign invite, not in the thread file
            return f"{day(g['date'])} through the {g['quote']}"
        return (f"{day(g['date'])}{' and ' + str(g['times'] - 1) + ' time(s) before' if g.get('times', 1) > 1 else ''} (\"{g['quote']}\")"
                + (f" [{g['source']}]" if g.get("source") else ""))
    k = b["blocks"]
    commission = k["commission_vip"] if p["vip"] else k["commission_normal"]
    parts = [f"Hi {p['first_name'] or p['handle']},"]
    closer = None                                   # R-19: the agent's closing line, put back LAST
    covered = "switched off" in text or "codes are off" in text or "codes are disabled" in text   # answer already explains codes
    if p["case"] == "code" and not covered:
        parts.append(k["code_open"].format(commission=commission))
        if "code_note" in al:
            note(f"REPEAT, CHECK: the code apology block is in this draft because she asks about her code again "
                 f"(\"{asks.get('code', '')}\"), but she already got the code note on {when('code_note')}. "
                 "Shorten or remove the block if the full apology reads as a repeat.")
    if p.get("reply_to_missing"):
        note(f"CHECK: she replies in the thread '{p['reply_to_missing']}', and no email from us is saved in that thread "
             "(Saral's automated invite / campaign email is not in our files). The draft was written WITHOUT seeing the "
             "email she answers: open the thread in Saral before sending.")
    if p.get("campaign_check"):
        note("CHECK: " + p["campaign_check"] + ". Nothing was skipped because of the campaign.")
    if "ideas_nolink" in al and "ideas_link" not in al:
        note(f"CHECK: our email of {when('ideas_nolink')} talks about ideas but has no ideas link in it. So she is treated "
             "as NOT having the link yet.")
    if p["case"] == "affiliate_told" and "code_note" in al:
        note(f"NOT REPEATED: code note / apology. She already got it on {when('code_note')} and doesn't ask about her code.")
    if "tag" in al and "tag" not in asks and text.strip():      # agent text repeating the tagging tip she already has
        tw, keep = words(k["tag_tip"]), []
        for para in text.strip().split(NL2):
            w = words(para)
            if "tag_tip" in al and len(w) >= 12 and len(w & tw) / len(w) > 0.7:
                note(f"NOT REPEATED: a paragraph of the draft that only repeated the tagging tip was removed. "
                     f"She already got the tip on {when('tag_tip')}.")
                continue
            keep.append(para)
        text = NL2.join(keep)
        if re.search(r"glootgirl|\btag us\b", text, re.I):
            note(f"REPEAT, CHECK: the draft mentions tagging @glootgirl again, and we already told her on {when('tag')}. "
                 "She doesn't ask about tagging; remove the line if it isn't needed.")
    elif "tag" in al and "tag" in asks and re.search(r"glootgirl|\btag us\b", text, re.I):
        note(f"Tagging is explained again on purpose: she asks (\"{asks['tag']}\"). First told on {when('tag')}.")
    if text.strip():
        blocks_now = " ".join(parts)
        bw = set(re.findall(r"[a-z0-9%]+", blocks_now.lower()))
        keep = []
        for para in text.strip().split(NL2):          # drop a paragraph that only repeats a fixed block (25 Nov)
            w = set(re.findall(r"[a-z0-9%]+", para.lower()))
            if len(w) >= 20 and len(w & bw) / len(w) > 0.75:
                continue
            keep.append(para)
        # R-19 (the user 27 Nov): exactly ONE closing line, always LAST before the sign-off. The agent's last short paragraph
        # is its closer: hold it back so the fixed blocks (ideas link, tag tip, code note) go in above it.
        if len(keep) > 1:
            last = keep[-1].strip()
            if len(last) <= 170 and "http" not in last and len(re.findall(r"[.!?](?:\s|$)", last)) <= 2:
                closer = last
                keep = keep[:-1]
        if keep:
            parts.append(NL2.join(keep))
    if p["case"] == "affiliate" and not covered:
        if "code_note" in al and "code_note" in force:
            parts.append(k["code_later"].format(commission=commission))
            note(f"Code note / apology added AGAIN because of your note (\"{force['code_note']}\"). She already got it on {when('code_note')}.")
        elif "code_note" in al:                        # 27 Nov safety net: never repeat the BF apology she already got
            note(f"NOT REPEATED: code note / apology. She already got it on {when('code_note')}.")
        else:
            parts.append(k["code_later"].format(commission=commission))
    if flags.get("include_tag_tip") or ("tag" in force and not re.search(r"glootgirl", text, re.I)):
        if not re.search(r"thanks for the PR", " ".join(parts), re.I):
            parts.append(k["tag_tip"])
            note("Tagging tip block added: " + ("the drafting agent set include_tag_tip" if flags.get("include_tag_tip")
                                                 else f"your note (\"{force['tag']}\")")
                 + (f". She already got the tip on {when('tag_tip')}." if "tag_tip" in al else "."))
    has_link = bool(re.search(r"gloot(ideas|test)\.pages\.dev", text))
    if "ideas" in suppress:
        note(f"Ideas link NOT added: your note (\"{suppress['ideas']}\").")
    elif "ideas_link" in al and "ideas" not in asks:  # she already has the ideas link and doesn't ask: no repeat (26 Nov)
        if has_link:
            note(f"REPEAT, CHECK: the draft text itself gives the ideas link again; she already got it on "
                 f"{when('ideas_link')} and doesn't ask for it.")
        else:
            note(f"NOT REPEATED: content-ideas link. She already got it on {when('ideas_link')}"
                 f"{' (matched by wording: the saved thread has no URL)' if al['ideas_link'].get('how') == 'wording' else ''}"
                 ". Add it back by hand only if you want to send it again.")
    elif not has_link:                              # the ideas page is linked once per email (24 Nov)
        if "ideas_link" in al:
            note(f"Ideas link added AGAIN on purpose: {'she asks (' if not asks['ideas'].startswith(('the user', 'the drafting')) else '('}"
                 f"\"{asks['ideas']}\"). Last sent on {when('ideas_link')}.")
        elif "ideas_offered" in al:
            note(f"Ideas link added: this delivers the content ideas we offered on {day(al['ideas_offered']['date'])} "
                 f"(\"{al['ideas_offered']['quote']}\").")
        if p["case"] != "other":
            parts.append(k["story_ideas"])                       # ambassadors: Black Friday story ideas
        else:                                                    # not an ambassador yet: no Black Friday line (25 Nov)
            parts.append(k.get("story_ideas_other", k["story_ideas"]) if p["delivered"] else k["story_ideas_preship"])
    # R-19: one closer. With the code apology in the email, "thank you for being so understanding" IS the closer.
    apology = any(x in parts for x in (k["code_open"].format(commission=commission), k["code_later"].format(commission=commission)))
    if p["case"] in ("code", "affiliate") and apology:
        parts.append(k["close_code"])
        if closer:
            note(f"R-19: one closing line only, so the draft's own closer (\"{closer}\") was left out; the apology's "
                 f"\"{k['close_code']}\" closes the email.")
    elif closer:
        tri = lambda s: {" ".join(x) for x in zip(*[re.findall(r"[a-z']+", s.lower())[i:] for i in range(3)])}
        echo = tri(closer) & tri(" ".join(parts[1:]))
        if echo:
            note(f"CHECK (R-19): the closing line repeats words from earlier in the email (\"{sorted(echo)[0]}\"). Change one of them.")
        parts.append(closer)
    else:
        note("CHECK (R-19): this draft has no closing line before \"Best, Gigi\". Add one that fits where she is.")
    parts.append(k["signoff"])
    return "\n\n".join(parts)


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    apply = "--apply" in a
    b = json.loads((ROOT / "knowledge" / "templates" / "reply-blocks.json").read_text(encoding="utf-8"))
    if apply and not b.get("approved"):
        sys.exit("STOP: reply-blocks.json is not approved by the user yet (approved: false)")
    if dt.date.today().isoformat() > b.get("valid_until", "9999"):
        sys.exit(f"STOP: reply-blocks.json was valid until {b['valid_until']} (BF code note) - update the blocks first")
    pack_file = pathlib.Path(a[a.index("--pack") + 1]) if "--pack" in a else OUT / "draft_pack.json"
    if apply and "--pack" in a:
        sys.exit("STOP: --pack is for dry runs only")
    pack = {p["creator_id"]: p for p in json.loads(pack_file.read_text(encoding="utf-8"))["creators"]}
    ans = json.loads(pathlib.Path(a[0]).read_text(encoding="utf-8"))
    now = dt.datetime.now(IST)
    tag = now.strftime("%d%b").lower().lstrip("0")
    written, problems = [], []
    for d in ans:
        p = pack.get(d.get("creator_id"))
        opts = d.get("options") or []
        if not p:
            problems.append(f"{d.get('creator_id')}: not in the drafting pack"); continue
        if len(opts) != 3:
            problems.append(f"{p['creator_id']}: {len(opts)} options (need 3)"); continue
        # 24 Nov: the sorry emoji is only for the Black Friday apology cards (code / affiliate cases)
        cleaned = [clean(o["text"]) if p["case"] in ("code", "affiliate") else (o["text"], False) for o in opts]
        if any(c[1] for c in cleaned):
            problems.append(f"{p['creator_id']}: removed emoji other than the sorry one (fixed, card still written)")
        per = [[], [], []]                         # what was skipped / repeated and why -> checks (never in the text)
        flags = {k: bool(d.get(k)) for k in ("resend_ideas", "include_tag_tip")}
        bodies = [assemble(p, c[0], b, per[i], flags) for i, c in enumerate(cleaned)]
        auto = []
        for n in dict.fromkeys(x for lst in per for x in lst):
            inn = [i for i in range(3) if n in per[i]]
            auto.append(n if len(inn) == 3 else f"Option {'/'.join('ABC'[i] for i in inn)} only: {n}")
        bad = [i for i, t in enumerate(bodies) if "[CHECK" in t or "{" in t]
        if bad:
            problems.append(f"{p['creator_id']}: placeholder/[CHECK] in option(s) {bad}"); continue
        her = p["her_new"][-1] if p["her_new"] else {"date": (p["our_last"] or {}).get("date") or now.isoformat(), "text": "(new message from us)"}
        her = {**her, "date": her.get("date") or now.isoformat()}          # older thread files: a message without a date
        card = {
            "handle": p["handle"], "creator_id": p["creator_id"], "first_name": p["first_name"], "email": p["email"],
            "draft_id": f"D-{now:%Y%m%d}-RR-{p['handle']}", "stage_label": STAGE_LABEL.get(p["our_status"], p["saral_stage"].title()),
            "her_date": dt.datetime.fromisoformat(her["date"].replace("Z", "+00:00")).astimezone(IST).strftime("%Y-%m-%dT%H:%M"),
            "thread_url": p["thread_url"], "saral_profile": p["saral_profile"], "ig": p["ig"],
            "products": p["products"], "last_msg": her["text"][:300],
            "body": bodies[0], "a_label": opts[0]["label"], "body_b": bodies[1], "b_label": opts[1]["label"],
            "body_c": bodies[2], "c_label": opts[2]["label"], "checks": (d.get("checks") or []) + auto,
            "status_after": f"{p['our_status']} (no change)", "case": p["case"],
            "written_by": "communication (one-shot) + cards_from_drafts.py", "written_at": now.date().isoformat(),
            "drafted_at": now.isoformat(timespec="seconds"),
        }
        written.append((p, card))
    print(f"{'APPLY' if apply else 'DRY RUN'}: {len(written)} card(s), {len(problems)} problem(s)")
    for x in problems:
        print("  PROBLEM", x)
    if not apply:
        for p, c in written[:40]:
            print(f"\n===== {p['creator_id']} @{p['handle']} [{p['case']}] option A ({c['a_label']}) =====\n{c['body']}")
            if c["checks"]:
                print("--- checks (shown above the draft) ---\n" + "\n".join(f"  * {x}" for x in c["checks"]))
        return
    for p, card in written:
        stem = f"{p['handle']}__{tag}"
        k = 2
        while (CARDS / f"{stem}.json").exists() and (json.loads((CARDS / f"{stem}.json").read_text(encoding="utf-8")).get("sent") or json.loads((CARDS / f"{stem}.json").read_text(encoding="utf-8")).get("archived")):
            stem = f"{p['handle']}__{tag}_{k}"; k += 1           # never overwrite a card that was already sent today
        (CARDS / f"{stem}.json").write_text(json.dumps(card, indent=1, ensure_ascii=False), encoding="utf-8")
        for old in CARDS.glob(f"{p['handle']}*.json"):           # one open card per creator
            if old.stem == stem or not (old.stem == p["handle"] or old.stem.startswith(p["handle"] + "__")):
                continue
            od = json.loads(old.read_text(encoding="utf-8"))
            if not od.get("sent") and not od.get("archived"):
                rec = {"at": now.isoformat(timespec="seconds"), "how": f"Superseded: redrafted as {stem}.json"}
                od["sent"] = rec
                od["archived"] = rec                               # the page hides a card only by "archived" (25 Nov)
                old.write_text(json.dumps(od, indent=1, ensure_ascii=False), encoding="utf-8")
        subprocess.run([sys.executable, str(HERE / "stamp_check.py"), "restamp", "recent_replies", stem],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    subprocess.run([sys.executable, str(HERE / "posted_tab.py"), str(HERE / "reply-queue.html"), str(HERE / "reply-queue.html")],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(f"WROTE {len(written)} card(s) to {CARDS}, superseded older open cards, restamped, page rebuilt (reload the app)")


if __name__ == "__main__":
    main()
