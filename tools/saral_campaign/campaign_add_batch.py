"""BATCH campaign adder (26 Nov 2026). Same safety rules as campaign_add.py, but ticks
up to N creators in ONE "Add a Creator" dialog and adds them with one "Add (N)" click.

Per batch: Add Creators -> Add a Creator -> for each creator: type her username, check Saral's own search answer
(her result must carry her saral_profile_id AND her email), tick HER result. Then "Add (N)" -> the only change request
allowed out: POST /dashboard/v2/campaign/add-influencers with body {"campaignId": <this campaign>, "influencerIds":
<EXACTLY the ids ticked in this batch, any order>}. Anything else is aborted and stops the run; anything that looks like
send/schedule/launch stops. A creator not matched exactly is left out of the batch (reported), never guessed.
Already in the campaign (lead list or Saral's isAddedToCampaign) -> skipped. Records each add in data/campaign_members.csv.

  python tools/saral_campaign/campaign_add_batch.py <campaign url> --only C1,C2 --batch 10            dry run
  python tools/saral_campaign/campaign_add_batch.py <campaign url> --only ... --batch 10 --live --name "<campaign name>" --headless
"""
import json, re, sys, pathlib
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import campaign_add as ca
from playwright.sync_api import sync_playwright


def main():
    a = sys.argv[1:]
    if not a or not ca.URL_RE.match(a[0]):
        sys.exit(__doc__)
    url = a[0] if "?tab=creators" in a[0] else a[0] + "?tab=creators"
    campaign = ca.URL_RE.match(a[0]).group(1)
    live = "--live" in a
    size = int(a[a.index("--batch") + 1]) if "--batch" in a else 10
    name = a[a.index("--name") + 1] if "--name" in a else ""
    if live and not name:
        sys.exit("--live needs --name \"<campaign name>\"")
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else set()
    known = ca.members(campaign)
    cands = [c for c in ca.candidates(only, set()) if c["creator_id"] not in known and c["pid"] and c["handle"]]
    print(f"{'LIVE' if live else 'DRY RUN'} (batch {size}): campaign {campaign}, {len(cands)} candidate(s)")
    state = {"expect": None, "captured": None, "sent": 0, "unexpected": [], "search": None, "leads": set()}

    def guard(route):
        req = route.request
        u = req.url.split("?")[0]
        if "getsaral.com" not in u or req.method in ("GET", "OPTIONS", "HEAD"):
            return route.continue_()
        if u == ca.ADD:
            try:
                body = json.loads(req.post_data or "{}")
            except ValueError:
                body = None
            state["captured"] = body
            ok = (state["expect"] and isinstance(body, dict) and body.get("campaignId") == campaign
                  and sorted(body.get("influencerIds") or []) == sorted(state["expect"]) and set(body) == {"campaignId", "influencerIds"})
            if live and ok:
                state["sent"] += 1
                return route.continue_()
            if not ok:
                state["unexpected"].append(f"add body {body}")
            return route.abort()
        if u in ca.READ_POSTS:
            return route.continue_()
        if ca.DANGER.search(u):
            state["unexpected"].append(f"DANGER {req.method} {u}")
        state["unexpected"].append(f"{req.method} {u}")
        return route.abort()

    def on_resp(r):
        u = r.url.split("?")[0]
        try:
            if u == ca.SEARCH:
                state["search"] = r.json()
            elif u == ca.LEADS and r.request.method == "POST":
                state["leads"] |= ca.ids_in(r.json())
        except Exception:
            pass

    added, skipped = 0, []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=("--headless" in a))
        ctx = browser.new_context(storage_state=str(ca.SESSION), viewport={"width": 1600, "height": 1000})
        ctx.route("**/*", guard)
        ctx.on("response", on_resp)
        page = ctx.new_page()
        try:
            for start in range(0, len(cands), size):
                batch = cands[start:start + size]
                ca.load(page, url)
                for _ in range(30):                       # slow Saral: wait up to ~30 s for the button
                    page.wait_for_timeout(1000)
                    if page.locator(".email-drip-add-creators-dropdown-anchor").count() == 1:
                        break
                page.wait_for_timeout(1500)
                if state["unexpected"]:
                    raise ca.Stop(f"unexpected request(s) on page load: {state['unexpected'][:3]}")
                anchor = page.locator(".email-drip-add-creators-dropdown-anchor")
                if anchor.count() != 1:
                    raise ca.Stop(f"'Add Creators' found {anchor.count()} times")
                anchor.click(); page.wait_for_timeout(800)
                item = page.locator(".MuiPopover-paper .MuiAccordionSummary-root").filter(has_text=re.compile(r"^\s*Add a Creator\s*$"))
                if item.count() != 1:
                    raise ca.Stop(f"'Add a Creator' found {item.count()} times")
                item.click(); page.wait_for_timeout(800)
                box = page.locator('input[placeholder="Search creator name"]')
                if box.count() != 1:
                    raise ca.Stop(f"search box found {box.count()} times")
                ticked = []
                for c in batch:
                    cid, h, pid = c["creator_id"], c["handle"], c["pid"]
                    if pid in state["leads"]:
                        skipped.append(f"{cid} already in campaign"); continue
                    state["search"] = None
                    box.fill(h)
                    for _ in range(20):
                        page.wait_for_timeout(300)
                        if state["search"] is not None:
                            break
                    page.wait_for_timeout(1200)
                    rows = (state["search"] or {}).get("data") if isinstance(state["search"], dict) else None
                    if not isinstance(rows, list):
                        skipped.append(f"{cid} @{h}: search not understood"); continue
                    idx = [i for i, r in enumerate(rows) if isinstance(r, dict) and r.get("_id") == pid]
                    if len(idx) == 1 and rows[idx[0]].get("isAddedToCampaign") is True:
                        state["leads"].add(pid); skipped.append(f"{cid} already in campaign (search)")
                        if live:
                            ca.record(cid, name, campaign, "already in campaign (Saral search)")
                        continue
                    em_ok = len(idx) == 1 and (rows[idx[0]].get("email") or "").strip().lower() == c["email"]
                    items = page.locator("p.add-creator-to-drip-list-item")
                    if len(idx) != 1 or not em_ok or items.count() != len(rows):
                        skipped.append(f"{cid} @{h}: not matched ({len(rows)} results, id in {len(idx)}, email ok {em_ok})"); continue
                    items.nth(idx[0]).click(); page.wait_for_timeout(500)
                    ticked.append(c)
                if not ticked:
                    page.keyboard.press("Escape"); continue
                n = len(ticked)
                btn = page.locator("button.primary-button").filter(has_text=re.compile(rf"^\s*Add \({n}\)\s*$"))
                if btn.count() != 1:
                    # the dialog did not keep every tick across searches: never add a partial/unknown set
                    raise ca.Stop(f"'Add ({n})' not found (found: {page.locator('button.primary-button').all_inner_texts()[:3]}) "
                                  f"- the dialog may not keep earlier ticks; use campaign_add.py (one at a time)")
                state.update(expect=[c["pid"] for c in ticked], captured=None, sent=0, unexpected=[])
                btn.click(); page.wait_for_timeout(3000)
                if state["unexpected"]:
                    raise ca.Stop(f"blocked request(s): {state['unexpected'][:3]}")
                cap = state["captured"] or {}
                if sorted(cap.get("influencerIds") or []) != sorted(state["expect"]):
                    raise ca.Stop(f"add request not as expected: {cap}")
                if live:
                    if state["sent"] < 1:
                        raise ca.Stop("add request was not sent")
                    for c in ticked:
                        state["leads"].add(c["pid"])
                        ca.record(c["creator_id"], name, campaign, "added by campaign_add_batch.py")   # name = CAMPAIGN name (26 Nov fix)
                        ca.log({"creator_id": c["creator_id"], "pid": c["pid"], "result": "added (batch)", "live": True})
                    added += n
                    print(f"  ADDED batch of {n}: {', '.join(c['creator_id'] for c in ticked)}")
                else:
                    print(f"  DRY batch of {n}: {', '.join(c['creator_id'] for c in ticked)} (request captured with exactly these ids, cancelled)")
                    page.keyboard.press("Escape")
                state["expect"] = None
                page.wait_for_timeout(1500)
        except Exception as e:
            why = str(e).splitlines()[0][:300]
            ca.log({"result": "STOPPED", "why": why, "live": live, "tool": "batch"})
            print("STOPPED:", why)
        finally:
            browser.close()
    for s in skipped:
        print("  SKIP", s)
    print(f"{'ADDED' if live else 'DRY RUN'}: {added if live else '-'} | skipped {len(skipped)}")


if __name__ == "__main__":
    main()
