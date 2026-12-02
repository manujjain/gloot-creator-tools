"""BACKGROUND DRAFT WORKER (the user 24 Nov 2026: requests from the local app start instantly, without the main chat).
The local app server starts this script when the user clicks "Write reply" (draft) or "Quick edit" (quick). It runs one
job at a time (lock file) and never sends anything, never writes Saral or the online sheet.

  python draft_worker.py draft a@b.com [c@d.com ...]
      1. reads her thread(s) live: read_fast.py --emails (read-only, guarded, flags checked)
      2. draft_pack.py --emails -> tools/learning/output/draft_brief.md
      3. headless Claude as the COMMUNICATION agent, one shot: reads ONLY style-rules.md + the brief, writes ONLY the
         answer file (tools: Read + that one file)
      4. cards_from_drafts.py <answer> --apply -> cards (approved fixed blocks), superseded closed, restamped, page rebuilt
  python draft_worker.py followup a@b.com [c@d.com ...] [--out <folder>]        (the user 27 Nov: follow-ups without the main chat)
      delivered creators who have not posted and did not write last. Same live read, then followup_pack.py builds the
      brief (her full history from draft_pack.py --history, the approved "Onboarded: three versions" format, the model
      card, product facts for HER products), ONE headless Claude call, and the card goes to
      tools/order_status/followups/ (stamped, page rebuilt). --out <folder> = DRY RUN: the card is written to that
      folder only, no job record, no stamp, no page rebuild.
  python draft_worker.py quick <folder> <handle> <A|B|C> "<the user's exact words>"
      headless Claude (communication agent) rewrites that one option per his words -> revise.py (old text kept, logged)
  python draft_worker.py redraft "<folder>/<handle> | <why>" [...]                (Round 1, 27 Nov: Refresh's CHANGED lines)
      one live read + one drafting call (the draft path). She wrote last -> new card (old one superseded). We wrote last
      after the draft ("You replied") -> card archived "Replied directly in Saral (caught by stamp check; text from live
      thread)" + our sent text. "She posted…" alone -> nothing (no manual invite drafts since 23 Nov).
  python draft_worker.py detailed <folder> <stem> "<the user's exact words>" [--out <folder>]   (Round 1: Detailed button)
      communication agent in REVISE mode rewrites the card's options per his words; old text kept in revisions
      (mode detailed), edit-log.md line, page rebuilt. --out = DRY RUN (revised card to that folder only).
  --wait <seconds>: wait that long for the worker lock (batch jobs from the app). Model: --model opus (env GLOOT_WORKER_MODEL).

Every job is logged to tools/learning/reply_queue/local_app/queue/worker_jobs.jsonl ({id, kind, args, status, msg}).
Exit 0 = done. Non-zero = failed (msg says why). Writes the job record at start ("running") and end.
"""
import datetime as dt, json, os, pathlib, subprocess, sys, time, uuid
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "tools" / "learning" / "output"
QDIR = HERE / "local_app" / "queue"
JOBS = QDIR / "worker_jobs.jsonl"
LOCK = QDIR / "worker.lock"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PY = sys.executable
import shutil
CLAUDE = os.environ.get("CLAUDE_BIN") or shutil.which("claude.cmd") or shutil.which("claude") or "claude"
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def now():
    return dt.datetime.now(IST).isoformat(timespec="seconds")


def log(rec):
    QDIR.mkdir(parents=True, exist_ok=True)
    with JOBS.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**rec, "at": now()}, ensure_ascii=False) + "\n")


def run(args, timeout, stdin=None):
    r = subprocess.run(args, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, env=ENV, creationflags=NOWIN, input=stdin)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# Round 1 (the user 27 Nov): the worker's Claude model is pinned to Opus ("opus" = the Claude Code alias for the latest
# Opus, checked with `claude --help` / a test call on CLI 2.1.316). Override with env GLOOT_WORKER_MODEL (alias or full name).
MODEL = (os.environ.get("GLOOT_WORKER_MODEL") or "opus").strip()


