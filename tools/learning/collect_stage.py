"""Read-only: list ALL inbox conversations (unfiltered, -> arrow paging), keep only the wanted Saral stages in inbox
order (newest first), skip N, take M, and read those threads + their Saral profile (for the Instagram handle).
No new clicks: uses only the allowed -> arrow. Writes output/stage_batch.json.
Usage: python tools/learning/collect_stage.py --skip 23 --take 23 [--list-only]"""
import argparse, json, re, sys, pathlib, time
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "order_status"))
import learn_guard as lg
import check_orders as co
sys.path.insert(0, str(HERE.resolve().parent / "registry"))
import creators_lib as cl
from read_threads import Reader, decode, new_part, email_of, flags, INBOX, OUT
from playwright.sync_api import sync_playwright

STAGES = {"in conversation", "reached out"}

ap = argparse.ArgumentParser()
ap.add_argument("--skip", type=int, default=23); ap.add_argument("--take", type=int, default=23)
ap.add_argument("--list-only", action="store_true")
ap.add_argument("--exclude", nargs="*", default=[], help="batch json files whose threads are already drafted")
ap.add_argument("--label-start", type=int, default=0, help="number drafts from this label instead of inbox position")
ap.add_argument("--out", default="stage_batch.json")
a = ap.parse_args()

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
    rd = Reader(page)
    rd.open_inbox()
    first = rd.lists[-1][1]
    total = first["data"]["emails"]["totalCount"]
    order, nodes = [], {}
    def add(d):
        new = 0
        for e in d["data"]["emails"]["edges"]:
            n = e["node"]
            if n["thread_id"] not in nodes:
                nodes[n["thread_id"]] = n; order.append(n["thread_id"]); new += 1
        return new
    add(first)
    while len(nodes) < total:
        with page.expect_response(lambda r: "/inbox/all-email?after=" in r.url and "relationshipStageIds" not in r.url, timeout=60000) as resp:
            lg.safe_click(page.locator(".arrow-pagination-component > .box").last, "next_page")
        if add(resp.value.json()) == 0:
            raise lg.Stop("next page added nothing")
    wanted = [t for t in order if ((nodes[t].get("relationshipStage") or {}).get("title") or "").lower() in STAGES]
    done_ids = set()
    for ex in a.exclude:
        done_ids |= {t["thread_url"].split("threadId=")[-1] for t in json.loads((OUT / ex).read_text(encoding="utf-8"))["threads"]}
    pool = [t for t in wanted[a.skip:] if t not in done_ids]
    pick = pool[:a.take]
    print(f"excluded already-drafted: {len(done_ids)} | first picked: {email_of(nodes[pick[0]].get('display_name')) if pick else None}")
    print(f"All conversations: {len(nodes)}/{total} | In Conversation + Reached Out: {len(wanted)}")
    for i in (1, a.skip, a.skip + 1, a.skip + len(pick)):
        if 0 < i <= len(wanted):
            n = nodes[wanted[i - 1]]
            print(f"  #{i}: {email_of(n.get('display_name'))} | {n.get('subject')} | {n['relationshipStage']['title']} | last {n.get('latest_received_on','')[:16]}")
    snap = {t: flags(nodes[t]) for t in pick}
    out = []
    if not a.list_only:
        for k, t in enumerate(pick, (a.label_start or a.skip + 1)):
            n = nodes[t]
            emails = rd.read_thread(t, n)
            page.wait_for_timeout(1500)       # let the page load the profile panel data too
            prof = profiles.get(n.get("profile_id") or "", {})
            # The user 18 Nov: the handle comes ONLY from her Instagram profile LINK (never a username/handle field)
            igs = sorted({h for h in (cl.ig_from_link(u) for u in cl.ig_urls(prof)) if h}) if prof else []
            out.append({"position": k, "email": email_of(n.get("display_name")), "display_name": n.get("display_name"),
                        "subject": n.get("subject"), "stage": n["relationshipStage"]["title"], "tags": n.get("tags"),
                        "thread_url": f"{INBOX}?threadId={t}", "profile_id": n.get("profile_id"),
                        "instagram": igs[0] if len(igs) == 1 else None, "instagram_links_found": igs,
                        "messages": [{"date": e.get("received_on"), "from": e.get("email_from"),
                                      "ours": any(x in (e.get("email_from") or "").lower() for x in ("glootinfluencers.com", "trysaral.com")),
                                      "text": new_part(decode(e.get("body", "")))}
                                     for e in sorted(emails, key=lambda x: x.get("received_on") or "")]})
            print(f"  read #{k}: {out[-1]['email']} ({len(out[-1]['messages'])} msgs) ig={out[-1]['instagram']}")
            (OUT / a.out).write_text(json.dumps({"taken": time.strftime("%Y-%m-%d %H:%M"), "skip": a.skip, "threads": out},
                                                             indent=1, ensure_ascii=False), encoding="utf-8")
        # verifier: rebuild the list and compare flags of the threads we opened
        rd.open_inbox()
        after = {}
        def add2(d):
            for e in d["data"]["emails"]["edges"]:
                after[e["node"]["thread_id"]] = e["node"]
        add2(rd.lists[-1][1])
        while not all(t in after for t in pick) and len(after) < total:
            with page.expect_response(lambda r: "/inbox/all-email?after=" in r.url and "relationshipStageIds" not in r.url, timeout=60000) as resp:
                lg.safe_click(page.locator(".arrow-pagination-component > .box").last, "next_page")
            add2(resp.value.json())
        changed = [t for t in pick if t in after and flags(after[t]) != snap[t]]
        if changed:
            raise lg.Stop(f"VERIFIER: flags changed for {changed}")
        print("verifier OK: no unread/star/archive changes on the opened threads")
    lg.check()
    b.close()
if out:
    (OUT / a.out).write_text(json.dumps({"taken": time.strftime("%Y-%m-%d %H:%M"), "skip": a.skip, "threads": out},
                                                     indent=1, ensure_ascii=False), encoding="utf-8")
    print("saved", len(out), "threads ->", OUT / "stage_batch.json")
