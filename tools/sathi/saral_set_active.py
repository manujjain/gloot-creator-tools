"""'Check for active affiliates' - Saral part (the user 18 Nov). Moves a creator's Saral stage POSTED -> ACTIVE AFFILIATE,
ONLY for creators that are Active in Sathi (data/sathi_affiliates.csv, written by sathi_read.py), matched by Creator ID.

STRICT RULES (never widen without the user's explicit yes in chat):
- Exactly ONE kind of change request may leave the browser:
    POST https://api.getsaral.com/dashboard/v2/profile/change/column
    body EXACTLY {"profileId": <this creator's Saral profile id>, "relationshipStageId": "6aedb233dd60072a9188a071"}
  (6aedb233dd60072a9188a071 = ACTIVE AFFILIATE, read from Saral's own stage list on 18 Nov). Every other request that is
  not a GET / known page-load read is ABORTED. Any aborted Saral request other than the known page extras STOPS the run.
- Only two clicks per creator: the stage dropdown (.iiv-header-right .right-select-container) and the ONE visible option
  whose text is exactly "Active Affiliate". No typing, no other element, no dialogs confirmed.
- Before clicking, the dropdown must show exactly "POSTED" or "ONBOARDED" (the user 20 Nov: some creators are onboarded as
  affiliates without posting; they go ONBOARDED -> ACTIVE AFFILIATE directly, never via Posted). Otherwise skipped.
- After the change the page is reloaded and the dropdown must show "ACTIVE AFFILIATE"; anything else STOPS the run.
- Default is a DRY RUN: the change request is captured and CANCELLED (nothing changes in Saral).
- --live needs --max N (first live run: 1). Stops at the first problem. Every action is logged to
  tools/sathi/output/saral_stage_log.jsonl. creators.csv status -> affiliate_active only after Saral confirmed.

  python tools/sathi/saral_set_active.py                       dry run for every candidate
  python tools/sathi/saral_set_active.py --live --max 1        change the first candidate only
  python tools/sathi/saral_set_active.py --live --max 1 --only C034
"""
import csv
import datetime as dt
import json
import pathlib
import re
import sys
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools" / "registry"))
FROM_STAGES = {"POSTED", "ONBOARDED", "INVITED"}   # the user 20 Nov: Onboarded -> Active directly; 23 Nov: + INVITED (new stage)
SESSION = ROOT / "tools" / "order_status" / "saral_session.json"
LOG = HERE / "output" / "saral_stage_log.jsonl"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CHANGE_URL = "https://api.getsaral.com/dashboard/v2/profile/change/column"
ACTIVE_ID = "6aedb233dd60072a9188a071"
READS = ("/inbound/applications", "/blacklist-influencers", "/get-conversion-rates", "/connected-brands",
         "/get-intelligent-name", "/profile/threads", "/activation-campaigns/", "/list-campaigns", "/contracts/list",
         "/post-tracking/", "/logPost/refresh-log-posts")
TOKEN = re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")
PROFILE_RE = re.compile(r"^https://app\.getsaral\.com/dashboard/profile/[0-9a-f]{24}/([0-9a-f]{24})/?$")


class Stop(Exception):
    pass


