"""Read MANY creators' conversations in ONE browser session (the user 24 Nov: faster thread reading, option 1).
Same safety as read_one.py (read-only, learn_guard network lock + click guard, the inbox search box is the only typing),
but Chrome starts and the inbox loads ONCE for the whole list instead of once per creator.

Per email: search (flags before) -> open each of her threads by URL -> save tools/learning/output/threads/<email>.json.
At the end: inbox opened once more, every email searched again, and the unread/star/archive/bin flags compared.
Any flag change -> reported as VERIFIER problem (exit 1) - check Saral.

  python tools/learning/read_many.py a@b.com c@d.com ...
  python tools/learning/read_many.py --file emails.txt
"""
import json, sys, time, pathlib
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "order_status"))
import learn_guard as lg
import check_orders as co
from read_threads import Reader, decode, new_part, email_of, flags, INBOX, OUT
from playwright.sync_api import sync_playwright

a = sys.argv[1:]
if "--file" in a:
    emails = [l.strip().lower() for l in pathlib.Path(a[a.index("--file") + 1]).read_text().splitlines() if l.strip()]
else:
    emails = [x.strip().lower() for x in a if "@" in x]
if not emails:
    sys.exit(__doc__)
(OUT / "threads").mkdir(parents=True, exist_ok=True)
t0 = time.time()
saved, missing, before_all = {}, [], {}
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
    lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
    rd = Reader(ctx.new_page())
    rd.open_inbox()
    for em in emails:
        t1 = time.time()
        if "/dashboard/inbox" not in rd.page.url or "threadId=" in rd.page.url:
            rd.open_inbox()
        nodes = [n for n in rd.search(em) if email_of(n.get("display_name")) == em]
        if not nodes:
            missing.append(em)
            print(f"  -- {em}: no conversation found")
            continue
        out = []
        for n in sorted(nodes, key=lambda x: x.get("latest_received_on") or ""):
            tid = n["thread_id"]; before_all[tid] = (em, flags(n))
            emails_ = rd.read_thread(tid, n)
            msgs = [{"id": e.get("email_id"), "date": e.get("received_on"), "from": e.get("email_from"),
                     "ours": any(x in (e.get("email_from") or "").lower() for x in ("glootinfluencers.com", "trysaral.com")),
                     "text": new_part(decode(e.get("body", "")))} for e in sorted(emails_, key=lambda x: x.get("received_on") or "")]
            out.append({"thread_id": tid, "thread_url": f"{INBOX}?threadId={tid}", "subject": n.get("subject"),
                        "stage": (n.get("relationshipStage") or {}).get("title"), "tags": n.get("tags"),
                        "profile_id": n.get("profile_id"), "flags_before": flags(n), "messages": msgs})
        saved[em] = out
        print(f"  ok {em}: {len(out)} thread(s), {sum(len(t['messages']) for t in out)} msgs ({time.time() - t1:.1f}s)")
    # verifier: flags after, for every thread read
    # The search box can't be cleared (the guard blocks 'select'), so: one fresh inbox load; threads on its first
    # page (sorted by her newest message - recent writers are there) are compared from that list; any other email
    # gets its own fresh inbox load + search.
    rd.lists.clear()
    rd.open_inbox()
    first = {e["node"]["thread_id"]: flags(e["node"]) for _, d in rd.lists for e in d["data"]["emails"]["edges"]}
    changed = []
    for em in saved:
        mine = {tid: fb for tid, (e, fb) in before_all.items() if e == em}
        if all(tid in first for tid in mine):
            after = first
        else:
            rd.open_inbox()
            after = {n["thread_id"]: flags(n) for n in rd.search(em)}
        changed += [f"{em} {tid}" for tid, fb in mine.items() if after.get(tid) != fb]
    lg.check()
    b.close()
for em, out in saved.items():                     # files only after the whole run verified (same as read_one)
    if not changed:
        (OUT / "threads" / f"{em}.json").write_text(json.dumps({"email": em, "threads": out}, indent=1, ensure_ascii=False), encoding="utf-8")
print(f"READ {len(saved)} creator(s) in {time.time() - t0:.0f}s | not found {len(missing)} {missing}")
if changed:
    sys.exit(f"VERIFIER: flags changed for {changed} - check Saral (no files written)")
print("verifier OK: no unread/star/archive changes")
