"""Read-only: for each creator email, search the Saral inbox (the only typing allowed), open her thread while capturing
her Saral profile API response, and record the Instagram profile LINK found in it. Re-checks flags at the end (verifier).
Writes nothing but output/saral_profile_links_raw.json. Guarded exactly like read_one.py.
Usage: python tools/learning/saral_profile_links.py tools/learning/output/saral_checker_todo.json"""
import json, re, sys, pathlib, time
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "order_status"))
import learn_guard as lg
import check_orders as co
from read_threads import Reader, email_of, flags, OUT
from playwright.sync_api import sync_playwright

TODO = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))["creators"]
RAW = OUT / "saral_profile_links_raw.json"
NOT_PROFILE = {"p", "reel", "reels", "stories", "explore", "tv", "accounts", "direct", ""}
URL_RE = re.compile(r'https?://(?:www\.|m\.)?instagram\.com/[^"\s\\<>]*', re.I)


def ig_urls(obj):
    s = json.dumps(obj, ensure_ascii=False).replace("\\/", "/")
    out = []
    for u in URL_RE.findall(s):
        seg = u.split("instagram.com/", 1)[1].split("?")[0].split("#")[0].strip("/").split("/")[0]
        if seg.lower() not in NOT_PROFILE and u not in out:
            out.append(u)
    return out


profiles, results, snap = {}, [], {}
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
    rd = Reader(page)
    for i, c in enumerate(TODO, 1):
        email = c["email"].lower().strip()
        rec = {"creator_id": c["creator_id"], "email": email, "instagram_url": None, "all_urls": [], "profile_id": None, "error": None}
        try:
            rd.open_inbox()
            nodes = [n for n in rd.search(email) if email_of(n.get("display_name")) == email]
            if not nodes:
                rec["error"] = "no conversation found for email"
            else:
                n = sorted(nodes, key=lambda x: x.get("latest_received_on") or "")[-1]
                tid = n["thread_id"]; snap[tid] = (email, flags(n))
                pid = n.get("profile_id") or ""
                rec["profile_id"] = pid; rec["thread_id"] = tid
                before = set(profiles)
                rd.read_thread(tid, n)
                for _ in range(10):                      # wait up to ~10s for the profile panel data
                    if pid and pid in profiles:
                        break
                    page.wait_for_timeout(1000)
                prof = profiles.get(pid) if pid else None
                if prof is None:
                    new = [k for k in profiles if k not in before]
                    prof = profiles[new[-1]] if len(new) == 1 else None
                if prof is None:
                    rec["error"] = "profile response not captured"
                else:
                    rec["all_urls"] = ig_urls(prof)
                    rec["instagram_url"] = rec["all_urls"][0] if rec["all_urls"] else None
        except lg.Stop:
            raise
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {str(e).splitlines()[0][:150]}"
        lg.check()
        results.append(rec)
        print(f"[{i}/{len(TODO)}] {c['creator_id']} {email} -> {rec['instagram_url']} {rec['error'] or ''}", flush=True)
        RAW.write_text(json.dumps({"taken": time.strftime("%Y-%m-%d %H:%M"), "verifier": "pending", "results": results},
                                  indent=1, ensure_ascii=False), encoding="utf-8")
    # verifier: search each opened creator again and compare flags
    changed = []
    for tid, (email, bf) in snap.items():
        rd.open_inbox()
        after = {n["thread_id"]: flags(n) for n in rd.search(email)}
        if tid in after and after[tid] != bf:
            changed.append((email, tid, bf, after[tid]))
        elif tid not in after:
            print(f"  verifier: thread {tid} ({email}) not in search results")
    lg.check()
    b.close()
verdict = f"FLAGS CHANGED: {changed}" if changed else f"OK: no unread/star/archive/bin changes on {len(snap)} opened threads"
RAW.write_text(json.dumps({"taken": time.strftime("%Y-%m-%d %H:%M"), "verifier": verdict, "results": results},
                          indent=1, ensure_ascii=False), encoding="utf-8")
print("VERIFIER", verdict)
if changed:
    sys.exit(1)
