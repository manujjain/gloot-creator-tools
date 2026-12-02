"""FAST thread reader (24 Nov 2026). READ-ONLY on Saral.

How it works:
 1. Opens the Saral inbox ONCE in a guarded browser (learn_guard: network lock = no Saral writes, click guard).
 2. Gets the conversation LIST straight from Saral's own inbox API (GET /dashboard/inbox/all-email), page by page,
    optionally filtered by stage (same filter as the inbox "Filter by Stage" menu). Every conversation comes with its
    thread id, email, stage, her latest message time and the unread/star/archive/bin flags.
 3. Optional narrowing: --since (her latest message on/after a date), --wrote-last (her message is the newest one),
    --emails.
 4. Reads each thread straight from the API (GET /dashboard/inbox/email/<thread id>, ~0.3 s; NO thread page opened).
    Tested 24 Nov on unread threads (Mihlali): stays unread.
 5. Saves tools/learning/output/threads/<email>.json in the same format as read_one.py.
 6. Matches every email to data/creators.csv -> creator_id; others are listed as "not in our list".
 7. Lists the same conversations again at the end and compares the flags; any change -> STOP, nothing saved.

  python tools/learning/read_fast.py --stage onboarded,posted,invited,active          # list + read
  python tools/learning/read_fast.py --stage invited,active --since 2026-11-23 --wrote-last
  python tools/learning/read_fast.py --emails a@b.com c@d.com
  python tools/learning/read_fast.py --stage all --list-only                           # list only, nothing read
Summary: tools/learning/output/read_fast_last.json
"""
import base64, csv, html, json, re, sys, time, pathlib, urllib.parse
HERE = pathlib.Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "order_status"))
import learn_guard as lg
import check_orders as co
from read_threads import Reader, decode, new_part, email_of, flags, INBOX, OUT   # noqa: decode used by quoted_of
from playwright.sync_api import sync_playwright

API = "https://api.getsaral.com/dashboard/inbox"
STAGES = {"onboarded": "69bac8fad6975bca49285c47", "posted": "6aedb1aadd60072a91887ed2",
          "invited": "6b042531c64e7c2478ddcba8", "active": "6aedb233dd60072a9188a071"}   # Saral stage ids (tools/sathi)
MAX_PAGES = 60
QUOTED = re.compile(r'<div[^>]+class="[^"]*gmail_quote|<blockquote|-{2,}\s*Original Message|\bOn [^<]{0,200}?wrote:', re.I)


def quoted_of(body):
    """The quoted history under a message ("On <date>, <name> <addr> wrote: ..."), which new_part() cuts away.
    The user 27 Nov (Jada C114): Saral's automated campaign invite is not stored as a message of its own; the ONLY copy is
    the quote inside her reply. So the quote is kept (text + its link targets) and draft_pack.py reads it."""
    try:
        h = base64.b64decode(body).decode("utf-8", "replace")
    except Exception:
        h = body or ""
    full = decode(body)
    m = re.search(r"\n\s*On .{0,200}?wrote:|\n\s*-{2,}\s*Original Message|\n\s*From: .+\n\s*Sent: ", full, flags=re.S)
    if not m:
        return {}
    q = "\n".join(l.lstrip("> ").rstrip() for l in full[m.start():].strip().splitlines())
    parts = QUOTED.split(h, maxsplit=1)
    ql = []
    for u in (re.findall(r"""href\s*=\s*["']([^"']+)""", h[len(parts[0]):], flags=re.I) if len(parts) > 1 else []):
        u = html.unescape(u).strip()
        if "token=" in u.lower():
            u = u.split("?", 1)[0]
        if u.lower().startswith("http") and u not in ql:
            ql.append(u)
    return {"quoted": q[:8000], "quoted_links": ql[:30]}


def links_of(body):
    """Link targets in the part the sender wrote (not the quoted history). The saved "text" drops them: a link put on
    the word "here" would be lost, and the drafting pack needs to know which links she already got (the user 26 Nov)."""
    try:
        h = base64.b64decode(body).decode("utf-8", "replace")
    except Exception:
        h = body or ""
    h = QUOTED.split(h, maxsplit=1)[0]
    out = []
    for u in re.findall(r"""href\s*=\s*["']([^"']+)""", h, flags=re.I):
        u = html.unescape(u).strip()
        if "token=" in u.lower():                 # never keep a login / magic token in the saved file
            u = u.split("?", 1)[0]
        if u.lower().startswith("http") and u not in out:
            out.append(u)
    return out[:30]


