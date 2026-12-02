"""Shared, guarded Saral core for the stage tools (the user 23 Nov 2026).
Used by: saral_codes.py ("generate codes") and saral_stages.py ("check stages"). saral_set_active.py keeps its own copy.

SAFETY (never widen without the user's explicit yes in chat):
- Every request that is not a read (GET / known page-load read) is ABORTED, unless the caller allowed exactly that
  request for exactly this creator, and then only ONCE per page and only on a --live run.
- In a dry run the allowed request is captured and CANCELLED, so nothing changes in Saral.
- Any other blocked Saral request STOPS the run (Stop). Clicks are only: the stage dropdown + one exact menu item,
  or the Generate-discount-code popup (+, Default Discount Template, Make Primary, Generate). No typing.
- Tokens / magic links are never printed or stored.
Data sources for WHO to act on are the local files only (data/*.csv); Saral is only read to confirm the current state.
"""
import csv
import datetime as dt
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SESSION = ROOT / "tools" / "order_status" / "saral_session.json"
LOG = HERE / "output" / "saral_stage_log.jsonl"
STAGE_IDS = HERE / "output" / "saral_stage_ids.json"      # learned from Saral's own change request (learn mode)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CHANGE_URL = "https://api.getsaral.com/dashboard/v2/profile/change/column"
ACTIVE_ID = "6aedb233dd60072a9188a071"   # ACTIVE AFFILIATE (learned 18 Nov)
COUPON_URL = "https://api.getsaral.com/dashboard/v2/affiliate/coupon/create"
READS = ("/inbound/applications", "/blacklist-influencers", "/get-conversion-rates", "/connected-brands",
         "/get-intelligent-name", "/profile/threads", "/activation-campaigns/", "/list-campaigns", "/contracts/list",
         "/post-tracking/", "/logPost/refresh-log-posts",
         "/subscription/check-influencers-active-partnership")   # 23 Nov: a lookup Saral sends when + is clicked
TOKEN = re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")
PROFILE_RE = re.compile(r"^https://app\.getsaral\.com/dashboard/profile/[0-9a-f]{24}/([0-9a-f]{24})/?$")
AFF_RE = re.compile(r"/dashboard/v2/affiliate/([0-9a-f]{24})/?$")
DROPDOWN = ".iiv-header-right .right-select-container"


class Stop(Exception):
    pass


