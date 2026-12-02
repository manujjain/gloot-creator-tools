"""Campaign sends (the user 27 Nov 2026): which automated Saral emails each creator was REALLY sent. READ-ONLY on Saral.

Why: Saral's automated emails (Black Friday campaigns, the ambassador welcome email) are missing from our saved threads
when she never replied (the inbox only lists conversations with a reply), and the welcome email is never in the mailbox
at all (Saral sends it itself, from ambassadors@trysaral.com). The reply drafter reads the file below to know what she
already received.

OUTPUT 1: data/campaign_sends.csv  (this tool is its ONLY writer; whole file rebuilt on a full run)
  one row per creator x campaign x step
  creator_id     C-number from data/creators.csv (creator found by her Saral profile id / email, never by handle)
  email          her email (creators.csv)
  campaign_name  Saral campaign name, e.g. "BFCM Affiliate Main", "Affiliate Activation New"
  campaign_id    Saral campaign id (24 hex)
  step           1, 2, .. (1 = first email, 2 = first follow-up ..)
  step_name      "email 1" / "follow-up 1"  or  "activation email (...)" for Saral's trigger emails
  subject        the subject she got (follow-ups go out in the same thread, so they repeat the first subject)
  sent_at        ISO time in IST (+05:30); empty when not sent. Activation emails: ESTIMATED = trigger time + delay
  status         sent          she received this step (ONLY this value means she got it)
                 scheduled     campaign is running, step not sent yet
                 stopped       not sent and will not be: she replied / bounced / unsubscribed, or the campaign is paused
                 skipped       not sent and the campaign is finished
                 not_launched  she is in the campaign's creator list but the campaign was never launched (nothing sent)
                 unknown       could not tell
  body_text      sent: the plain text she really received (from the mailbox). Activation: the template text with her
                 first name filled in ("[her personal login link]" where Saral puts the magic link). Not sent: empty
                 (the step's template text is in campaign_templates.json under campaign_id -> steps -> step).
OUTPUT 2: data/campaign_templates.json
  {"generated_at", "campaigns": {campaign_id: {"name", "kind": "sequence"|"activation", "status", "launched",
   "created_at", "steps": [{"step", "step_name", "subject", "body_text", "links", ...}]}}}
  = the CURRENT template text in Saral for every campaign (a template edited after sending shows the new text; the
  "sent" rows in the CSV always carry the text that really went out).

WHERE THE DATA COMES FROM (all GET, plus one read POST that campaign_add.py already allows):
  GET  /dashboard/campaign/v2/all-campaigns            every email campaign (name, status, launched)
  GET  /dashboard/campaign/v2/sequence/<campaign id>   its steps: subject + body templates
  GET  /dashboard/activation-campaigns/all             Saral's trigger emails (ambassador welcome email): templates
  GET  /dashboard/v2/profile/show/<profile id>         per creator: the campaigns she is in + activation emails triggered
  GET  /dashboard/inbox/email-iiv/<profile id>         per creator: EVERY email in the mailbox to/from her, also threads
                                                       she never replied to (this is where the real sends are)
  POST /dashboard/campaign/v2/leads {campaignId, skip} per-lead status (queued/opened/replied..) for the campaigns in
                                                       data/campaign_members.csv; body checked exactly, read only
Safety: learn_guard network lock (every other non-GET Saral request is aborted and stops the run) + click guard +
script lock; nothing is clicked; lg.check() at the end; the inbox unread count is compared before/after.

  python tools/saral_campaign/campaign_sends.py                    dry run, all creators: prints counts, writes nothing
  python tools/saral_campaign/campaign_sends.py --write            writes data/campaign_sends.csv + campaign_templates.json
  python tools/saral_campaign/campaign_sends.py --only C114,C095   only these creators (prints their rows; with --write
                                                                   only their rows are replaced in the CSV)
"""
import base64, csv, datetime as dt, difflib, html, json, pathlib, re, sys, time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools" / "learning")); sys.path.insert(0, str(ROOT / "tools" / "order_status"))
import learn_guard as lg
import check_orders as co
import read_fast as rf
from read_threads import Reader, html_to_text, new_part
from playwright.sync_api import sync_playwright

