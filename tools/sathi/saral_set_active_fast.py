"""FAST 'check for active affiliates' - Saral part, direct API (27 Nov).
Same job and same rules as saral_set_active.py (that page tool stays as the fallback), but no profile pages:
one guarded browser opens the Saral inbox once for the login, then per creator:
  1. GET  /dashboard/v2/profile/show/<pid>  -> her stage must be POSTED / ONBOARDED / INVITED, else SKIP
     (already ACTIVE AFFILIATE -> only our local record catches up, like the page tool)
  2. POST /dashboard/v2/profile/change/column  body EXACTLY {"profileId": <pid>, "relationshipStageId": ACTIVE_ID}
     (live only; the ONE write allowed in this command)
  3. GET  /dashboard/v2/profile/show/<pid>  again -> must now be ACTIVE AFFILIATE, else STOP
  4. creators.csv status -> affiliate_active (only after step 3 confirmed)
GUARDS: learn_guard network lock aborts every non-GET Saral request; on top of it ONE route lets through only the
exact change POST for the creator currently armed, once. Anything else blocked = STOP. Stops at the first problem.
Every action logged to tools/sathi/output/saral_stage_log.jsonl (method "api").

  python tools/sathi/saral_set_active_fast.py                    dry run (reads only, sends nothing)
  python tools/sathi/saral_set_active_fast.py --live --max 1     change the first candidate only
  python tools/sathi/saral_set_active_fast.py --live --max 9 --only C043,C114
"""
import json
import sys
import time
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools" / "learning")); sys.path.insert(0, str(ROOT / "tools" / "order_status"))
import saral_core as sc
import saral_set_active as sa          # candidates(), _set_status(), log(), FROM_STAGES, CHANGE_URL, ACTIVE_ID
import learn_guard as lg
import read_fast as rf
from read_threads import Reader
from playwright.sync_api import sync_playwright

API = "https://api.getsaral.com/dashboard"


class Stop(Exception):
    pass


