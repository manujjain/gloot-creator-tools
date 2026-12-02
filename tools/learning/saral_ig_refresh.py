"""Refresh step (the user 18 Nov): read-only Saral. For creators in the threads the Refresh just checked whose Instagram
handle is empty or not Saral-verified, read the Instagram profile LINK from her Saral profile data (captured while
her thread opens, guarded exactly like saral_profile_links.py / read_one.py: headless, learn_guard, only the Reader
search box is typed in, Saral profile pages are never opened), run the flag verifier, and only then hand the links to
creators_lib.set_handles_from_saral (the ONE handle writer). Capped per run; the rest are done on later refreshes.

  python saral_ig_refresh.py [--quick] [--cap 15] [--budget 90] [--emails a@x.com,b@y.com] [--dry]

Candidates (from stamp_result.json, written by the scan just before): cards whose thread was re-checked, creators who
wrote with no card, then (full refresh) every other thread; newest message first. Skipped: no creators.csv row yet,
handle already verified, "no Instagram link on Saral" recorded in the last 14 days, a failed read in the last 3 days.
Writes: creators.csv (only through set_handles_from_saral, not with --dry) and output/saral_ig_state.json
(email -> last attempt; no links/tokens). Prints one IG_CHECK line.
"""
import argparse
import csv
import datetime as dt
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "order_status")); sys.path.insert(0, str(ROOT / "tools" / "registry"))
import creators_lib as cl

RQ = HERE / "reply_queue"
STATE = HERE / "output" / "saral_ig_state.json"
NO_LINK_DAYS, FAIL_DAYS = 14, 3


def _days_since(s):
    try:
        return (dt.date.today() - dt.date.fromisoformat(str(s)[:10])).days
    except ValueError:
        return 999


def candidates(quick, cap, only=None):
    with cl.CSV.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    by_e = {}
    for r in rows:
        if (r.get("email") or "").strip():
            by_e.setdefault(r["email"].strip().lower(), r)
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    if only:
        pool = [(0, "", e.strip().lower()) for e in only if e.strip()]
    else:
        res = json.loads((RQ / "stamp_result.json").read_text(encoding="utf-8"))
        live = json.loads((RQ / "live_stamps.json").read_text(encoding="utf-8")).get("threads", {})
        last = {}
        for v in live.values():
            e = (v.get("email") or "").lower()
            t = max(x for x in (v.get("her_last"), v.get("our_last"), "") if x is not None)
            if e and t > last.get(e, ""):
                last[e] = t
        pool = [(0, last.get((c.get("email") or "").lower(), ""), (c.get("email") or "").lower())
                for c in res.get("changed", []) if not c.get("not_rechecked")]
        pool += [(1, x.get("her_last") or "", (x.get("email") or "").lower()) for x in res.get("she_wrote_last_no_card", [])]
        pool += [(2, last.get((c.get("email") or "").lower(), ""), (c.get("email") or "").lower())
                 for c in res.get("current", []) if not c.get("not_rechecked")]
        if not quick:
            pool += [(3, t, e) for e, t in last.items()]
    pool.sort(key=lambda x: x[1], reverse=True)          # newest first ...
    pool.sort(key=lambda x: x[0])                        # ... within each priority (stable sort)
    out, seen, skipped = [], set(), {"no row": 0, "verified": 0, "no link recently": 0, "failed recently": 0}
    for _, _, e in pool:
        if not e or e in seen:
            continue
        seen.add(e)
        r = by_e.get(e)
        if not r:
            skipped["no row"] += 1; continue
        if cl.handle_verified(r):
            skipped["verified"] += 1; continue
        src = r.get(cl.HANDLE_SOURCE) or ""
        if src.startswith("saral-none") and _days_since(src.split()[-1]) < NO_LINK_DAYS and not only:
            skipped["no link recently"] += 1; continue
        st = state.get(e) or {}
        if st.get("error") and _days_since(st.get("at", "")) < FAIL_DAYS and not only:
            skipped["failed recently"] += 1; continue
        out.append({"creator_id": r["creator_id"], "email": e})
        if len(out) >= cap:
            break
    return out, skipped