def args():
    a = sys.argv[1:]
    def val(k):
        return a[a.index(k) + 1] if k in a else None
    emails = []
    if "--emails" in a:
        i = a.index("--emails") + 1
        while i < len(a) and not a[i].startswith("--"):
            emails.append(a[i].strip().lower()); i += 1
    st = (val("--stage") or ("" if emails else "")).lower()
    stages = [] if st in ("", "all") else [s.strip() for s in st.split(",")]
    bad = [s for s in stages if s not in STAGES]
    if bad:
        sys.exit(f"unknown stage(s) {bad}; use {list(STAGES)} or all")
    if not (st or emails):
        sys.exit(__doc__)
    return {"stages": stages, "since": val("--since"), "wrote_last": "--wrote-last" in a, "emails": emails,
            "list_only": "--list-only" in a}


class Api:
    def __init__(self, page):
        self.page, self.hdr = page, {}
        page.on("request", lambda r: self.hdr.update({"authorization": r.headers["authorization"]})
                if "/dashboard/inbox/all-email" in r.url and "authorization" in r.headers else None)

    def get(self, url):
        if not self.hdr:
            raise lg.Stop("no Saral authorization seen on the inbox page (login expired?)")
        r = self.page.evaluate("async ([u,h]) => { const r = await fetch(u, {headers: h});"
                               " return {s: r.status, j: r.ok ? await r.json() : null}; }", [url, self.hdr])
        if r["s"] != 200:
            raise lg.Stop(f"Saral answered HTTP {r['s']} for {url.split('?')[0]}")
        return r["j"]

    def listing(self, stage_id=None, search=None):
        nodes, after = {}, None
        for _ in range(MAX_PAGES):
            q = {}
            if stage_id:
                q["relationshipStageIds"] = stage_id
            if search:
                q["search"] = search
            if after:
                q["after"] = after
            d = self.get(f"{API}/all-email" + ("?" + urllib.parse.urlencode(q) if q else ""))["data"]["emails"]
            for e in d["edges"]:
                nodes.setdefault(e["node"]["thread_id"], e["node"])
            if not d["pageInfo"]["hasNextPage"]:
                return nodes, d.get("totalCount")
            after = d["pageInfo"]["endCursor"]
        raise lg.Stop(f"more than {MAX_PAGES} pages - stopped")


def collect(api, o):
    nodes = {}
    if o["emails"]:
        for em in o["emails"]:
            got, _ = api.listing(search=em)
            nodes.update({t: n for t, n in got.items() if email_of(n.get("display_name")) == em})
    else:
        for s in (o["stages"] or [None]):
            got, total = api.listing(STAGES[s] if s else None)
            if total is not None and len(got) < total:
                raise lg.Stop(f"stage {s or 'all'}: listed {len(got)} of {total} - stopped")
            if s:
                wrong = [n["display_name"] for n in got.values()
                         if (n.get("relationshipStage") or {}).get("title", "").lower().replace(" ", "") not in
                         {"onboarded": ("onboarded",), "posted": ("posted",), "invited": ("invited",),
                          "active": ("activeaffiliate",)}[s]]
                if wrong:
                    raise lg.Stop(f"stage filter {s} returned other stages: {wrong[:3]}")
            nodes.update(got)
    if o["since"]:
        # 26 Nov: --since picks the CREATORS (a thread with her message on/after the date) but keeps ALL their listed
        # threads, so a saved thread file always holds her full history, not only the recent thread.
        who = {email_of(n.get("display_name")) for n in nodes.values() if (n.get("latest_received_on") or "") >= o["since"]}
        nodes = {t: n for t, n in nodes.items() if email_of(n.get("display_name")) in who}
    if o["emails"]:
        found = {email_of(n.get("display_name")) for n in nodes.values()}
        miss = [e for e in o["emails"] if e not in found]
        if miss:
            raise lg.Stop(f"No conversation found for {', '.join(miss)}")
    return nodes


