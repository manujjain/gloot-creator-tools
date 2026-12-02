"""Read-only: open the given threads by URL (doesn't mark them read), capture messages + Instagram handle from the profile panel.
Usage: python read_ids.py out.json start_position tid1:email1 tid2:email2 ...   (flags verified before/after via the list)"""
import json, re, sys, time, pathlib
ROOT = pathlib.Path(r"C:/projects/Glootnu agent/gloot-influence-os/tools/learning")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT.parent / "order_status"))
import learn_guard as lg
import check_orders as co
from read_threads import Reader, decode, new_part, email_of, flags, INBOX
from playwright.sync_api import sync_playwright

out_path = pathlib.Path(sys.argv[1]); pos0 = int(sys.argv[2])
pairs = [a.split(":", 1) for a in sys.argv[3:]]
profiles = {}
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
    lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
    page = ctx.new_page()
    def on_prof(r):
        try:
            if r.request.method == "GET" and "/dashboard/v2/profile/show/" in r.url:
                profiles[r.url.rstrip("/").split("/")[-1].split("?")[0]] = r.json()
        except Exception:
            pass
    ctx.on("response", on_prof)
    rd = Reader(page); rd.open_inbox()
    out = []
    for k, (tid, em) in enumerate(pairs, pos0):
        nodes = [n for n in rd.search(em) if n["thread_id"] == tid]
        if not nodes:
            print("not found", em); continue
        n = nodes[0]; before = flags(n)
        emails = rd.read_thread(tid, n); page.wait_for_timeout(1500)
        pj = json.dumps(profiles.get(n.get("profile_id") or "", {}))
        ig = re.search(r'instagram\.com/([A-Za-z0-9_.]+)', pj)
        out.append({"position": k, "email": email_of(n.get("display_name")), "display_name": n.get("display_name"),
                    "subject": n.get("subject"), "stage": (n.get("relationshipStage") or {}).get("title"), "tags": n.get("tags"),
                    "thread_url": f"{INBOX}?threadId={tid}", "profile_id": n.get("profile_id"), "flags_before": before,
                    "instagram": ig.group(1) if ig else None,
                    "messages": [{"date": e.get("received_on"), "from": e.get("email_from"),
                                  "ours": "glootinfluencers.com" in (e.get("email_from") or ""),
                                  "text": new_part(decode(e.get("body", "")))}
                                 for e in sorted(emails, key=lambda x: x.get("received_on") or "")]})
        print(f"read #{k} {em} msgs={len(out[-1]['messages'])} ig={out[-1]['instagram']}", flush=True)
        rd.open_inbox()
        after = [x for x in rd.search(em) if x["thread_id"] == tid]
        if after and flags(after[0]) != before:
            raise lg.Stop(f"VERIFIER: flags changed for {em}")
    lg.check(); b.close()
out_path.write_text(json.dumps({"taken": time.strftime("%Y-%m-%d %H:%M"), "threads": out}, indent=1, ensure_ascii=False), encoding="utf-8")
print("saved", len(out))