def main():
    a = sys.argv[1:]
    live = "--live" in a
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    mx = int(a[a.index("--max") + 1]) if "--max" in a else None
    if live and not mx:
        sys.exit("--live needs --max N (first live run: --max 1)")
    rp = a[a.index("--report") + 1] if "--report" in a else None   # the user 29 Nov: JSON summary for the app button
    R = {"live": live, "planned": [], "already": [], "skipped": [], "results": [], "flags": [], "stopped": False, "stop_reason": ""}
    cands = sa.candidates(only)
    bad = [c for c in cands if not c["pid"]]
    if bad:
        print("NO SARAL PROFILE LINK (skipped):", ", ".join(c["creator_id"] for c in bad))
        R["flags"] += [f"{c['creator_id']} {c['name']}: no Saral profile link - skipped" for c in bad]
    cands = [c for c in cands if c["pid"]]
    names = {v: k for k, v in sc.stage_ids().items() if k in ("POSTED", "ONBOARDED", "INVITED")}
    names[sa.ACTIVE_ID] = "ACTIVE AFFILIATE"
    print(f"{'LIVE' if live else 'DRY RUN'} (direct API): {len(cands)} candidate(s){f', max {mx} change(s)' if live else ''}")
    t0 = time.time()
    armed = {"body": None, "sent": 0}

    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(sc.SESSION))
        lg.install_network_lock(ctx); lg.install(ctx)        # blocks every non-GET Saral request (registered first)

        def allow_change(route):                              # registered last = runs first
            r = route.request
            if live and r.method == "POST" and r.url.split("?")[0] == sa.CHANGE_URL and armed["body"] is not None:
                try:
                    body = json.loads(r.post_data or "")
                except Exception:
                    body = None
                if body == armed["body"] and armed["sent"] == 0:
                    armed["sent"] += 1
                    return route.continue_()
            return route.fallback()                           # -> network lock: aborted + recorded as unexpected
        ctx.route("**/*", allow_change)

        page = ctx.new_page()
        api = rf.Api(page)
        Reader(page).open_inbox()

        def stage(pid):
            sid = ((api.get(f"{API}/v2/profile/show/{pid}") or {}).get("data") or {}).get("relationshipStageId") or ""
            return names.get(sid, sid or "?")

        changed = 0
        try:
            for c in cands:
                if live and changed >= mx:
                    break
                before = stage(c["pid"])
                if before == "ACTIVE AFFILIATE":
                    if live:
                        sa._set_status(c["creator_id"])
                    sa.log({"creator_id": c["creator_id"], "result": "already active in Saral", "live": live, "method": "api"})
                    print(f"  ALREADY {c['creator_id']} {c['name']}: Saral already ACTIVE AFFILIATE" + (" (our record updated)" if live else ""))
                    R["already"].append({"creator_id": c["creator_id"], "name": c["name"]})
                    continue
                if before not in sa.FROM_STAGES:
                    sa.log({"creator_id": c["creator_id"], "result": "skipped", "stage": before, "live": live, "method": "api"})
                    print(f"  SKIP {c['creator_id']} {c['name']}: Saral stage is {before!r}, not POSTED / ONBOARDED / INVITED")
                    R["skipped"].append({"creator_id": c["creator_id"], "name": c["name"], "why": f"Saral stage {before}"})
                    continue
                if not live:
                    sa.log({"creator_id": c["creator_id"], "result": "dry run", "stage": before, "method": "api"})
                    print(f"  DRY {c['creator_id']} {c['name']}: {before} -> would change to ACTIVE AFFILIATE")
                    R["planned"].append({"creator_id": c["creator_id"], "name": c["name"], "action": f"{before} -> ACTIVE AFFILIATE"})
                    continue
                body = {"profileId": c["pid"], "relationshipStageId": sa.ACTIVE_ID}
                armed.update(body=body, sent=0)
                res = page.evaluate("async ([u,h,b]) => { const r = await fetch(u, {method:'POST', headers: Object.assign({'content-type':'application/json'}, h), body: JSON.stringify(b)});"
                                    " return {s: r.status}; }", [sa.CHANGE_URL, api.hdr, body])
                armed.update(body=None)
                lg.check()
                if armed["sent"] != 1:
                    raise Stop(f"{c['creator_id']}: the change request was not sent exactly once ({armed['sent']})")
                if res["s"] not in (200, 201):
                    raise Stop(f"{c['creator_id']}: Saral answered HTTP {res['s']} to the change")
                after = stage(c["pid"])
                sa.log({"creator_id": c["creator_id"], "result": "changed" if after == "ACTIVE AFFILIATE" else "NOT CONFIRMED",
                        "before": before, "after": after, "live": True, "method": "api"})
                if after != "ACTIVE AFFILIATE":
                    raise Stop(f"{c['creator_id']}: after the change Saral shows {after!r}, not ACTIVE AFFILIATE")
                sa._set_status(c["creator_id"], before)
                changed += 1
                print(f"  CHANGED {c['creator_id']} {c['name']}: {before} -> ACTIVE AFFILIATE (confirmed in Saral)", flush=True)
                R["results"].append(f"CHANGED {c['creator_id']} {c['name']}: {before} -> ACTIVE AFFILIATE")
            lg.check()
        except (Stop, lg.Stop) as e:
            R.update(stopped=True, stop_reason=str(e))
            print("STOPPED:", e); sa.log({"result": "STOPPED", "why": str(e), "live": live, "method": "api"})
        except Exception as e:
            R.update(stopped=True, stop_reason=f"{type(e).__name__}: {str(e)[:200]}")
            print(f"STOPPED: {type(e).__name__}: {str(e)[:200]}")
            sa.log({"result": "STOPPED", "why": type(e).__name__, "live": live, "method": "api"})
        finally:
            b.close()
    print(f"done in {time.time() - t0:.0f}s")
    if rp:
        pathlib.Path(rp).write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