def main():
    o = args()
    t0 = time.time()
    by_email = {}
    with (ROOT / "data" / "creators.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["email"].strip():
                by_email.setdefault(r["email"].strip().lower(), r["creator_id"])
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
        lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
        page = ctx.new_page()
        api = Api(page)
        Reader(page).open_inbox()
        nodes = collect(api, o)
        before = {t: flags(n) for t, n in nodes.items()}
        print(f"LISTED {len(nodes)} conversation(s) in {time.time() - t0:.0f}s "
              f"(stages {o['stages'] or ('emails' if o['emails'] else 'all')}{', since ' + o['since'] if o['since'] else ''})")
        threads = {}
        if not o["list_only"]:
            for i, (tid, n) in enumerate(sorted(nodes.items(), key=lambda x: x[1].get("latest_received_on") or "")):
                emails = (api.get(f"{API}/email/{tid}").get("data") or {}).get("emails") or []
                if n.get("latest_received_email_id") and n["latest_received_email_id"] not in {e.get("email_id") for e in emails}:
                    raise lg.Stop(f"thread {tid} came back incomplete")
                threads[tid] = emails
            print(f"READ {len(threads)} thread(s) in {time.time() - t0:.0f}s")
        lg.check()
        # verifier: list again, compare flags of everything we listed
        again = collect(api, {**o, "since": None}) if not o["emails"] else collect(api, o)
        changed = [t for t, f in before.items() if t in again and flags(again[t]) != f]
        lg.check()
        b.close()
    if changed:
        sys.exit(f"VERIFIER: flags changed for {changed[:10]} - check Saral (nothing saved)")
    # group per creator email, build files (same format as read_one.py)
    per = {}
    for tid, n in nodes.items():
        per.setdefault(email_of(n.get("display_name")) or (n.get("email_address") or "").lower(), []).append(tid)
    rows, saved = [], 0
    for em, tids in sorted(per.items()):
        out = []
        for tid in sorted(tids, key=lambda t: nodes[t].get("latest_received_on") or ""):
            n = nodes[tid]
            msgs = [{"id": e.get("email_id"), "date": e.get("received_on"), "from": e.get("email_from"),
                     "ours": any(x in (e.get("email_from") or "").lower() for x in ("glootinfluencers.com", "trysaral.com")),
                     "text": new_part(decode(e.get("body", ""))), "links": links_of(e.get("body", "")),
                     **quoted_of(e.get("body", ""))}
                    for e in sorted(threads.get(tid, []), key=lambda x: x.get("received_on") or "")]
            out.append({"thread_id": tid, "thread_url": f"{INBOX}?threadId={tid}", "subject": n.get("subject"),
                        "stage": (n.get("relationshipStage") or {}).get("title"), "tags": n.get("tags"),
                        "profile_id": n.get("profile_id"), "flags_before": before[tid], "messages": msgs})
        allm = sorted((m for t in out for m in t["messages"]), key=lambda m: m["date"] or "")
        last = allm[-1] if allm else None
        wrote_last = bool(last and not last["ours"])
        if o["wrote_last"] and not o["list_only"] and not wrote_last:
            continue
        if not o["list_only"] and em:
            (OUT / "threads").mkdir(parents=True, exist_ok=True)
            (OUT / "threads" / f"{em}.json").write_text(json.dumps({"email": em, "threads": out}, indent=1, ensure_ascii=False),
                                                         encoding="utf-8")
            saved += 1
        rows.append({"email": em, "creator_id": by_email.get(em, ""), "stage": out[-1]["stage"] if out else "",
                     "threads": len(out), "her_latest": max((nodes[t].get("latest_received_on") or "" for t in tids), default=""),
                     "wrote_last": wrote_last if not o["list_only"] else None,
                     "unread": any(before[t]["unread"] for t in tids)})
    summary = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "options": o, "listed": len(nodes), "creators": rows,
               "not_in_our_list": [r["email"] for r in rows if not r["creator_id"]]}
    (OUT / "read_fast_last.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"CREATORS {len(rows)}{' (she wrote last)' if o['wrote_last'] else ''} | files saved {saved} | "
          f"not in our list {len(summary['not_in_our_list'])} {summary['not_in_our_list'][:10]}")
    print(f"verifier OK: no unread/star/archive/bin changes | total {time.time() - t0:.0f}s | summary {OUT / 'read_fast_last.json'}")


if __name__ == "__main__":
    try:
        main()
    except lg.Stop as e:
        sys.exit(str(e))