def read_links(todo, budget):
    """Guarded read (same method as saral_profile_links.py). -> (results, verifier_ok, verdict)."""
    import learn_guard as lg
    import check_orders as co
    from read_threads import Reader, email_of, flags
    from playwright.sync_api import sync_playwright
    t0 = time.time()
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
        for c in todo:
            if time.time() - t0 > budget:
                break
            email = c["email"]
            rec = {"creator_id": c["creator_id"], "email": email, "instagram_url": None, "all_urls": [], "error": None}
            try:
                rd.open_inbox()
                nodes = [n for n in rd.search(email) if email_of(n.get("display_name")) == email]
                if not nodes:
                    rec["error"] = "no conversation found for email"
                else:
                    n = sorted(nodes, key=lambda x: x.get("latest_received_on") or "")[-1]
                    tid = n["thread_id"]; snap[tid] = (email, flags(n))
                    pid = n.get("profile_id") or ""
                    before = set(profiles)
                    rd.read_thread(tid, n)
                    for _ in range(10):                  # wait up to ~10 s for the profile panel data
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
                        rec["all_urls"] = cl.ig_urls(prof)
                        rec["instagram_url"] = rec["all_urls"][0] if rec["all_urls"] else None
            except lg.Stop:
                raise
            except Exception as ex:
                rec["error"] = f"{type(ex).__name__}: {str(ex).splitlines()[0][:150] if str(ex) else ''}"
            lg.check()
            results.append(rec)
        changed = []
        for tid, (email, bf) in snap.items():           # verifier: flags of every opened thread unchanged
            rd.open_inbox()
            after = {n["thread_id"]: flags(n) for n in rd.search(email)}
            if tid in after and after[tid] != bf:
                changed.append((email, tid))
        lg.check()
        b.close()
    if changed:
        return results, False, f"FLAGS CHANGED on {changed}"
    return results, True, f"OK: no unread/star/archive/bin changes on {len(snap)} opened threads"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--cap", type=int, default=15)
    ap.add_argument("--budget", type=int, default=0, help="seconds; default 90 (full) / 45 (quick)")
    ap.add_argument("--emails", default="")
    ap.add_argument("--dry", action="store_true", help="read Saral, write nothing (show what would change)")
    a = ap.parse_args()
    with cl.CSV.open(encoding="utf-8", newline="") as fh:
        head = next(csv.reader(fh))
    if cl.HANDLE_SOURCE not in head:
        print("IG_CHECK off | creators.csv has no handle_source column yet (tools/registry/handle_backfill.py --apply)")
        return 0
    todo, skipped = candidates(a.quick, a.cap, [x for x in a.emails.split(",") if x] or None)
    if not todo:
        print(f"IG_CHECK nothing to check | skipped {skipped}")
        return 0
    results, ok, verdict = read_links(todo, a.budget or (45 if a.quick else 90))
    if not ok:
        print(f"IG_CHECK STOPPED: VERIFIER {verdict} - nothing written, check Saral")
        return 1
    good = [r for r in results if not r["error"]]
    wrote = cl.set_handles_from_saral([{"creator_id": r["creator_id"], "email": r["email"], "instagram_url": r["instagram_url"] or "",
                                        "all_urls": r["all_urls"], "source": "saral-reader"} for r in good], dry=a.dry)
    if not a.dry:
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            state = {}
        now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        for r in results:
            state[r["email"]] = {"at": now, "error": r["error"], "found": bool(r["instagram_url"])}
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {}
    for w in wrote:
        counts[w["result"]] = counts.get(w["result"], 0) + 1
    fails = [r for r in results if r["error"]]
    print(f"IG_CHECK {'DRY ' if a.dry else ''}read {len(results)} of {len(todo)} | {counts} | failed {len(fails)} | "
          f"skipped {skipped} | verifier {verdict}")
    for w in wrote:
        print(f"  IG {w['creator_id']} {w['email']}: @{w['old'] or '-'} -> {('@' + w['new']) if w.get('new') else '-'} | {w['result']}")
    for r in fails:
        print(f"  IG_FAIL {r['creator_id']} {r['email']}: {r['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