API = "https://api.getsaral.com/dashboard"
LEADS = API + "/campaign/v2/leads"
SENDS = ROOT / "data" / "campaign_sends.csv"
TEMPLATES = ROOT / "data" / "campaign_templates.json"
MEMBERS = ROOT / "data" / "campaign_members.csv"
COLS = ["creator_id", "email", "campaign_name", "campaign_id", "step", "step_name", "subject", "sent_at", "status", "body_text"]
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
HEX = re.compile(r"[0-9a-f]{24}")
OURS = ("glootinfluencers.com", "trysaral.com")
STOP_LEAD = ("replied", "blocked", "bounced", "unsubscribed", "stopped")
BATCH = 8
MAX_LEAD_PAGES = 40
MAGIC = "[her personal login link]"


def parse(ts):
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def ist(d):
    return d.astimezone(IST).isoformat(timespec="seconds") if d else ""


def oid_time(oid):
    return dt.datetime.fromtimestamp(int(oid[:8], 16), dt.timezone.utc)


def norm(s):
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip().casefold()


def tmpl_text(h):
    return re.sub(r"\n{3,}", "\n\n", html_to_text(h or "")).strip()


def links(h):
    return list(dict.fromkeys(html.unescape(u) for u in re.findall(r"""href\s*=\s*["'](http[^"']+)""", h or "", flags=re.I)))


def fill(t, first):
    t = re.sub(r"\{\{\s*first_name\s*\}\}", first or "", t or "")
    return re.sub(r"\{\{\s*magic_link\s*\}\}", MAGIC, t)


def subject_re(tmpl):
    """Template subject -> regex ({{anything}} matches any text)."""
    parts = re.split(r"\{\{[^}]*\}\}", norm(tmpl))
    return re.compile("^" + ".+?".join(re.escape(p) for p in parts) + "$")


def body_of(m):
    """Plain text of what the sender wrote in one mailbox message (quoted history cut off)."""
    try:
        h = base64.b64decode(m.get("bodyHtml") or "").decode("utf-8", "replace")
    except Exception:
        h = ""
    if not h.strip():
        return html.unescape(m.get("bodyText") or "").strip()
    return new_part(html_to_text(rf.QUOTED.split(h, maxsplit=1)[0])).strip()


def sim(a, b):
    a, b = norm(a), norm(b)
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


class Saral:
    def __init__(self, page, api):
        self.page, self.api = page, api

    def get_many(self, urls):
        out = []
        for i in range(0, len(urls), BATCH):
            got = self.page.evaluate(
                "async ([us,h]) => Promise.all(us.map(async u => { try { const r = await fetch(u, {headers: h});"
                " return {s: r.status, j: r.ok ? await r.json() : null}; } catch (e) { return {s: 0, j: null}; } }))",
                [urls[i:i + BATCH], self.api.hdr])
            for u, g in zip(urls[i:i + BATCH], got):
                if g["s"] in (401, 403):
                    raise lg.Stop(f"Saral answered HTTP {g['s']} for {u.split('?')[0]} (login expired?)")
            out += got
        return out

    def leads(self, cid):
        """{email: lead status} for one campaign (read POST, 20 per page)."""
        out, total = {}, None
        for pg in range(1, MAX_LEAD_PAGES + 1):
            r = self.page.evaluate(
                "async ([u,h,b]) => { const r = await fetch(u, {method: 'POST', headers: {...h, 'content-type':"
                " 'application/json'}, body: JSON.stringify(b)}); return {s: r.status, j: r.ok ? await r.json() : null}; }",
                [LEADS, self.api.hdr, {"campaignId": cid, "skip": pg}])
            if r["s"] != 200:
                raise lg.Stop(f"Saral answered HTTP {r['s']} for the lead list of campaign {cid}")
            d = r["j"].get("data") or {}
            total = d.get("totalLeadCount", total)
            rows = d.get("leads") or []
            for l in rows:
                if l.get("email"):
                    out[l["email"].strip().lower()] = (l.get("status") or "").strip().lower()
            if not rows or (total is not None and len(out) >= total):
                return out
        return out


