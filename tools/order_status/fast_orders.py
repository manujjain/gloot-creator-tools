"""FAST ORDER CHECK (the user 24 Nov 2026: "make it faster like we did for other things; collect new onboarded order
details and tracking links"). READ-ONLY on Saral, writes the LOCAL order tab only (data/sheet1_tab.csv, through
check_orders' local sheet class). No board page, no profile pages, no clicks.

 1. Saral inbox opened once (learn_guard: network lock + click guard), auth taken from the page's own request.
 2. NEW ONBOARDED: Saral's inbox list API filtered to stage Onboarded (read_fast.Api) -> every Onboarded creator with
    her profile id + email. New = profile id not on the order tab yet.
 3. For each new creator: GET /dashboard/v2/profile/show/<id> (Instagram, name, list id for her profile link) and
    GET /dashboard/profile/orders/<id> (orders: number, products, tracking number). Added as a new row.
 4. Rows without a tracking link (To Be Fulfilled / new): their orders are read the same way; once Saral has a
    tracking number the GN tracking link is saved.
 5. STATUS ONLY FROM THE TRACKING LINK (the user 24 Nov): every not-Delivered row with a GN tracking link is checked on
    the courier tracking (check_orders.fast_check, Bob Go). No tracking number on Saral yet -> "To Be Fulfilled".

  python tools/order_status/fast_orders.py            dry run (prints, writes nothing)
  python tools/order_status/fast_orders.py --live     writes the local order tab, then refreshes the local files
  options: --no-new (skip step 2-3), --no-status (skip step 5)
Report: tools/order_status/last_fast_run.json
"""
import datetime as dt, json, pathlib, sys, time
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools" / "learning"))
import check_orders as co
import learn_guard as lg
import read_fast as rf
from read_threads import Reader, email_of
from playwright.sync_api import sync_playwright

API = "https://api.getsaral.com/dashboard"
PROFILE_URL = "https://app.getsaral.com/dashboard/profile/{list_id}/{pid}/"


def pid_of(url):
    parts = [p for p in (url or "").rstrip("/").split("/") if p]
    return parts[-1] if parts and len(parts[-1]) == 24 else ""


def order_info(api, pid):
    """-> (products text, latest order dict or None, order count). Products of ALL her orders, like the old tool."""
    orders = (api.get(f"{API}/profile/orders/{pid}") or {}).get("data") or []
    products = []
    for o in orders:
        for it in o.get("orderDetails") or []:
            n = ((it.get("productDetails") or {}).get("productName") or "").strip()
            if n:
                products.append(n)
    latest = max(orders, key=lambda o: o.get("createdAt") or "") if orders else None
    return ", ".join(products), latest, len(orders)


def connect_courier(ctx, rows, tries=10):
    """Bob Go channel from the first row that verifies. 1 Dec: the first row was 'Returned to sender' (unknown
    status -> Flag) and stopped the whole tracking step. One bad order must never stop the batch: try the next rows;
    the skipped ones are still checked (and flagged) in the main loop. Tested in test_edge_cases.py."""
    last_err = None
    for r0 in rows[:tries]:
        try:
            return co.capture_bobgo_channel(ctx, co.order_from_track_url(r0["tracking_link"]))
        except co.Flag as e:
            last_err = e
    raise SystemExit(f"courier connection failed on the first {min(tries, len(rows))} rows: {last_err}")


