"""DIRECT-API writer for the Saral stage tools (27 Nov 2026, with full guards).
Used by saral_codes.py ("generate codes") and saral_stages.py ("check stages") on --live runs instead of clicking
profile pages (old page path: --pages). saral_set_active_fast.py does the same for "check for active affiliates".

GUARDS (never widen without the user's explicit yes in chat):
- One headless browser, logged in from the saved Saral session, Saral inbox opened once for the authorization.
- learn_guard network lock: EVERY non-GET Saral request is aborted and STOPS the run, except:
- ONE armed request at a time, sent at most ONCE, body compared EXACTLY:
    stage : POST /dashboard/v2/profile/change/column  {"profileId": <her pid>, "relationshipStageId": <learned id>}
    coupon: POST /dashboard/v2/affiliate/coupon/create  = the body Saral's own Generate popup sends (learned once by
            `python tools/sathi/saral_direct.py --learn-coupon C123`, captured + CANCELLED, pinned in
            output/saral_stage_ids.json as COUPON_BODY) with only influencerId = her pid.
- BEFORE every write her stage (and code) is re-read from Saral; it must still be what the caller expects.
- AFTER every write it is read again: the stage must be the target / a code must exist, else Stop.
- Tokens are never printed or stored. Every action is logged (saral_stage_log.jsonl, "method": "api").
"""
import json
import sys
import time
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools" / "learning")); sys.path.insert(0, str(ROOT / "tools" / "order_status"))
import saral_core as sc
import saral_fast as sf
import learn_guard as lg
import read_fast as rf
from read_threads import Reader

API = "https://api.getsaral.com/dashboard"
Stop = sc.Stop


def coupon_template():
    t = sc.stage_ids().get("COUPON_BODY")
    if not isinstance(t, dict) or set(t) != {"discountTemplateId", "enforceNonNumericCoupon", "influencerId", "makePrimary"}:
        raise Stop("no learned COUPON_BODY (run: python tools/sathi/saral_direct.py --learn-coupon C123)")
    if t["discountTemplateId"] != sc.stage_ids().get("DEFAULT_DISCOUNT_TEMPLATE") or t["makePrimary"] is not True:
        raise Stop("learned COUPON_BODY is not Default Discount Template + Make Primary")
    return t


class Direct:
    def __init__(self, live):
        self.live = live
        self.armed = None            # (url, exact body)
        self.sent = 0

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self.b = self._pw.chromium.launch(channel="chrome", headless=True)
        ctx = self.b.new_context(storage_state=str(sc.SESSION))
        lg.install_network_lock(ctx); lg.install(ctx)          # registered first = fallback for everything

        def allow(route):                                      # registered last = runs first
            r = route.request
            if self.live and self.armed and r.method == "POST" and r.url.split("?")[0] == self.armed[0]:
                try:
                    body = json.loads(r.post_data or "")
                except Exception:
                    body = None
                if body == self.armed[1] and self.sent == 0:
                    self.sent += 1
                    return route.continue_()
            return route.fallback()
        ctx.route("**/*", allow)
        self.page = ctx.new_page()
        self.api = rf.Api(self.page)
        Reader(self.page).open_inbox()
        self.names = {v: k for k, v in sc.stage_ids().items() if k in ("POSTED", "ONBOARDED", "INVITED")}
        self.names[sc.ACTIVE_ID] = "ACTIVE AFFILIATE"
        return self

    def __exit__(self, *exc):
        try:
            self.b.close(); self._pw.stop()
        except Exception:
            pass

    # ---------------- reads
    def stage(self, pid):
        sid = ((self.api.get(f"{API}/v2/profile/show/{pid}") or {}).get("data") or {}).get("relationshipStageId") or ""
        return self.names.get(sid, sid or "?")

    def code(self, pid):
        return sf.code_of((self.api.get(f"{API}/v2/affiliate/{pid}") or {}).get("data"))

    # ---------------- the one armed write
    def _post(self, url, body, tag):
        if not self.live:
            raise Stop("internal: write called on a dry run")
        self.armed, self.sent = (url, body), 0
        try:
            res = self.page.evaluate("async ([u,h,b]) => { const r = await fetch(u, {method:'POST', headers: Object.assign("
                                     "{'content-type':'application/json'}, h), body: JSON.stringify(b)});"
                                     " let j = null; try { j = await r.json(); } catch (e) {} return {s: r.status, j}; }",
                                     [url, self.api.hdr, body])
        finally:
            self.armed = None
        lg.check()
        if self.sent != 1:
            raise Stop(f"{tag}: the request was not sent exactly once ({self.sent})")
        if res["s"] not in (200, 201):
            raise Stop(f"{tag}: Saral answered HTTP {res['s']}")
        return res.get("j")

    def change_stage(self, c, allowed_from, want):
        """Re-read stage (must be in allowed_from), send the exact change, re-read (must be want). -> before."""
        tag = f"{c['creator_id']} {c['name']}"
        sid = sc.ACTIVE_ID if want == "ACTIVE AFFILIATE" else sc.stage_ids().get(want)
        if not sid:
            raise Stop(f"{tag}: no learned id for stage {want}")
        before = self.stage(c["pid"])
        if before not in allowed_from:
            raise Stop(f"{tag}: Saral stage is now {before}, expected one of {sorted(allowed_from)} - not changed")
        self._post(sc.CHANGE_URL, {"profileId": c["pid"], "relationshipStageId": sid}, tag)
        after = self.stage(c["pid"])
        sc.log({"creator_id": c["creator_id"], "result": "changed" if after == want else "NOT CONFIRMED",
                "from": before, "to": want, "after": after, "live": True, "method": "api"})
        if after != want:
            raise Stop(f"{tag}: after the change Saral shows {after!r}, not {want}")
        return before

    def generate(self, c, allowed_from):
        """Re-read (stage in allowed_from, NO code), send the exact Generate body, re-read code (+ wait for INVITED)."""
        tag = f"{c['creator_id']} {c['name']}"
        body = dict(coupon_template(), influencerId=c["pid"])
        before, code = self.stage(c["pid"]), self.code(c["pid"])
        if code is None:
            raise Stop(f"{tag}: could not read her discount code details")
        if code:
            raise Stop(f"{tag}: she already has code {code} - no second code")
        if before not in allowed_from:
            raise Stop(f"{tag}: Saral stage is now {before}, expected one of {sorted(allowed_from)} - nothing generated")
        self._post(sc.COUPON_URL, body, tag)
        got, after = "", before
        for _ in range(5):                                  # Saral's trigger: code + INVITED, give it a few seconds
            time.sleep(2)
            got, after = self.code(c["pid"]) or "", self.stage(c["pid"])
            if got and after == "INVITED":
                break
        sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "generated" if got else "NO CODE AFTER GENERATE",
                "code": got, "from": before, "after": after, "live": True, "method": "api"})
        if not got:
            raise Stop(f"{tag}: Generate was sent but no code shows on her profile")
        return before, got, after