def lead_guard(allowed_ids):
    """Lets ONLY the lead-list read through: POST <LEADS> with body exactly {campaignId: <known campaign>, skip: <int>}.
    Everything else falls through to the learn_guard network lock (aborted)."""
    def handler(route):
        r = route.request
        if r.method == "POST" and r.url.split("?")[0] == LEADS:
            try:
                b = json.loads(r.post_data or "")
            except ValueError:
                b = None
            if isinstance(b, dict) and set(b) == {"campaignId", "skip"} and b["campaignId"] in allowed_ids \
                    and isinstance(b["skip"], int) and not isinstance(b["skip"], bool):
                return route.continue_()
        return route.fallback()
    return handler


def threads_of(mail):
    """email-iiv answer -> list of threads, each a date-sorted list of messages {date, ours, subject, text, raw}."""
    out = []
    for root in mail:
        reps = root.get("replies") if isinstance(root.get("replies"), list) else []
        th = []
        for m in [root] + reps:
            frm = " ".join(m.get("from") or []) if isinstance(m.get("from"), list) else str(m.get("from") or "")
            th.append({"date": parse(m.get("dateCreated")), "ours": any(o in frm.lower() for o in OURS),
                       "subject": m.get("subject") or "", "raw": m, "used": False})
        th = [m for m in th if m["date"]]
        th.sort(key=lambda m: m["date"])
        if th:
            out.append(th)
    return out