def main():
    a = sys.argv[1:]
    live = "--live" in a
    t0 = time.time()
    cfg = json.loads(co.CONFIG.read_text())
    sheet = co.GoogleSheet(cfg)                       # LOCAL order tab (data/sheet1_tab.csv), no network
    rep = {"started": co.now_ist(), "live": live, "added": [], "tracking_found": [], "changed": [], "flags": [],
           "checked_by_link": 0, "still_to_be_fulfilled": []}
    known = {pid_of(r["profile_url"]) for r in sheet.rows if r["profile_url"]}
    first_names = {}                                  # email -> Saral first name (fills EMPTY creators.csv names)
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1500, "height": 950})
        lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
        page = ctx.new_page()
        api = rf.Api(page)
        Reader(page).open_inbox()

        # ---- names only (the user 25 Nov): every creators.csv row with an EMPTY name and a Saral profile
        if "--names-only" in a:
            import csv as _csv
            sys.path.insert(0, str(ROOT / "tools" / "registry"))
            import creators_lib as cl
            rows = list(_csv.DictReader((ROOT / "data" / "creators.csv").open(encoding="utf-8")))
            todo = {r["creator_id"]: pid_of(r.get("saral_profile") or "") or (r.get("saral_profile_id") or "").strip()
                    for r in rows if not r["name"].strip()}
            got = {}
            for cid, p in todo.items():
                if not p:
                    continue
                try:
                    d = (api.get(f"{API}/v2/profile/show/{p}") or {}).get("data") or {}
                    got[cid] = (d.get("intelligentFirstName") or d.get("first_name") or "").strip()
                except lg.Stop:
                    raise
                except Exception:
                    pass
            lg.check(); b.close()
            skip = set(a[a.index("--skip") + 1].split(",")) if "--skip" in a else set()
            got = {k: v for k, v in got.items() if k not in skip}   # names the user wants to confirm himself
            print(f"names: {len(todo)} empty, {sum(1 for v in todo.values() if v)} with a Saral profile, "
                  f"{sum(1 for v in got.values() if v)} found in Saral")
            if live:
                print("filled:", cl.fill_empty_names(got, "fast_orders --names-only"))
                cl.propagate()
            else:
                for cid, v in list(got.items())[:60]:
                    print(f"  {cid} -> {v!r}")
            return

        # ---- 2-3: new Onboarded creators straight from Saral's data
        if "--no-new" not in a:
            nodes, total = api.listing(rf.STAGES["onboarded"])
            seen = {}
            for n in nodes.values():
                p = n.get("profile_id") or ""
                if p and p not in known and p not in seen:
                    seen[p] = email_of(n.get("display_name")) or (n.get("email_address") or "").lower()
            print(f"Onboarded in Saral: {len(nodes)} conversation(s); new (not on the order tab): {len(seen)}")
            for p, email in seen.items():
                try:
                    d = (api.get(f"{API}/v2/profile/show/{p}") or {}).get("data") or {}
                    ig = (d.get("profile_link") or "").strip()
                    handle = (d.get("user_name") or co.handle_from_ig(ig) or "").strip().lstrip("@")
                    if not ig and handle:
                        ig = f"https://www.instagram.com/{handle}/"
                    if handle and handle.lower() in sheet.handles():
                        print(f"  = @{handle}: already on the order tab (other profile), skipped"); continue
                    lists = d.get("lists") or []
                    if not lists:
                        rep["flags"].append(f"{email or p}: no list id on her Saral profile - not added"); continue
                    prof_url = PROFILE_URL.format(list_id=lists[0]["_id"], pid=p)
                    name = (d.get("name") or d.get("first_name") or "").strip()
                    first_names[email] = (d.get("intelligentFirstName") or d.get("first_name") or "").strip()
                    products, latest, n_orders = order_info(api, p)
                    sheet.add(ig, prof_url, name)
                    r = sheet.rows[-1]
                    upd = {"products": products, "email": email, "updated": co.now_ist()}
                    if latest and latest.get("trackingNumber"):
                        upd.update(tracking_link=co.TRACK_URL.format(order=latest["orderNumber"]),
                                   tracking_label=co.tracking_label("", "", n_orders), status="")
                    else:
                        upd["status"] = "To Be Fulfilled" if latest else ""
                    sheet.set(r, **upd)
                    rep["added"].append(f"@{handle} ({name}) {email} | order {latest.get('orderNumber') if latest else '-'} | {products or 'no order yet'}")
                    print(f"  + @{handle} ({name}) {email} | {products or 'no order yet'}"
                          f"{' | tracking GN' + str(latest['orderNumber']) if latest and latest.get('trackingNumber') else ''}")
                except lg.Stop:
                    raise
                except Exception as e:
                    rep["flags"].append(f"{email or p}: {type(e).__name__}: {str(e)[:120]}")

        # ---- 4: rows with no tracking link yet -> Saral's order data
        for r in sheet.rows:
            if r.get("tracking_link") or not r["profile_url"] or r["status"] == "Delivered":
                continue
            p = pid_of(r["profile_url"]); who = "@" + co.handle_from_ig(r["ig_url"])
            if not p:
                continue
            try:
                products, latest, n_orders = order_info(api, p)
            except lg.Stop:
                raise
            except Exception as e:
                rep["flags"].append(f"{who}: orders not read ({str(e)[:80]})"); continue
            if latest and latest.get("trackingNumber"):
                sheet.set(r, tracking_link=co.TRACK_URL.format(order=latest["orderNumber"]),
                          tracking_label=co.tracking_label("", "", n_orders), products=products or r["products"])
                rep["tracking_found"].append(f"{who}: GN{latest['orderNumber']}")
            elif latest:
                if r["status"] != "To Be Fulfilled":
                    if r["status"]:
                        rep["changed"].append(f"{who}: {r['status']} -> To Be Fulfilled")
                    sheet.set(r, status="To Be Fulfilled", updated=co.now_ist(), products=products or r["products"])
                rep["still_to_be_fulfilled"].append(who)
        lg.check()

        # ---- 5: status ONLY from the tracking link (courier)
        if "--no-status" not in a:
            rows = [r for r in sheet.rows if r["status"] != "Delivered" and co.order_from_track_url(r.get("tracking_link", ""))]
            if rows:
                channel = connect_courier(ctx, rows)
                for r in rows:
                    who = "@" + co.handle_from_ig(r["ig_url"])
                    try:
                        res = co.fast_check(r, channel, need_date=not r.get("delivered_at"))
                    except co.Flag as e:
                        rep["flags"].append(f"{who}: {str(e).splitlines()[0]}"); continue
                    old = r["status"]
                    sheet.set(r, status=res["status"], updated=co.now_ist(), tracking_link=res["tracking_link"],
                              tracking_label=res["tracking_label"])
                    if res["delivered_at"]:
                        sheet.set(r, delivered_at=res["delivered_at"], track_url=res["track_url"])
                    rep["checked_by_link"] += 1
                    if old != res["status"]:
                        rep["changed"].append(f"{who}: {old or '(new)'} -> {res['status']}"
                                              f"{' (' + res['delivered_at'] + ')' if res['delivered_at'] else ''}")
        lg.check()
        b.close()
    rep["seconds"] = round(time.time() - t0)
    rep["finished"] = co.now_ist()
    if live:
        sheet.save()
        if first_names:                               # new creators: fill EMPTY names from Saral (25 Nov)
            import csv as _csv
            sys.path.insert(0, str(ROOT / "tools" / "registry"))
            import creators_lib as cl
            by_e = {r["email"].strip().lower(): r["creator_id"] for r in _csv.DictReader((ROOT / "data" / "creators.csv").open(encoding="utf-8")) if r["email"].strip()}
            n = cl.fill_empty_names({by_e[e]: v for e, v in first_names.items() if e in by_e}, "fast_orders")
            rep["names_filled"] = n
        co._refresh_local("orders")
        # 27 Nov (the delivered-orders check didn't update the status): bring creators.csv in step with the
        # order tab right away - creators_sync rules: status FORWARD only (shipped / delivered), empty products and
        # delivery date filled, never over posted / affiliate_* / followup_* / declined (reported instead). Local only.
        try:
            sys.path.insert(0, str(ROOT / "tools" / "learning" / "reply_queue"))
            sys.path.insert(0, str(ROOT / "tools" / "registry"))
            import posted_index as _pi
            import creators_sync as _cs
            _pi.update()                                  # posted_index.json "orders" = the order tab just written
            srep = _cs.main(apply=True)
            rep["creators_sync"] = {"updated": srep["updated"], "added": srep["added"], "to_confirm": srep["to_confirm"]}
        except SystemExit as e:
            rep["flags"].append(f"creators_sync stopped: {e}")
        except Exception as e:
            rep["flags"].append(f"creators_sync failed: {type(e).__name__}: {str(e)[:150]}")
    (HERE / "last_fast_run.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\n{'LIVE' if live else 'DRY RUN (nothing written)'} | {rep['seconds']}s | added {len(rep['added'])} | "
          f"tracking found {len(rep['tracking_found'])} | checked by link {rep['checked_by_link']} | "
          f"changed {len(rep['changed'])} | flags {len(rep['flags'])}")
    for k in ("changed", "tracking_found", "still_to_be_fulfilled", "flags"):
        for x in rep[k]:
            print(f"  {k}: {x}")


if __name__ == "__main__":
    try:
        main()
    except lg.Stop as e:
        sys.exit(f"STOPPED: {e}")