def run_direct(items, fn, live):
    """One Direct session for all; fn(d, c) -> report line; stop at the first problem (like sc.run_each)."""
    done = []
    t0 = time.time()
    with Direct(live) as d:
        for c in items:
            try:
                line = fn(d, c)
                print(" ", line, flush=True)
                done.append(line)
            except (Stop, lg.Stop) as e:
                print("STOPPED:", e)
                sc.log({"result": "STOPPED", "why": str(e), "live": live, "method": "api"})
                break
            except Exception as e:
                print(f"STOPPED: {c['creator_id']}: {type(e).__name__}: {str(e)[:200]}")
                sc.log({"result": "STOPPED", "creator_id": c["creator_id"], "why": type(e).__name__, "live": live, "method": "api"})
                break
    print(f"(direct API, {time.time() - t0:.0f}s)")
    return done


def learn_coupon(cid):
    """Capture (and CANCEL) the body Saral's own Generate popup sends, on her profile page; pin it as COUPON_BODY.
    Nothing is sent to Saral (dry-run Guarded page). She must have no code yet."""
    from playwright.sync_api import sync_playwright
    c = sc.local_facts()[cid]
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        try:
            ctx = b.new_context(storage_state=str(sc.SESSION), viewport={"width": 1400, "height": 900})
            g = sc.Guarded(ctx, c, live=False)
            g.open()
            if g.existing_code() != "":
                raise Stop(f"{cid}: has a code (or unreadable) - pick a creator with no code")
            g.generate_code()
            if g.sent != 0 or len(g.captured) != 1 or not isinstance(g.captured[0], dict):
                raise Stop(f"{cid}: unexpected capture {g.captured} (sent {g.sent})")
            body = g.captured[0]
            if body.get("influencerId") != c["pid"] or body.get("makePrimary") is not True or \
                    body.get("discountTemplateId") != sc.stage_ids().get("DEFAULT_DISCOUNT_TEMPLATE"):
                raise Stop(f"{cid}: captured body is not Default template + Make Primary for her: {body}")
        finally:
            b.close()
    ids = sc.stage_ids()
    ids["COUPON_BODY"] = dict(body, influencerId="<pid>")
    sc.STAGE_IDS.write_text(json.dumps(ids, indent=1), encoding="utf-8")
    print("learned COUPON_BODY (cancelled, nothing sent):", ids["COUPON_BODY"])


if __name__ == "__main__":
    if "--learn-coupon" in sys.argv:
        learn_coupon(sys.argv[sys.argv.index("--learn-coupon") + 1])
    else:
        print(__doc__)
