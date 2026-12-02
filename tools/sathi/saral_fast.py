"""FAST PRE-CHECK for the Saral tools (25 Nov 2026): quicker check before the full run. READ-ONLY.
One guarded browser (learn_guard network lock + click guard), Saral inbox opened once for the login, then plain GET
reads straight from Saral's data API - no profile pages:
  GET /dashboard/v2/profile/show/<pid>   -> relationshipStageId (her stage)
  GET /dashboard/v2/affiliate/<pid>      -> her discount code(s) (the same read saral_core.existing_code uses)
  GET /dashboard/stages                  -> stage id -> stage name
Used by saral_codes.py and saral_stages.py: dry runs are answered from here (seconds), live runs open the guarded
profile page only for creators who really need a change.

  python tools/sathi/saral_fast.py C043,C028       print stage + code per creator (local creator ids)
"""
import sys, pathlib
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools" / "learning")); sys.path.insert(0, str(ROOT / "tools" / "order_status"))
import saral_core as sc
import learn_guard as lg
import read_fast as rf
from read_threads import Reader
from playwright.sync_api import sync_playwright

API = "https://api.getsaral.com/dashboard"


def code_of(aff):
    """Same rule as saral_core.Guarded.existing_code: '' = no code, None = could not tell."""
    if aff is None:
        return None
    codes = aff.get("coupons") or aff.get("couponCodes") or (aff.get("affiliate") or {}).get("coupons") or \
        (aff.get("affiliate") or {}).get("couponCodes") or []
    return aff.get("currentCode") or next((x.get("code") for x in codes if isinstance(x, dict) and x.get("code")), "") or ""


def fast_facts(pids):
    """pids: list of Saral profile ids -> {pid: {"stage": "ONBOARDED"|..., "code": str|None, "error": str}}"""
    out = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(sc.SESSION))
        # read-only: network lock (no Saral writes) + in-page click guard for THIS context only. NOT
        # lg.lock_python_api(): that patches Playwright for the whole process, and saral_codes / saral_stages run their
        # own guarded page step (one allowed click) in the same process right after this pre-check (26 Nov fix)
        lg.install_network_lock(ctx); lg.install(ctx)
        page = ctx.new_page()
        api = rf.Api(page)
        Reader(page).open_inbox()
        names = {}
        def walk(o):                                   # /stages: find every {_id, title|name} wherever it sits
            if isinstance(o, dict):
                if o.get("_id") and (o.get("title") or o.get("name")):
                    names.setdefault(o["_id"], (o.get("title") or o.get("name")).strip().upper())
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(api.get(f"{API}/stages"))
        for k, v in sc.stage_ids().items():            # learned ids (tools/sathi/output/saral_stage_ids.json) win
            if isinstance(v, str):                     # 27 Nov: COUPON_BODY (a dict) lives in the same file
                names[v] = k
        names[sc.ACTIVE_ID] = "ACTIVE AFFILIATE"
        for p in pids:
            try:
                show = (api.get(f"{API}/v2/profile/show/{p}") or {}).get("data") or {}
                aff = (api.get(f"{API}/v2/affiliate/{p}") or {}).get("data")
                sid = show.get("relationshipStageId") or ""
                out[p] = {"stage": names.get(sid, sid or "?"), "code": code_of(aff), "error": ""}
            except lg.Stop:
                raise
            except Exception as e:
                out[p] = {"stage": "?", "code": None, "error": f"{type(e).__name__}: {str(e)[:100]}"}
        lg.check()
        b.close()
    return out


if __name__ == "__main__":
    ids = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else set()
    facts = sc.local_facts()
    pick = {cid: c for cid, c in facts.items() if cid in ids and c["pid"]}
    import time
    t0 = time.time()
    res = fast_facts([c["pid"] for c in pick.values()])
    for cid, c in pick.items():
        r = res.get(c["pid"], {})
        print(f"{cid} {c['name']}: stage {r.get('stage')} | code {r.get('code')!r}{' | ' + r['error'] if r.get('error') else ''}")
    print(f"{len(pick)} creator(s) in {time.time() - t0:.0f}s")