def claude(prompt, write_file, timeout=600):
    rel = pathlib.Path(write_file).resolve().relative_to(ROOT).as_posix()
    # prompt goes in on stdin (no quoting problems through claude.cmd on Windows)
    args = [CLAUDE, "-p", "--agent", "communication", "--model", MODEL, "--output-format", "text",
            "--permission-mode", "dontAsk", "--allowedTools", "Read", f"Write({rel})", f"Edit({rel})"]
    return run(args, timeout, stdin=prompt)


def lock(wait=600, beat=None):
    t0 = time.time()
    for i in range(wait):                                  # wait up to 10 min for the previous job (follow-ups: 25 min; batches: --wait)
        try:
            fd = os.open(str(LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode()); os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - LOCK.stat().st_mtime > 1800:  # stale lock (crashed job): take it over
                    LOCK.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if beat and i and i % 600 == 0:                # long wait (batch jobs): fresh "waiting" record, so the app never calls it stale
                beat(round(time.time() - t0))
            time.sleep(1)
    return False


def draft(emails, jid):
    code, out = run([PY, str(ROOT / "tools/learning/read_fast.py"), "--emails", *emails], 300)
    if code != 0 or "verifier OK" not in out:
        return False, "Saral read failed: " + (out.strip().splitlines() or ["?"])[-1][:200]
    code, out = run([PY, str(HERE / "draft_pack.py"), "--emails", *emails] + (["--force", "--note", NOTE] if NOTE else []), 120)
    if code != 0:
        return False, "pack failed: " + out.strip()[-200:]
    pack = json.loads((OUT / "draft_pack.json").read_text(encoding="utf-8"))
    if not pack["creators"]:
        return True, "Nothing to draft: " + "; ".join(pack["skipped"])[:300]   # e.g. we wrote last: not a failure
    ans = OUT / f"draft_answer_{jid}.json"
    prompt = (
        "ONE-SHOT DRAFTING (background worker for the user's local app). Read ONLY these three files, nothing else:\n"
        "1. knowledge/style/style-rules.md\n2. knowledge/rules/ambassador-facts.md\n3. tools/learning/output/draft_brief.md\n"
        f"Then write the drafts for EVERY creator in the brief with ONE Write to {ans.relative_to(ROOT).as_posix()} "
        "(no other files).\nFORMAT: JSON array [{\"creator_id\": \"C123\", \"options\": [{\"label\": \"2-4 words\", "
        "\"text\": \"...\"} x3], \"checks\": [\"...\"]}] (optional per creator, only when really needed: "
        "\"resend_ideas\": true = add the ideas-link line although she already has it; \"include_tag_tip\": true = add "
        "the approved tagging-tip block)\n"
        "- Exactly 3 genuinely different options per creator.\n"
        "- text = ONLY the personal part. Do NOT write the greeting, the discount-code note, the story-ideas line, the "
        "closing thank-you or the sign-off: a script adds them. CASE code: the code apology comes first (script), your "
        "text follows (answer anything else, or one warm line). CASE affiliate: your text first (answer what she wrote, "
        "no apology opening), then the script adds the code note. CASE other (not an affiliate yet): your text is the "
        "whole reply body (no affiliate pitch, no code note).\n"
        "- The brief gives each creator's FULL HISTORY (all her threads). ALREADY TOLD HER = points she already has: do "
        "not say them again unless her new message asks about it. TERMS AND PROMISES IN OUR EMAILS = what we offered or "
        "promised her (commission %, paid/free, products, dates): never contradict them; an open promise you can't "
        "fulfil from the brief goes in checks. If the brief says you are not seeing the email she answers, don't "
        "guess its content.\n"
        "- the user's style (Gigi). For CASE code/affiliate use no emoji at all. No [CHECK] or placeholders in text; "
        "open questions go in checks. Never promise anything not in the brief or the rules.\nReply: done.")
    code, out = claude(prompt, ans)
    if not ans.exists():
        return False, "drafting failed: " + (out.strip().splitlines() or ["no answer file"])[-1][:200]
    code, out = run([PY, str(HERE / "cards_from_drafts.py"), str(ans), "--apply"], 300)
    if code != 0 or "WROTE" not in out:
        return False, "card build failed: " + out.strip()[-300:]
    probs = [l.strip() for l in out.splitlines() if "PROBLEM" in l]
    names = ", ".join(f"{p['first_name'] or p['handle']} ({p['creator_id']})" for p in pack["creators"])
    return True, f"Card(s) ready: {names}" + (f" | notes: {'; '.join(probs)}" if probs else "") + \
        (f" | skipped: {'; '.join(pack['skipped'])}" if pack["skipped"] else "")


def followup(emails, jid, out_dir=None):
    """Follow-up cards for delivered creators without a post (followup_pack.py). out_dir = dry run folder."""
    sys.path.insert(0, str(HERE))
    import followup_pack as fp
    t0 = time.time()
    code, out = run([PY, str(ROOT / "tools/learning/read_fast.py"), "--emails", *emails], 300)
    if code != 0 or "verifier OK" not in out:
        return False, "Saral read failed: " + (out.strip().splitlines() or ["?"])[-1][:200]
    t1 = time.time()
    work = pathlib.Path(out_dir) if out_dir else OUT
    pack = fp.build(emails, work)
    if not pack["creators"]:
        return True, "Nothing to draft: " + "; ".join(pack["skipped"])[:300]
    ans = OUT / f"followup_answer_{jid}.json"                    # under the project: the agent may write only this file
    brief = OUT / f"followup_brief_{jid}.md"
    brief.write_text((work / "followup_brief.md").read_text(encoding="utf-8"), encoding="utf-8")
    code, out = claude(fp.PROMPT.format(brief=brief.relative_to(ROOT).as_posix(), answer=ans.relative_to(ROOT).as_posix()), ans,
                       timeout=min(1200, 480 + 120 * len(pack["creators"])))
    t2 = time.time()
    if not ans.exists():
        brief.unlink(missing_ok=True)
        return False, "drafting failed: " + (out.strip().splitlines() or ["no answer file"])[-1][:200]
    written, problems = fp.cards(pack, ans, out_dir)
    if out_dir:
        (work / "followup_answer.json").write_text(ans.read_text(encoding="utf-8"), encoding="utf-8")
        ans.unlink(missing_ok=True)
    else:
        for p, f in written:
            run([PY, str(HERE / "stamp_check.py"), "restamp", "followups", f.stem], 120)
        if written:
            run([PY, str(HERE / "posted_tab.py"), str(HERE / "reply-queue.html"), str(HERE / "reply-queue.html")], 300)
    brief.unlink(missing_ok=True)
    names = ", ".join(f"{p['first_name']} ({p['creator_id']}, follow-up {p['followup_n']})" for p, _ in written)
    times = f" | read {t1 - t0:.0f}s, draft {t2 - t1:.0f}s, total {time.time() - t0:.0f}s"
    tail = (f" | problems: {'; '.join(problems)}" if problems else "") + (f" | skipped: {'; '.join(pack['skipped'])}" if pack["skipped"] else "")
    if not written:
        return False, "no follow-up card written" + tail
    return True, ("DRY RUN, card(s) in " + str(out_dir) + ": " if out_dir else "Follow-up card(s) ready: ") + names + tail + times


def quick(folder, handle, box, words, jid):
    key = {"A": "body", "B": "body_b", "C": "body_c", "D": "body_d"}[box]
    card = json.loads((ROOT / "tools/order_status" / folder / f"{handle}.json").read_text(encoding="utf-8"))
    src = OUT / f"quick_{jid}.txt"
    (OUT / f"quick_{jid}_in.json").write_text(json.dumps({"words": words, "text": card.get(key, ""),
                                                          "first_name": card.get("first_name", ""),
                                                          "last_msg": card.get("last_msg", "")}, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
    prompt = (
        f"QUICK EDIT (background worker for the user's local app). Read ONLY tools/learning/output/quick_{jid}_in.json "
        "(the current email text, the user's exact words, her last message) and knowledge/style/style-rules.md. Apply "
        "The user's words to the email text as a minimal edit: change only what he asked, keep everything else word for "
        f"word. Write ONLY the full new email text (plain text, nothing else) with ONE Write to {src.relative_to(ROOT).as_posix()}. "
        "Reply: done.")
    code, out = claude(prompt, src, timeout=300)
    if not src.exists() or not src.read_text(encoding="utf-8").strip():
        return False, "quick edit failed: " + (out.strip().splitlines() or ["no text"])[-1][:200]
    if card.get("case") in ("code", "affiliate"):            # BF apology cards: only the sorry emoji (the user 24 Nov)
        sys.path.insert(0, str(HERE))
        from cards_from_drafts import clean
        src.write_text(clean(src.read_text(encoding="utf-8"))[0], encoding="utf-8")
    code, out = run([PY, str(HERE / "revise.py"), folder, handle, box, str(src), words], 120)
    if code != 0:
        return False, "revise failed: " + out.strip()[-200:]
    return True, f"Quick edit applied to {card.get('first_name') or handle} option {box}"


# ---- Round 1 (the user 27 Nov): routine drafting from Refresh / Check this one / Detailed goes to this worker ----
OS_DIR = ROOT / "tools" / "order_status"
CARD_FOLDERS = ("recent_replies", "conv_replies", "followups", "invites", "to_review")
HOW_SARAL_LIVE = "Replied directly in Saral (caught by stamp check; text from live thread)"   # the main chat's wording for these
NO_INVITE = "she posted: no invite draft (23 Nov rule: invites go out via 'generate codes' + Saral's campaign)"


def _open_card(folder, handle, base=None):
    """folder + card handle (r['handle'], as refresh.py prints it) or file stem -> (path, record) of the OPEN card, else None."""
    if folder not in CARD_FOLDERS:
        return None
    for f in sorted(((base or OS_DIR) / folder).glob("*.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(r, dict) and not r.get("archived") and (r.get("handle") == handle or f.stem == handle):
            return f, r
    return None


def _iso(s):
    try:
        d = dt.datetime.fromisoformat(str(s or "").replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=IST)
    except ValueError:
        return None


def _newest(email, ours):
    """Her / our newest message over ALL her threads in the thread file read_fast.py just wrote (None if none)."""
    try:
        th = json.loads((OUT / "threads" / f"{email}.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    msgs = [m for t in th.get("threads", []) for m in t.get("messages", []) if str(m.get("ours")).lower() == str(ours).lower() and _iso(m.get("date"))]
    return max(msgs, key=lambda m: _iso(m["date"]), default=None)


def redraft_plan(items, base=None):
    """CHANGED lines ('folder/handle | why') -> (cards to redraft [(key, path, record, email)], emails, notes). Read-only.
    'She posted…' alone = nothing to draft (no manual invites since 23 Nov); a closed card = nothing to do."""
    cards, emails, notes = [], [], []
    for it in items:
        key, _, why = str(it).partition(" | ")
        key = key.strip()
        folder, _, handle = key.partition("/")
        hit = _open_card(folder, handle, base)
        if not hit:
            notes.append(f"{key}: no open card any more (nothing to do)")
            continue
        f, r = hit
        reasons = [x.strip() for x in (why or r.get("stamp_why") or "").split(";") if x.strip()]
        if reasons and all(x.startswith("She posted") for x in reasons):
            notes.append(f"{key}: {NO_INVITE}")
            continue
        em = (r.get("email") or "").strip().lower()
        if not em:
            notes.append(f"{key}: the card has no email")
            continue
        cards.append((key, f, r, em))
        if em not in emails:
            emails.append(em)
    return cards, emails, notes


def redraft(items, jid):
    """Cards whose conversation changed. One live read + one drafting call for all (draft()); she wrote last -> new card
    (cards_from_drafts closes the old one as superseded); WE wrote last after the draft ("You replied") -> the card is
    closed the way the main chat did it: archived 'Replied directly in Saral (caught by stamp check; text from live
    thread)' with our sent text from the live thread. Nothing is sent, Saral is only read."""
    cards, emails, notes = redraft_plan(items)
    if not emails:
        return True, "Nothing to redraft: " + "; ".join(notes)
    ok, msg = draft(emails, jid)
    if not ok:
        return False, msg + (" | " + "; ".join(notes) if notes else "")
    try:
        pack = json.loads((OUT / "draft_pack.json").read_text(encoding="utf-8"))
    except Exception:
        pack = {"skipped": []}
    we_last = {s.split(":")[0].strip().lower() for s in pack.get("skipped", []) if s.strip().endswith("we wrote last")}
    closed = []
    for key, f, r, em in cards:
        if em not in we_last:
            continue
        try:
            r2 = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if r2.get("archived"):
            continue
        our = _newest(em, True)
        st = r2.get("stamp") if isinstance(r2.get("stamp"), dict) else {}
        base = max([x for x in (_iso(r2.get("drafted_at") or r2.get("written_at")) if len(str(r2.get("drafted_at") or r2.get("written_at") or "")) > 10 else None,
                                _iso(st.get("our_last"))) if x], default=None)
        if our and (base is None or _iso(our["date"]) > base):
            r2["archived"] = {"at": _iso(our["date"]).astimezone(IST).isoformat(timespec="seconds"), "how": HOW_SARAL_LIVE,
                              "sent_text": our.get("text") or ""}
            f.write_text(json.dumps(r2, ensure_ascii=False, indent=1), encoding="utf-8")
            closed.append(key)
        else:
            notes.append(f"{key}: we wrote last, but no reply of ours after this draft: left open")
    if closed:
        run([PY, str(HERE / "posted_tab.py"), str(HERE / "reply-queue.html"), str(HERE / "reply-queue.html")], 300)
    return True, msg + (f" | closed, you replied in Saral: {', '.join(closed)}" if closed else "") + \
        (f" | {'; '.join(notes)}" if notes else "")


DETAILED_PROMPT = (
    "DETAILED EDIT, REVISE mode (background worker for the user's local app). Read ONLY these files: "
    "knowledge/style/style-rules.md, knowledge/rules/ambassador-facts.md and {inp} (the card: every option's current "
    "email text, the user's exact words, her last message, the checks, her recent messages, and history_brief = her FULL history over all threads: ALREADY TOLD HER, TERMS AND "
    "PROMISES IN OUR EMAILS, HISTORY). Never repeat what is under ALREADY TOLD HER unless his words ask for it, never "
    "contradict a promise or term. Apply exactly what the user asked "
    "to the draft, then check the result against the style rules (quality check). Change what his words ask for, in every "
    "option they concern; keep everything else, including the greeting, fixed blocks (discount-code note, ideas link, "
    "tagging tip) and the sign-off, word for word unless his words say otherwise. Never promise anything not in the card "
    "or the rules; no [CHECK] or placeholders in the text.\n"
    "Write ONE Write to {ans} (no other files): JSON {{\"options\": {{\"A\": \"full new email text\", ...one key per option "
    "in the input, unchanged ones copied exactly}}, \"checks\": [\"open questions for the user, only if really needed\"], "
    "\"summary\": \"one line: what you changed\"}}\nReply: done.")


def detailed(folder, stem, words, jid, out_dir=None):
    """Detailed edit (communication agent, REVISE mode): rewrites the card's options per the user's exact words. Old text kept
    in r['revisions'] (mode 'detailed'), his words logged in knowledge/learning/edit-log.md (like revise.py), page rebuilt.
    out_dir = DRY RUN: the revised card goes to that folder only (no card change, no edit-log line, no rebuild)."""
    f = OS_DIR / folder / f"{stem}.json"
    if folder not in CARD_FOLDERS or not f.exists():
        return False, f"card not found: {folder}/{stem}"
    card = json.loads(f.read_text(encoding="utf-8"))
    if card.get("archived"):
        return False, "this card is closed (archived): nothing to edit"
    key = {"A": "body", "B": "body_b", "C": "body_c", "D": "body_d"}
    boxes = {b: card.get(k) for b, k in key.items() if str(card.get(k) or "").strip()}
    if not boxes:
        return False, "this card has no draft to edit"
    recent = []
    em = (card.get("email") or "").strip().lower()
    try:
        th = json.loads((OUT / "threads" / f"{em}.json").read_text(encoding="utf-8")) if em else {}
        msgs = sorted((m for t in th.get("threads", []) for m in t.get("messages", []) if _iso(m.get("date"))), key=lambda m: _iso(m["date"]))
        recent = [{"from": "us" if str(m.get("ours")).lower() == "true" else "her", "date": m["date"], "text": (m.get("text") or "")[:1500]} for m in msgs[-8:]]
    except Exception:
        recent = []
    history = ""                     # her FULL history brief (ALREADY TOLD / TERMS AND PROMISES / HISTORY), same as the other modes (27 Nov)
    if em:
        try:
            hc, hout = run([PY, str(HERE / "draft_pack.py"), "--history", em], 60)
            history = hout.strip()[:12000] if hc == 0 else ""
        except Exception:
            history = ""
    inp = OUT / f"detailed_{jid}_in.json"
    ans = OUT / f"detailed_{jid}.json"
    inp.write_text(json.dumps({"user_words": words, "options": boxes, "labels": card.get("labels") or {},
                               "first_name": card.get("first_name", ""), "case": card.get("case", ""),
                               "last_msg": card.get("last_msg", ""), "checks": card.get("checks") or [],
                               "personal_source": card.get("personal_source", ""), "recent_messages": recent,
                               "history_brief": history},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        code, out = claude(DETAILED_PROMPT.format(inp=inp.relative_to(ROOT).as_posix(), ans=ans.relative_to(ROOT).as_posix()), ans, timeout=600)
        if not ans.exists():
            return False, "detailed edit failed: " + (out.strip().splitlines() or ["no answer file"])[-1][:200]
        try:
            res = json.loads(ans.read_text(encoding="utf-8"))
            new = res.get("options") or {}
        except Exception as e:
            return False, f"detailed edit failed: answer is not JSON ({e})"[:200]
        if not isinstance(new, dict) or not any(str(new.get(b) or "").strip() for b in boxes):
            return False, "detailed edit failed: no option text in the answer"
        if card.get("case") in ("code", "affiliate"):        # BF apology cards: only the sorry emoji (the user 24 Nov)
            sys.path.insert(0, str(HERE))
            from cards_from_drafts import clean
            new = {b: clean(str(t))[0] if t else t for b, t in new.items()}
        now_s = now()
        changed = []
        for b in boxes:
            t = str(new.get(b) or "").strip()
            if t and t != str(boxes[b]).strip():
                card.setdefault("revisions", []).append({"at": now_s, "box": b, "mode": "detailed", "his_words": words, "before": boxes[b]})
                card[key[b]] = t
                changed.append(b)
        chk = res.get("checks")
        if isinstance(chk, list) and [c for c in chk if str(c).strip()] and chk != card.get("checks"):
            card.setdefault("revisions", []).append({"at": now_s, "box": "checks", "mode": "detailed", "his_words": words, "before": card.get("checks")})
            card["checks"] = [str(c) for c in chk if str(c).strip()]
        summary = str(res.get("summary") or "")[:200]
        who = card.get("first_name") or card.get("handle") or stem
        if not changed:
            return False, f"detailed edit: the agent changed no option for {who}" + (f" ({summary})" if summary else "")
        if out_dir:
            od = pathlib.Path(out_dir); od.mkdir(parents=True, exist_ok=True)
            (od / f"{stem}.json").write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
            (od / "detailed_answer.json").write_text(ans.read_text(encoding="utf-8"), encoding="utf-8")
            return True, f"DRY RUN, revised card in {od}: {who} options {', '.join(changed)} | {summary}"
        f.write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
        with open(ROOT / "knowledge" / "learning" / "edit-log.md", "a", encoding="utf-8") as lg:
            lg.write(f"\n{now_s[:16]} | DETAILED EDIT | {card.get('draft_id', '')} {card.get('first_name', '')} (@{card.get('handle', stem)}) "
                     f"options {', '.join(changed)} | The user's words: \"{words}\" | rewritten by the communication agent "
                     f"(background worker, REVISE mode; no rule proposed).\n")
        run([PY, str(HERE / "posted_tab.py"), str(HERE / "reply-queue.html"), str(HERE / "reply-queue.html")], 300)
        return True, f"Detailed edit applied to {who}: options {', '.join(changed)}" + (f" | {summary}" if summary else "")
    finally:
        inp.unlink(missing_ok=True)
        ans.unlink(missing_ok=True)


NOTE = ""


def main():
    global NOTE
    a = sys.argv[1:]
    if "--note" in a:                       # the user's instructions for a new message (drafts even if we wrote last)
        i = a.index("--note"); NOTE = a[i + 1]; a = a[:i] + a[i + 2:]
    out_dir = None
    if "--out" in a:                        # followup / detailed dry run: output goes to this folder, nothing in the app changes
        i = a.index("--out"); out_dir = a[i + 1]; a = a[:i] + a[i + 2:]
    wait = None
    if "--wait" in a:                       # batch jobs from the app (Round 1): wait longer for the lock (seconds); not in the job record
        i = a.index("--wait"); wait = max(60, min(14400, int(a[i + 1]))); a = a[:i] + a[i + 2:]
    if not a or a[0] not in ("draft", "quick", "followup", "redraft", "detailed") or (out_dir and a[0] not in ("followup", "detailed")) \
            or (a[0] == "detailed" and len(a) < 4) or (a[0] == "quick" and len(a) < 5):
        sys.exit(__doc__)
    jid = dt.datetime.now(IST).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:4]
    if out_dir:                             # a dry run leaves no job record (the app would announce a card that isn't there)
        globals()["log"] = lambda rec: None
    log({"id": jid, "kind": a[0], "args": a[1:], "status": "waiting"})
    if not lock(wait or (1500 if a[0] == "followup" else 600),
                beat=lambda s: log({"id": jid, "kind": a[0], "args": a[1:], "status": "waiting", "msg": f"waiting for the previous job ({s // 60} min)"})):
        log({"id": jid, "kind": a[0], "args": a[1:], "status": "failed", "msg": f"another job kept the worker busy for {(wait or 600) // 60} min"})
        sys.exit("worker busy")
    try:
        log({"id": jid, "kind": a[0], "args": a[1:], "status": "running"})
        if a[0] == "draft":
            ok, msg = draft([x.strip().lower() for x in a[1:] if "@" in x], jid)
        elif a[0] == "followup":
            ok, msg = followup([x.strip().lower() for x in a[1:] if "@" in x], jid, out_dir)
        elif a[0] == "redraft":
            ok, msg = redraft(a[1:], jid)
        elif a[0] == "detailed":
            ok, msg = detailed(a[1], a[2], a[3], jid, out_dir)
        else:
            ok, msg = quick(a[1], a[2], a[3].upper(), a[4], jid)
    except Exception as e:                                   # never leave a job without an end record
        ok, msg = False, f"{type(e).__name__}: {e}"[:300]
    finally:
        LOCK.unlink(missing_ok=True)
    log({"id": jid, "kind": a[0], "args": a[1:], "status": "done" if ok else "failed", "msg": msg})
    print(("DONE " if ok else "FAILED ") + msg)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