def log(rec):
    LOG.parent.mkdir(exist_ok=True)
    rec["at"] = dt.datetime.now(IST).isoformat(timespec="seconds")
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def candidates(only):
    active = set()
    with (ROOT / "data" / "sathi_affiliates.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["sathi_status"].strip().lower() == "active" and r["creator_id"].strip():
                active.add(r["creator_id"].strip())
    out = []
    with (ROOT / "data" / "creators.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            # --only also re-checks creators already affiliate_active in our records (e.g. skipped earlier while ONBOARDED)
            if r["creator_id"] in active and (r["creator_id"] in only if only else r["status"] != "affiliate_active"):
                m = PROFILE_RE.match((r.get("saral_profile") or "").strip())
                out.append({"creator_id": r["creator_id"], "name": r["name"], "url": r["saral_profile"].strip(),
                            "pid": m.group(1) if m else None})
    return out


def one(ctx, c, live):
    state = {"allowed_sent": 0, "unexpected": []}

    def guard(route):
        rq = route.request
        u = rq.url.split("?")[0]
        if rq.method in ("GET", "OPTIONS", "HEAD") or ("getsaral" in u and any(k in u for k in READS)):
            return route.continue_()
        if rq.method == "POST" and u == CHANGE_URL:
            try:
                body = json.loads(rq.post_data or "")
            except Exception:
                body = None
            if body == {"profileId": c["pid"], "relationshipStageId": ACTIVE_ID} and live and state["allowed_sent"] == 0:
                state["allowed_sent"] += 1
                return route.continue_()
            state["captured"] = body
            return route.abort()
        if "getsaral" in u and not u.endswith("/profile/update/" + (c["pid"] or "")):
            state["unexpected"].append(rq.method + " " + u + " " + TOKEN.sub("<token>", rq.post_data or "")[:200])
        return route.abort()

    page = ctx.new_page()
    page.route("**/*", guard)
    try:
        page.goto(c["url"])
        page.wait_for_timeout(8000)
        sel = page.locator(".iiv-header-right .right-select-container")
        if sel.count() != 1:
            raise Stop(f"{c['creator_id']}: stage dropdown not found exactly once ({sel.count()})")
        before = sel.inner_text().strip()
        if before.upper() == "ACTIVE AFFILIATE":          # already moved (e.g. by the user): only our local record catches up
            if live:
                _set_status(c["creator_id"])
            log({"creator_id": c["creator_id"], "result": "already active in Saral", "live": live})
            return f"ALREADY {c['creator_id']} {c['name']}: Saral already ACTIVE AFFILIATE" + (" (our record updated)" if live else "")
        if before.upper() not in FROM_STAGES:
            log({"creator_id": c["creator_id"], "result": "skipped", "stage": before, "live": live})
            return f"SKIP {c['creator_id']} {c['name']}: Saral stage is {before!r}, not POSTED / ONBOARDED"
        sel.click()
        page.wait_for_timeout(1500)
        # ONLY an item of the open stage menu (MUI menu item), never timeline/history text with the same words
        opt = page.locator("li.MuiMenuItem-root").filter(has_text=re.compile(r"^\s*Active Affiliate\s*$", re.I))
        vis = [i for i in range(opt.count()) if opt.nth(i).is_visible()]
        if len(vis) != 1:
            raise Stop(f"{c['creator_id']}: expected exactly 1 visible 'Active Affiliate' menu item, found {len(vis)}")
        opt.nth(vis[0]).click()
        page.wait_for_timeout(4000)
        if state["unexpected"]:
            raise Stop(f"{c['creator_id']}: unexpected request(s) blocked: {state['unexpected'][:3]}")
        if not live:
            ok = state.get("captured") == {"profileId": c["pid"], "relationshipStageId": ACTIVE_ID}
            log({"creator_id": c["creator_id"], "result": "dry run", "stage": before, "captured_ok": ok})
            if not ok:
                raise Stop(f"{c['creator_id']}: dry run captured an unexpected change request: {state.get('captured')}")
            return f"DRY {c['creator_id']} {c['name']}: {before.upper()} -> would send the Active Affiliate change (cancelled)"
        if state["allowed_sent"] != 1:
            raise Stop(f"{c['creator_id']}: the change request was not sent exactly once ({state['allowed_sent']}); captured {state.get('captured')}")
        page.reload()
        page.wait_for_timeout(8000)
        after = page.locator(".iiv-header-right .right-select-container").inner_text().strip()
        log({"creator_id": c["creator_id"], "result": "changed" if after.upper() == "ACTIVE AFFILIATE" else "NOT CONFIRMED",
             "before": before, "after": after, "live": True})
        if after.upper() != "ACTIVE AFFILIATE":
            raise Stop(f"{c['creator_id']}: after the change Saral shows {after!r}, not ACTIVE AFFILIATE")
        _set_status(c["creator_id"], before.upper())
        return f"CHANGED {c['creator_id']} {c['name']}: {before.upper()} -> ACTIVE AFFILIATE (confirmed in Saral)"
    finally:
        page.close()


def _set_status(cid, before="POSTED"):
    """creators.csv status -> affiliate_active for this creator only (after Saral confirmed)."""
    p = ROOT / "data" / "creators.csv"
    with p.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    h = rows[0]
    ii, ist, ino = h.index("creator_id"), h.index("status"), h.index("notes")
    for r in rows[1:]:
        if r[ii] == cid:
            r[ist] = "affiliate_active"
            r[ino] = (r[ino] + " | " if r[ino] else "") + f"{dt.date.today()}: Saral stage {before} -> ACTIVE AFFILIATE (Sathi active)"+ (" - NOT posted, onboarded as affiliate directly" if before == "ONBOARDED" else "")
    tmp = p.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)
    tmp.replace(p)


def main():
    a = sys.argv[1:]
    live = "--live" in a
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    mx = int(a[a.index("--max") + 1]) if "--max" in a else None
    if live and not mx:
        sys.exit("--live needs --max N (first live run: --max 1)")
    cands = candidates(only)
    bad = [c for c in cands if not c["pid"]]
    if bad:
        print("NO SARAL PROFILE LINK (skipped):", ", ".join(c["creator_id"] for c in bad))
    cands = [c for c in cands if c["pid"]][: (mx or None)]
    print(f"{'LIVE' if live else 'DRY RUN'}: {len(cands)} creator(s)")
    done = []
    with sync_playwright() as pw:
        for c in cands:                                   # a fresh browser per creator: one crash can't affect the next
            b = pw.chromium.launch(headless=True)
            try:
                ctx = b.new_context(storage_state=str(SESSION), viewport={"width": 1400, "height": 900})
                line = one(ctx, c, live)
                print(" ", line, flush=True); done.append(line)
            except Stop as e:
                print("STOPPED:", e); log({"result": "STOPPED", "why": str(e), "live": live})
                return
            except Exception as e:                        # any other error: stop, never guess
                print(f"STOPPED: {c['creator_id']}: {type(e).__name__}: {str(e)[:200]}")
                log({"result": "STOPPED", "creator_id": c["creator_id"], "why": f"{type(e).__name__}", "live": live})
                return
            finally:
                try:
                    b.close()
                except Exception:
                    pass


if __name__ == "__main__":
    main()
