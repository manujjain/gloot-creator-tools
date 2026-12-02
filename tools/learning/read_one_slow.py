"""Read ONE creator's conversation(s) by email - read-only, guarded by learn_guard.
Search box (the only typing allowed) -> record flags -> open thread by URL -> save -> re-check flags.
Usage: python tools/learning/read_one.py someone@example.com"""
import json, sys, pathlib
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "order_status"))
import learn_guard as lg
import check_orders as co
from read_threads import Reader, decode, new_part, email_of, flags, INBOX, OUT
from playwright.sync_api import sync_playwright

EMAIL = sys.argv[1].lower().strip()
(OUT / "threads").mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
    lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
    rd = Reader(ctx.new_page())
    rd.open_inbox()
    nodes = [n for n in rd.search(EMAIL) if email_of(n.get("display_name")) == EMAIL]
    if not nodes:
        sys.exit(f"No conversation found for {EMAIL}")
    out = []
    for n in sorted(nodes, key=lambda x: x.get("latest_received_on") or ""):
        tid = n["thread_id"]; before = flags(n)
        emails = rd.read_thread(tid, n)
        msgs = [{"id": e.get("email_id"), "date": e.get("received_on"), "from": e.get("email_from"), "ours": any(x in (e.get("email_from") or "").lower() for x in ("glootinfluencers.com", "trysaral.com")),
                 "text": new_part(decode(e.get("body", "")))} for e in sorted(emails, key=lambda x: x.get("received_on") or "")]
        out.append({"thread_id": tid, "thread_url": f"{INBOX}?threadId={tid}", "subject": n.get("subject"),
                    "stage": (n.get("relationshipStage") or {}).get("title"), "tags": n.get("tags"),
                    "profile_id": n.get("profile_id"), "flags_before": before, "messages": msgs})
    rd.open_inbox()
    after = {n["thread_id"]: flags(n) for n in rd.search(EMAIL)}
    changed = [t["thread_id"] for t in out if after.get(t["thread_id"]) != t["flags_before"]]
    lg.check()
    b.close()
if changed:
    sys.exit(f"VERIFIER: flags changed for {changed} - check Saral")
(OUT / "threads" / f"{EMAIL}.json").write_text(json.dumps({"email": EMAIL, "threads": out}, indent=1, ensure_ascii=False), encoding="utf-8")
for t in out:
    print(f"== {t['subject']} | stage {t['stage']} | {len(t['messages'])} msgs | flags {t['flags_before']} | {t['thread_url']}")
    for m in t["messages"]:
        print(f"--- {m['date'][:16]} {'GLOOT' if m['ours'] else 'CREATOR'}\n{m['text'][:1500]}\n")
print("verifier OK: no unread/star/archive changes")
