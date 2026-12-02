"""Saral campaign adder (the user 21 Nov 2026, Black Friday ambassadors). Used only by .claude/agents/saral-campaign-adder.md.
Adds creators to ONE Saral email campaign's Creators list, exactly the way the user showed (recorded 21 Nov 18:14):
  "Add Creators" (.email-drip-add-creators-dropdown-anchor) -> "Add a Creator" (accordion in the popover)
  -> type her username in "Search creator name" -> click HER result -> "Add (1)".

STRICT RULES (never widen without the user's explicit yes in chat):
- Only the campaign address given (email-templates/<id>), in its own window. Nothing else is opened.
- The only change request allowed out of the browser:
    POST https://api.getsaral.com/dashboard/v2/campaign/add-influencers
    body EXACTLY {"campaignId": <this campaign>, "influencerIds": [<HER saral_profile_id from data/creators.csv>]}
  Any other non-read request to Saral that is not on the page-load/search allow-list is ABORTED and stops the run.
  Anything that looks like sending/scheduling (send, schedule, launch, start, publish, activate) is aborted and STOPS.
- She is matched by Creator ID -> saral_profile_id, never by username: the search result clicked must be the one whose
  id equals her saral_profile_id (from Saral's own search response), and the add request must carry exactly that id.
- Dry run (default): everything up to the add request, which is captured and CANCELLED. --live needs --max N.
- Already in the campaign (seen in the campaign's lead list) -> skipped.
- Every step is logged to tools/saral_campaign/output/campaign_add_log.jsonl. Stops at the first problem.

  python tools/saral_campaign/campaign_add.py <campaign url> --inspect            (read-only: dump response shapes)
  python tools/saral_campaign/campaign_add.py <campaign url>                       dry run, all candidates
  python tools/saral_campaign/campaign_add.py <campaign url> --live --max 1 [--only C001,C002]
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
SESSION = ROOT / "tools" / "order_status" / "saral_session.json"
OUT = HERE / "output"
OUT.mkdir(exist_ok=True)
LOG = OUT / "campaign_add_log.jsonl"
URL_RE = re.compile(r"^https://app\.getsaral\.com/dashboard/email-templates/([0-9a-f]{24})(\?tab=creators)?$")
ADD = "https://api.getsaral.com/dashboard/v2/campaign/add-influencers"
SEARCH = "https://api.getsaral.com/dashboard/v2/campaign/search-influencers"
LEADS = "https://api.getsaral.com/dashboard/campaign/v2/leads"
# non-GET Saral requests the page makes by itself on load / while searching (seen in the recording) - reads only
READ_POSTS = {
    SEARCH, LEADS,
    "https://api.getsaral.com/dashboard/campaign/v2",
    "https://api.getsaral.com/dashboard/v2/inbound/applications",
    "https://api.getsaral.com/dashboard/blacklist-influencers",
    "https://api.getsaral.com/dashboard/v2/inbound-form/get-conversion-rates",
    "https://api.getsaral.com/dashboard/v2/connected-brands",
    "https://api.getsaral.com/dashboard/v2/sia/personal-lines/retrieve",
}
DANGER = re.compile(r"send|schedul|launch|start|publish|activat|delete|remove", re.I)
STATUSES = ("affiliate_invited", "affiliate_joined", "affiliate_active")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


class Stop(Exception):
    pass


def log(rec):
    rec = {"at": dt.datetime.now(IST).isoformat(timespec="seconds"), **rec}
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


MEMBERS = ROOT / "data" / "campaign_members.csv"
MEMBER_COLS = ["creator_id", "campaign_name", "saral_campaign_id", "added_at", "how"]


def members(campaign):
    """Creator IDs already recorded as in this campaign (local file) - skipped without opening Saral search."""
    if not MEMBERS.exists():
        return set()
    with MEMBERS.open(encoding="utf-8", newline="") as fh:
        return {r["creator_id"] for r in csv.DictReader(fh) if r["saral_campaign_id"] == campaign}


def record(cid, name, campaign, how):
    """After Saral confirmed: one row in data/campaign_members.csv + a note in data/creators.csv (append only)."""
    new = not MEMBERS.exists()
    with MEMBERS.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(MEMBER_COLS)
        w.writerow([cid, name, campaign, dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"), how])
    p = ROOT / "data" / "creators.csv"
    with p.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    h = rows[0]
    ii, ino = h.index("creator_id"), h.index("notes")
    for r in rows[1:]:
        if r[ii] == cid:
            r[ino] = (r[ino] + " | " if r[ino] else "") + f"{dt.date.today().strftime('%d %b')}: added to campaign {name}"
    tmp = p.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows)
    tmp.replace(p)


def candidates(only, exclude):
    """The user 21 Nov: everyone in our Sathi list (data/sathi_affiliates.csv), active or new. Username from creators.csv."""
    with (ROOT / "data" / "sathi_affiliates.csv").open(encoding="utf-8", newline="") as fh:
        sathi = {r["creator_id"] for r in csv.DictReader(fh)
                 if r["creator_id"] and r["sathi_status"].strip().lower() in ("active", "new")}
    out = []
    with (ROOT / "data" / "creators.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["creator_id"] not in sathi:
                continue
            if only and r["creator_id"] not in only:
                continue
            if r["creator_id"] in exclude:
                continue
            pid = (r.get("saral_profile_id") or "").strip()
            out.append({"creator_id": r["creator_id"], "name": r["name"], "handle": (r["handle"] or "").strip(),
                        "email": (r.get("email") or "").strip().lower(),
                        "pid": pid if re.fullmatch(r"[0-9a-f]{24}", pid) else None})
    return out


def ids_in(obj, key_hint=("_id", "id", "influencerId", "profileId")):
    """All 24-hex ids found anywhere in a JSON value (used to read lead lists / search results without guessing shapes)."""
    found = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{24}", v):
                found.add(v)
            else:
                found |= ids_in(v)
    elif isinstance(obj, list):
        for v in obj:
            found |= ids_in(v)
    return found


def load(page, url):
    """Open the campaign page; one retry on a slow load (21 Nov: a 30 s timeout stopped a live run). Navigation only."""
    for attempt in (1, 2):
        try:
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
            return
        except Exception:
            if attempt == 2:
                raise
            page.wait_for_timeout(5000)


def main():
    a = sys.argv[1:]
    if not a or not URL_RE.match(a[0]):
        sys.exit("usage: campaign_add.py <https://app.getsaral.com/dashboard/email-templates/<id>?tab=creators> [...]")
    url = a[0] if "?tab=creators" in a[0] else a[0] + "?tab=creators"
    campaign = URL_RE.match(a[0]).group(1)
    live = "--live" in a
    inspect = "--inspect" in a
    mx = int(a[a.index("--max") + 1]) if "--max" in a else 0
    name = a[a.index("--name") + 1] if "--name" in a else ""
    if live and not name:
        sys.exit("--live needs --name \"<campaign name>\" (e.g. BFCM Affiliate Main)")
    if live and not mx:
        sys.exit("--live needs --max N")
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else set()
    exclude = set(a[a.index("--exclude") + 1].split(",")) if "--exclude" in a else set()
    cands = candidates(only, exclude)
    known = members(campaign)
    skipped_known = [c for c in cands if c["creator_id"] in known]
    cands = [c for c in cands if c["creator_id"] not in known]
    if skipped_known:
        print(f"  {len(skipped_known)} already recorded in data/campaign_members.csv - skipped without searching")
    print(f"{'LIVE' if live else 'INSPECT' if inspect else 'DRY RUN'}: campaign {campaign}, {len(cands)} candidate(s)")

    state = {"expect": None, "captured": None, "sent": 0, "unexpected": [], "search": None, "leads": set()}

    def guard(route):
        req = route.request
        u = req.url.split("?")[0]
        if "getsaral.com" not in u or req.method in ("GET", "OPTIONS", "HEAD"):
            return route.continue_()
        if u == ADD:
            try:
                body = json.loads(req.post_data or "{}")
            except ValueError:
                body = None
            state["captured"] = body
            ok = (state["expect"] is not None and body == {"campaignId": campaign, "influencerIds": [state["expect"]]})
            if live and ok and not inspect:
                state["sent"] += 1
                return route.continue_()
            if not ok:
                state["unexpected"].append(f"add body {body}")
            return route.abort()
        if u in READ_POSTS:
            return route.continue_()
        if DANGER.search(u):
            state["unexpected"].append(f"DANGER {req.method} {u}")
        state["unexpected"].append(f"{req.method} {u}")
        return route.abort()

    def on_resp(r):
        u = r.url.split("?")[0]
        try:
            if u == SEARCH:
                state["search"] = r.json()
            elif u == LEADS and r.request.method == "POST":
                state["leads"] |= ids_in(r.json())
        except Exception:
            pass

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=("--headless" in a), args=["--start-maximized", "--window-position=0,0"])
        ctx = (browser.new_context(storage_state=str(SESSION), viewport={"width": 1600, "height": 1000}) if "--headless" in a else browser.new_context(storage_state=str(SESSION), no_viewport=True))
        ctx.route("**/*", guard)
        ctx.on("response", on_resp)
        page = ctx.new_page()
        load(page, url)
        page.wait_for_timeout(8000)
        if state["unexpected"]:
            raise Stop(f"unexpected request(s) on page load: {state['unexpected'][:3]}")
        done = 0
        try:
            for c in cands:
                if mx and done >= mx:
                    break
                cid, h, pid = c["creator_id"], c["handle"], c["pid"]
                if not pid or not h:
                    log({"creator_id": cid, "result": "skipped", "why": "no saral_profile_id or handle", "live": live})
                    print(f"  SKIP {cid}: no Saral profile id / handle in creators.csv")
                    continue
                if pid in state["leads"]:
                    log({"creator_id": cid, "result": "already in campaign", "live": live})
                    if live:
                        record(cid, name, campaign, "already in campaign (lead list)")
                    print(f"  ALREADY {cid} @{h}")
                    continue
                state.update(expect=pid, captured=None, search=None, unexpected=[])
                if page.url.split("?")[0] != url.split("?")[0] or c is not cands[0]:
                    # fresh page for every creator (21 Nov dry run: the half-closed dialog hid the search box)
                    load(page, url)
                    page.wait_for_timeout(5000)
                    if state["unexpected"]:
                        raise Stop(f"unexpected request(s) on reload: {state['unexpected'][:3]}")
                    if pid in state["leads"]:
                        log({"creator_id": cid, "result": "already in campaign", "live": live})
                        if live:
                            record(cid, name, campaign, "already in campaign (lead list)")
                        print(f"  ALREADY {cid} @{h}")
                        continue
                anchor = page.locator(".email-drip-add-creators-dropdown-anchor")
                if anchor.count() != 1:
                    raise Stop(f"{cid}: 'Add Creators' found {anchor.count()} times")
                anchor.click()
                page.wait_for_timeout(800)
                item = page.locator(".MuiPopover-paper .MuiAccordionSummary-root").filter(
                    has_text=re.compile(r"^\s*Add a Creator\s*$"))
                if item.count() != 1:
                    raise Stop(f"{cid}: 'Add a Creator' found {item.count()} times")
                item.click()
                page.wait_for_timeout(800)
                box = page.locator('input[placeholder="Search creator name"]')
                if box.count() != 1:
                    raise Stop(f"{cid}: search box found {box.count()} times")
                box.fill(h)
                for _ in range(20):
                    page.wait_for_timeout(300)
                    if state["search"] is not None:
                        break
                page.wait_for_timeout(1200)
                if inspect:
                    (OUT / "inspect_search.json").write_text(json.dumps(state["search"], indent=1, ensure_ascii=False)[:20000],
                                                             encoding="utf-8")
                    print("  search response saved to output/inspect_search.json; leads ids seen:", len(state["leads"]))
                    page.keyboard.press("Escape")
                    break
                res = state["search"]
                rows = res.get("data") if isinstance(res, dict) else None
                if not isinstance(rows, list):
                    raise Stop(f"{cid}: search response shape not understood")
                # Saral's own search answer (seen 21 Nov): data[] = {_id, name, email, isAddedToCampaign, ...}
                idx = [i for i, row in enumerate(rows) if isinstance(row, dict) and row.get("_id") == pid]
                if len(idx) == 1 and rows[idx[0]].get("isAddedToCampaign") is True:
                    state["leads"].add(pid)
                    log({"creator_id": cid, "handle": h, "result": "already in campaign (search)", "live": live})
                    if live:
                        record(cid, name, campaign, "already in campaign (Saral search)")
                    print(f"  ALREADY {cid} @{h}")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(800)
                    continue
                em_ok = len(idx) == 1 and (rows[idx[0]].get("email") or "").strip().lower() == c["email"]
                items = page.locator("p.add-creator-to-drip-list-item")
                if len(idx) != 1 or not em_ok or items.count() != len(rows):
                    log({"creator_id": cid, "handle": h, "result": "not matched", "results": len(rows),
                         "matches": len(idx), "dom_items": items.count(), "live": live})
                    print(f"  NOT MATCHED {cid} @{h}: {len(rows)} result(s), her id in {len(idx)}, list shows {items.count()}")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(800)
                    continue
                items.nth(idx[0]).click()
                page.wait_for_timeout(600)
                btn = page.locator("button.primary-button").filter(has_text=re.compile(r"^\s*Add \(1\)\s*$"))
                if btn.count() != 1:
                    raise Stop(f"{cid}: 'Add (1)' found {btn.count()} times")
                btn.click()
                page.wait_for_timeout(2500)
                if state["unexpected"]:
                    raise Stop(f"{cid}: blocked request(s): {state['unexpected'][:3]}")
                if state["captured"] != {"campaignId": campaign, "influencerIds": [pid]}:
                    raise Stop(f"{cid}: add request not as expected: {state['captured']}")
                if live:
                    if state["sent"] < 1:
                        raise Stop(f"{cid}: add request was not sent")
                    state["sent"] = 0
                    state["leads"].add(pid)
                    log({"creator_id": cid, "handle": h, "pid": pid, "result": "added", "live": True})
                    record(cid, name, campaign, "added by campaign_add.py")
                    print(f"  ADDED {cid} @{h}")
                else:
                    log({"creator_id": cid, "handle": h, "pid": pid, "result": "dry run ok (add cancelled)", "live": False})
                    print(f"  DRY {cid} @{h}: would add (request captured and cancelled)")
                    page.keyboard.press("Escape")
                done += 1
                page.wait_for_timeout(1500)
        except Exception as e:     # own Stop checks AND Playwright errors (timeouts) are logged the same way
            why = str(e).splitlines()[0][:300]
            log({"result": "STOPPED", "why": why, "live": live})
            print("STOPPED:", why)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