def rows_for(c, prof, mail, camps, seqs, acts, lead_status, now):
    """All rows of one creator. c = creators.csv row."""
    first = (prof.get("intelligentFirstName") or prof.get("first_name") or c["name"].split(" ")[0] or "").strip()
    em = c["email"].strip().lower()
    threads = threads_of(mail)
    rows = []

    def row(camp_name, cid, step, step_name, subject, sent_at, status, body):
        rows.append({"creator_id": c["creator_id"], "email": em, "campaign_name": (camp_name or "").strip(),
                     "campaign_id": cid, "step": step, "step_name": step_name, "subject": subject,
                     "sent_at": sent_at, "status": status, "body_text": body})

    # --- email campaigns (sequences): the real sends are in the mailbox
    mine = [camps.get(x.get("_id")) or x for x in (prof.get("campaigns") or []) if x.get("_id")]
    # same subject in two campaigns: launched campaigns first, then oldest first
    mine.sort(key=lambda x: (not x.get("isLaunched"), x.get("createdAt") or ""))
    claimed = set()
    for camp in mine:
        cid = camp["_id"]
        steps = seqs.get(cid) or []
        if not steps:
            row(camp.get("name"), cid, 1, "email 1", "", "", "unknown", "")
            continue
        start = parse(camp.get("createdAt"))
        pats = [subject_re(s) for s in [steps[0]["subject"]] + steps[0].get("variant_subjects", []) if s.strip()]
        found = None
        for ti, th in enumerate(threads):
            if ti in claimed or not th[0]["ours"]:
                continue
            if start and th[0]["date"] < start - dt.timedelta(days=1):
                continue
            if any(p.match(norm(th[0]["subject"])) for p in pats):
                if found is None or th[0]["date"] < threads[found][0]["date"]:
                    found = ti
        sent = {}                                            # step number -> message
        if found is not None:
            claimed.add(found)
            th = threads[found]
            sent[1] = th[0]
            th[0]["used"] = True
            pos = 0
            for st in steps[1:]:
                want = fill(st["body_text"], first)
                for j in range(pos + 1, len(th)):
                    if th[j]["ours"] and not th[j]["used"] and sim(body_of(th[j]["raw"]), want) >= 0.55:
                        sent[st["step"]] = th[j]
                        th[j]["used"] = True
                        pos = j
                        break
        last_sent = max((m["date"] for m in sent.values()), default=None)
        replied = found is not None and any((not m["ours"]) and m["date"] > (last_sent or m["date"]) for m in threads[found])
        lead = lead_status.get(cid, {}).get(em, "")
        status_c = (camp.get("status") or "").upper()
        for st in steps:
            subj = fill(steps[0]["subject"], first) if not sent.get(1) else sent[1]["subject"]
            m = sent.get(st["step"])
            if m:
                row(camp.get("name"), cid, st["step"], st["step_name"], subj, ist(m["date"]), "sent", body_of(m["raw"]))
                continue
            if replied or lead in STOP_LEAD:
                status = "stopped"
            elif not camp.get("isLaunched") and not sent:
                status = "not_launched"
            elif status_c == "COMPLETED":
                status = "skipped"
            elif status_c == "ACTIVE":
                status = "scheduled"
            elif status_c in ("PAUSED", "STOPPED", "DRAFTED"):
                status = "stopped"
            else:
                status = "unknown"
            row(camp.get("name"), cid, st["step"], st["step_name"], subj, "", status, "")

    # --- activation emails (Saral's trigger emails, e.g. the ambassador welcome email): sent by Saral itself, never in
    #     the mailbox. Saral keeps one record per creator per triggered email; its id carries the trigger time.
    for a in prof.get("activationCampaigns") or []:
        ec = a.get("emailCampaignId") or {}
        aid = ec.get("_id") if isinstance(ec, dict) else ec
        t = acts.get(aid)
        if not aid or not HEX.fullmatch(a.get("_id") or ""):
            continue
        if not t:
            row(ec.get("name") if isinstance(ec, dict) else "", aid, 1, "activation email", "", "", "unknown", "")
            continue
        due = oid_time(a["_id"]) + t["delay"]
        subj = fill(t["subject"], first)
        pat = subject_re(t["subject"])
        confirmed = any(pat.match(norm(re.sub(r"^\s*((re|fwd?)\s*:\s*)+", "", m["subject"], flags=re.I)))
                        for th in threads for m in th if not m["ours"])
        name = t["step_name"] + (" - she replied to it" if confirmed else "")
        if due <= now or confirmed:
            row(t["name"], aid, 1, name, subj, ist(due), "sent", fill(t["body_text"], first))
        else:
            row(t["name"], aid, 1, name, subj, "", "scheduled", "")
    return rows


def delay_of(s):
    m = re.match(r"\s*(\d+)\s*(minute|hour|day)", s or "", flags=re.I)
    return dt.timedelta(**{m.group(2).lower() + "s": int(m.group(1))}) if m else dt.timedelta(0)