def log(rec):
    LOG.parent.mkdir(exist_ok=True)
    rec["at"] = dt.datetime.now(IST).isoformat(timespec="seconds")
    rec = json.loads(TOKEN.sub("<token>", json.dumps(rec, ensure_ascii=False)))
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def stage_ids():
    try:
        return json.loads(STAGE_IDS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def pid_of(url):
    m = PROFILE_RE.match((url or "").strip())
    return m.group(1) if m else None


# ---------------------------------------------------------------- local data (the only source for WHO)
def read_csv(name):
    with (ROOT / "data" / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def local_facts():
    """creator_id -> facts from the local files only."""
    sys.path.insert(0, str(ROOT / "tools" / "learning" / "reply_queue"))
    import posted_index as pi
    idx, _ = pi.update()                       # local Sheet1 / Creator stories / Creator posts tabs only
    posted = pi.posted_ids(idx)
    sathi = {r["creator_id"].strip(): r["sathi_status"].strip().lower() for r in read_csv("sathi_affiliates.csv")
             if r["creator_id"].strip()}
    delivered = {}
    for o in read_csv("orders.csv"):
        if o.get("creator_id") and o.get("order_status", "").strip().lower() == "delivered":
            delivered[o["creator_id"].strip()] = o.get("delivered_at", "")
    out = {}
    for r in read_csv("creators.csv"):
        cid = r["creator_id"].strip()
        out[cid] = {"creator_id": cid, "name": r["name"], "email": r["email"], "status": r["status"],
                    "url": (r.get("saral_profile") or "").strip(), "pid": pid_of(r.get("saral_profile")),
                    "posted": posted.get(cid), "sathi": sathi.get(cid), "delivered": cid in delivered,
                    "delivered_at": delivered.get(cid, "")}
    return out


def set_status(cid, status, note):
    """creators.csv: status + a note line, this creator only (after Saral confirmed). Never deletes / renumbers."""
    p = ROOT / "data" / "creators.csv"
    with p.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    h = rows[0]
    ii, ist, ino = h.index("creator_id"), h.index("status"), h.index("notes")
    for r in rows[1:]:
        if r[ii] == cid:
            if status:
                r[ist] = status
            r[ino] = (r[ino] + " | " if r[ino] else "") + f"{dt.date.today()}: {note}"
    tmp = p.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)
    tmp.replace(p)


# ---------------------------------------------------------------- guarded page
class Guarded:
    """One Saral profile page with the network lock. allow = {"kind": "stage"|"coupon", ...} or None."""

    def __init__(self, ctx, c, live):
        self.c, self.live = c, live
        self.allow = None                      # set right before the one action
        self.sent, self.captured, self.unexpected = 0, [], []
        self.aff = None                        # her affiliate details (codes) from Saral's own page-load read
        self.coupon_reply = None
        self.page = ctx.new_page()
        self.page.route("**/*", self._guard)
        self.page.on("response", self._resp)

    def _match(self, rq, u):
        a = self.allow
        if not a or rq.method != "POST":
            return False
        try:
            body = json.loads(rq.post_data or "")
        except Exception:
            body = None
        if a["kind"] == "stage" and u == CHANGE_URL:
            self.captured.append(body)
            return body == {"profileId": self.c["pid"], "relationshipStageId": a["stage_id"]} or (
                a.get("learn") and isinstance(body, dict) and body.get("profileId") == self.c["pid"])
        if a["kind"] == "coupon" and u == COUPON_URL:
            self.captured.append(body)
            tid = stage_ids().get("DEFAULT_DISCOUNT_TEMPLATE")       # pinned on the first dry run
            return (isinstance(body, dict) and set(body) == {"discountTemplateId", "enforceNonNumericCoupon", "influencerId", "makePrimary"}
                    and body["influencerId"] == self.c["pid"] and body["makePrimary"] is True
                    and (tid is None or body["discountTemplateId"] == tid))
        return False

    def _guard(self, route):
        rq = route.request
        u = rq.url.split("?")[0]
        if rq.method in ("GET", "OPTIONS", "HEAD") or ("getsaral" in u and any(k in u for k in READS)):
            return route.continue_()
        if self._match(rq, u):
            if self.live and not (self.allow or {}).get("learn") and self.sent == 0:
                self.sent += 1
                return route.continue_()
            return route.abort()                 # dry run / learn: captured, cancelled
        if "getsaral" in u and not u.endswith("/profile/update/" + (self.c["pid"] or "")):
            self.unexpected.append(rq.method + " " + u + " " + TOKEN.sub("<token>", rq.post_data or "")[:200])
        return route.abort()

    def _resp(self, r):
        try:
            u = r.url.split("?")[0]
            if AFF_RE.search(u) and r.request.method == "GET":
                self.aff = (r.json() or {}).get("data")
            elif u == COUPON_URL and r.request.method == "POST":
                self.coupon_reply = (r.json() or {}).get("data")
        except Exception:
            pass

    def check(self):
        if self.unexpected:
            raise Stop(f"{self.c['creator_id']}: unexpected request(s) blocked: {self.unexpected[:3]}")

    def open(self):
        self.page.goto(self.c["url"])
        self.page.wait_for_timeout(8000)
        self.check()

    def stage(self):
        sel = self.page.locator(DROPDOWN)
        if sel.count() != 1:
            raise Stop(f"{self.c['creator_id']}: stage dropdown not found exactly once ({sel.count()})")
        return sel.inner_text().strip().upper()

    def existing_code(self):
        """Her current discount code(s) from Saral's own page-load read; None = could not tell."""
        d = self.aff
        if d is None:
            return None
        codes = d.get("coupons") or d.get("couponCodes") or (d.get("affiliate") or {}).get("coupons") or \
            (d.get("affiliate") or {}).get("couponCodes") or []
        code = d.get("currentCode") or next((x.get("code") for x in codes if isinstance(x, dict) and x.get("code")), "")
        return code or ""

    def menu_options(self):
        self.page.locator(DROPDOWN).click()
        self.page.wait_for_timeout(1500)
        items = self.page.locator("li.MuiMenuItem-root")
        opts = [items.nth(i).inner_text().strip() for i in range(items.count()) if items.nth(i).is_visible()]
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(500)
        return opts

    def pick_stage(self, label, stage_id, learn=False):
        """Open the dropdown, click the ONE visible menu item whose text is exactly `label`."""
        self.allow = {"kind": "stage", "stage_id": stage_id, "learn": learn}
        self.page.locator(DROPDOWN).click()
        self.page.wait_for_timeout(1500)
        opt = self.page.locator("li.MuiMenuItem-root").filter(has_text=re.compile(r"^\s*" + re.escape(label) + r"\s*$", re.I))
        vis = [i for i in range(opt.count()) if opt.nth(i).is_visible()]
        if len(vis) != 1:
            raise Stop(f"{self.c['creator_id']}: expected exactly 1 visible {label!r} menu item, found {len(vis)}")
        opt.nth(vis[0]).click()
        self.page.wait_for_timeout(4000)
        self.allow = None
        self.check()

    def generate_code(self):
        """+ next to 'Generate Discount Code' -> Default Discount Template -> Make Primary on -> Generate."""
        self.allow = {"kind": "coupon"}
        p = self.page
        head = p.locator(".tags-head").filter(has_text=re.compile(r"Generate Discount Code"))
        if head.count() != 1:
            raise Stop(f"{self.c['creator_id']}: 'Generate Discount Code' section not found exactly once ({head.count()})")
        btn = head.locator("button")
        if btn.count() != 1:
            raise Stop(f"{self.c['creator_id']}: '+' button not found exactly once ({btn.count()})")
        btn.click()
        p.wait_for_timeout(1500)
        sel = p.locator("span").filter(has_text=re.compile(r"^Select Template$"))
        if sel.count() >= 1:
            sel.first.locator("xpath=..").click()
            p.wait_for_timeout(800)
            opt = p.locator("[role=menuitem]").filter(has_text=re.compile(r"^\s*Default Discount Template\s*$"))
            vis = [i for i in range(opt.count()) if opt.nth(i).is_visible()]
            if len(vis) != 1:
                raise Stop(f"{self.c['creator_id']}: 'Default Discount Template' not found exactly once ({len(vis)})")
            opt.nth(vis[0]).click()
            p.wait_for_timeout(600)
        tmpl = p.get_by_text("Default Discount Template", exact=True)
        if not any(tmpl.nth(i).is_visible() for i in range(tmpl.count())):
            raise Stop(f"{self.c['creator_id']}: template is not 'Default Discount Template' after choosing it")
        sw = p.locator("input.MuiSwitch-input")
        idx = [i for i in range(sw.count()) if "Make Primary" in (sw.nth(i).evaluate(
            "e => { let x = e; for (let k = 0; k < 6 && x.parentElement; k++) x = x.parentElement; return x.textContent; }") or "")]
        if len(idx) != 1:
            raise Stop(f"{self.c['creator_id']}: 'Make Primary' switch not found exactly once ({len(idx)})")
        if not sw.nth(idx[0]).is_checked():
            sw.nth(idx[0]).click()
            p.wait_for_timeout(400)
        if not sw.nth(idx[0]).is_checked():
            raise Stop(f"{self.c['creator_id']}: 'Make Primary' did not switch on")
        go = p.locator("button").filter(has_text=re.compile(r"^\s*Generate\s*$"))
        vis = [i for i in range(go.count()) if go.nth(i).is_visible()]
        if len(vis) != 1:
            raise Stop(f"{self.c['creator_id']}: 'Generate' button not found exactly once ({len(vis)})")
        go.nth(vis[0]).click()
        p.wait_for_timeout(5000)
        self.allow = None
        self.check()

    def reload(self):
        self.aff = None
        self.page.reload()
        self.page.wait_for_timeout(8000)

    def close(self):
        try:
            self.page.close()
        except Exception:
            pass


def run_each(items, fn, live):
    """A fresh headless browser per creator; stop at the first problem. fn(ctx, item, live) -> report line."""
    from playwright.sync_api import sync_playwright
    done = []
    with sync_playwright() as pw:
        for c in items:
            b = pw.chromium.launch(headless=True)
            try:
                ctx = b.new_context(storage_state=str(SESSION), viewport={"width": 1400, "height": 900})
                line = fn(ctx, c, live)
                print(" ", line, flush=True)
                done.append(line)
            except Stop as e:
                print("STOPPED:", e)
                log({"result": "STOPPED", "why": str(e), "live": live})
                break
            except Exception as e:
                print(f"STOPPED: {c['creator_id']}: {type(e).__name__}: {str(e)[:200]}")
                log({"result": "STOPPED", "creator_id": c["creator_id"], "why": type(e).__name__, "live": live})
                break
            finally:
                try:
                    b.close()
                except Exception:
                    pass
    return done


def cached_stages():
    """email -> Saral stage as last seen by the app's Refresh (live_stamps.json, local). Only used to decide whose
    profile to OPEN; the stage is always re-read on her profile before anything changes."""
    try:
        t = json.loads((ROOT / "tools" / "learning" / "reply_queue" / "live_stamps.json").read_text(encoding="utf-8"))["threads"]
    except Exception:
        return {}
    out = {}
    for v in t.values():
        e = (v.get("email") or "").strip().lower()
        if e and v.get("stage"):
            out.setdefault(e, set()).add(v["stage"].strip().upper())
    return out


SKIP_STATUS = ("declined", "dormant", "issue", "affiliate_declined")