def main():
    a = sys.argv[1:]
    write = "--write" in a
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else set()
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    with (ROOT / "data" / "creators.csv").open(encoding="utf-8", newline="") as fh:
        creators = [r for r in csv.DictReader(fh)]
    todo = [r for r in creators if HEX.fullmatch((r.get("saral_profile_id") or "").strip()) and r["email"].strip()
            and (not only or r["creator_id"] in only)]
    no_pid = [r["creator_id"] for r in creators if (not only or r["creator_id"] in only) and r not in todo]
    member_camps = set()
    if MEMBERS.exists():
        with MEMBERS.open(encoding="utf-8", newline="") as fh:
            member_camps = {r["saral_campaign_id"] for r in csv.DictReader(fh) if HEX.fullmatch(r.get("saral_campaign_id") or "")}

    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
        lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
        allowed = set()
        ctx.route(lambda u: u.split("?")[0] == LEADS, lead_guard(allowed))
        page = ctx.new_page()
        api = rf.Api(page)
        Reader(page).open_inbox()
        s = Saral(page, api)
        unread0 = api.get(f"{API}/inbox/unread-count")
        camps = {c["_id"]: c for c in api.get(f"{API}/campaign/v2/all-campaigns")["data"]}
        ids = list(camps)
        seqs = {}
        for cid, g in zip(ids, s.get_many([f"{API}/campaign/v2/sequence/{i}" for i in ids])):
            det = sorted(((g["j"] or {}).get("data") or {}).get("campaignSequenceDetails") or [], key=lambda x: x.get("seqNumber") or 0)
            seqs[cid] = [{"step": n, "step_name": "email 1" if n == 1 else f"follow-up {n - 1}",
                          "subject": d.get("subject") or "", "body_text": tmpl_text(d.get("body")), "links": links(d.get("body")),
                          "delay_days": d.get("delayInDays"),
                          "variant_subjects": [v.get("subject") or "" for v in d.get("variants") or [] if isinstance(v, dict)]}
                         for n, d in enumerate(det, 1)]
        acts = {}
        for t in (api.get(f"{API}/activation-campaigns/all").get("data") or {}).get("campaigns") or []:
            trig = (t.get("conditionId") or {}).get("name") or "?"
            acts[t["_id"]] = {"name": t.get("name") or "", "subject": t.get("subject") or "", "body_text": tmpl_text(t.get("body")),
                              "links": links(t.get("body")), "delay": delay_of(t.get("delay")), "delay_text": t.get("delay") or "",
                              "on": bool(t.get("status")), "trigger": trig,
                              "step_name": f"activation email (trigger: {trig}, delay {t.get('delay') or '0'}; sent_at estimated)"}
        allowed |= set(camps)
        lead_status = {cid: s.leads(cid) for cid in sorted(member_camps & set(camps))}
        print(f"campaigns {len(camps)} | activation emails {len(acts)} | lead lists read {len(lead_status)} "
              f"| creators to read {len(todo)} ({time.time() - t0:.0f}s)")
        profs = s.get_many([f"{API}/v2/profile/show/{r['saral_profile_id'].strip()}" for r in todo])
        mails = s.get_many([f"{API}/inbox/email-iiv/{r['saral_profile_id'].strip()}" for r in todo])
        # campaigns Saral did not list in all-campaigns but a profile carries (e.g. archived): read their steps too
        extra = {x["_id"]: x for p in profs for x in (((p["j"] or {}).get("data") or {}).get("campaigns") or [])
                 if x.get("_id") and x["_id"] not in camps}
        for cid, g in zip(extra, s.get_many([f"{API}/campaign/v2/sequence/{i}" for i in extra])):
            det = sorted(((g["j"] or {}).get("data") or {}).get("campaignSequenceDetails") or [], key=lambda x: x.get("seqNumber") or 0)
            seqs[cid] = [{"step": n, "step_name": "email 1" if n == 1 else f"follow-up {n - 1}", "subject": d.get("subject") or "",
                          "body_text": tmpl_text(d.get("body")), "links": links(d.get("body")), "delay_days": d.get("delayInDays"),
                          "variant_subjects": []} for n, d in enumerate(det, 1)]
        unread1 = api.get(f"{API}/inbox/unread-count")
        lg.check()
        b.close()

    rows, failed = [], []
    for r, p, m in zip(todo, profs, mails):
        if p["s"] != 200 or m["s"] != 200:
            failed.append(f"{r['creator_id']} (profile HTTP {p['s']}, mail HTTP {m['s']})")
            continue
        prof = (p["j"] or {}).get("data") or {}
        if (prof.get("email") or "").strip().lower() not in ("", r["email"].strip().lower()):
            failed.append(f"{r['creator_id']} (Saral profile email {prof.get('email')} differs from creators.csv - not guessed)")
            continue
        for x in prof.get("campaigns") or []:               # full campaign record (launched / status) from the list when known
            if x.get("_id") in camps:
                camps[x["_id"]] = {**x, **camps[x["_id"]], "isLaunched": x.get("isLaunched"), "createdAt": x.get("createdAt")}
        rows += rows_for(r, prof, ((m["j"] or {}).get("data") or {}).get("email") or [], {**extra, **camps}, seqs, acts, lead_status, now)
    rows.sort(key=lambda x: (int(re.sub(r"\D", "", x["creator_id"]) or 0), x["campaign_id"], x["step"]))

    # ---- report
    count = {}
    for x in rows:
        k = (x["campaign_name"], x["campaign_id"], x["step"])
        count.setdefault(k, {}).setdefault(x["status"], 0)
        count[k][x["status"]] += 1
    print(f"\n{len(rows)} row(s) for {len({x['creator_id'] for x in rows})} creator(s):")
    for (name, cid, step), v in sorted(count.items(), key=lambda kv: (kv[0][1], kv[0][2])):
        print(f"  {name[:52]:52} {cid[-6:]} step {step}: " + ", ".join(f"{k} {n}" for k, n in sorted(v.items())))
    if only:
        for x in rows:
            print(f"\n{x['creator_id']} | {x['campaign_name']} | step {x['step']} ({x['step_name']}) | {x['status']} | {x['sent_at']}"
                  f"\n   subject: {x['subject']}\n   text: {x['body_text'][:230].replace(chr(10), ' ')}")
    if no_pid:
        print(f"\nno Saral profile id / email in creators.csv, not read: {len(no_pid)} {no_pid[:15]}")
    if failed:
        print(f"\nNOT READ ({len(failed)}): " + "; ".join(failed[:15]))
    if unread0 != unread1:
        print(f"\nNOTE: inbox unread count changed during the run ({json.dumps(unread0)[:80]} -> {json.dumps(unread1)[:80]}): "
              "a new email may have arrived; check Saral if it did not.")

    if write:
        keep = []
        if only and SENDS.exists():                          # partial run: replace only these creators' rows
            with SENDS.open(encoding="utf-8", newline="") as fh:
                keep = [x for x in csv.DictReader(fh) if x["creator_id"] not in only]
        allrows = keep + rows
        allrows.sort(key=lambda x: (int(re.sub(r"\D", "", x["creator_id"]) or 0), x["campaign_id"], int(x["step"])))
        tmp = SENDS.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLS, lineterminator="\n")
            w.writeheader(); w.writerows(allrows)
        tmp.replace(SENDS)
        tj = {"generated_at": ist(now), "note": "CURRENT template text in Saral; sent rows in campaign_sends.csv hold the real text",
              "campaigns": {}}
        for cid, c in {**extra, **camps}.items():
            tj["campaigns"][cid] = {"name": (c.get("name") or "").strip(), "kind": "sequence", "status": c.get("status"),
                                    "launched": c.get("isLaunched"), "created_at": c.get("createdAt"),
                                    "steps": [{k: v for k, v in st.items() if k != "variant_subjects"} for st in seqs.get(cid, [])]}
        for aid, t in acts.items():
            tj["campaigns"][aid] = {"name": t["name"], "kind": "activation", "status": "ON" if t["on"] else "OFF",
                                    "trigger": t["trigger"], "delay": t["delay_text"], "created_at": oid_time(aid).isoformat(),
                                    "steps": [{"step": 1, "step_name": "activation email", "subject": t["subject"],
                                               "body_text": t["body_text"].replace("{{magic_link}}", MAGIC), "links": t["links"]}]}
        tmp = TEMPLATES.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(tj, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(TEMPLATES)
        print(f"\nWROTE {SENDS} ({len(allrows)} rows) + {TEMPLATES}")
    else:
        print("\nDRY RUN: nothing written (add --write).")
    print(f"Saral: read-only, nothing unexpected blocked | total {time.time() - t0:.0f}s")


if __name__ == "__main__":
    try:
        main()
    except lg.Stop as e:
        sys.exit(f"STOPPED: {e}")
