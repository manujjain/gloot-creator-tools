"""STAGE CHECKER - "check stages" (the user 23 Nov 2026). Puts creators into the right Saral stage, ONLY among
ONBOARDED / POSTED / INVITED, from the LOCAL files only (assumed up to date):

  correct stage   rule (local files)
  INVITED         in data/sathi_affiliates.csv with status "new"
  POSTED          counted story/post (local Creator stories / posts tabs), NOT in local Sathi
  ONBOARDED       delivered (data/orders.csv), no counted post, NOT in local Sathi
  (none)          active in Sathi -> never touched here (only "check for active affiliates" does that)

Moves only FROM Onboarded / Posted / Invited. Everything else is FLAGGED, never changed:
  - Saral shows ACTIVE AFFILIATE (e.g. "new" in Sathi but Active affiliate in Saral)
  - any other Saral stage (Reached Out, In Conversation, Rejected, ...)
  - creators.csv status declined / dormant / issue
  - our records say invited/active but she is not in local Sathi
Whose profile is opened: everyone whose correct stage is not what the app's last Refresh saw (live_stamps.json);
--all opens every in-scope profile. The stage is ALWAYS re-read on her profile before a change.

  python tools/sathi/saral_stages.py                    dry run (nothing changes in Saral)
  python tools/sathi/saral_stages.py --only C123        one creator (or C1,C2)
  python tools/sathi/saral_stages.py --live --max 1     change the first one only
  python tools/sathi/saral_stages.py --only C127 --from-active   also move a NAMED creator out of ACTIVE AFFILIATE
                                                        (the user's explicit ask per creator; never for a whole run)
"""
import sys

import saral_core as sc

MOVABLE = {"ONBOARDED", "POSTED", "INVITED"}


def correct(c):
    if c["sathi"] == "active":
        return None, "active in Sathi (only 'check for active affiliates')"
    if c["sathi"] == "new":
        return "INVITED", "Sathi status new"
    if c["sathi"]:
        return None, f"Sathi status {c['sathi']!r} (unknown)"
    if c["posted"]:
        return "POSTED", f"counted: {c['posted']['stories']} stories, {c['posted']['posts']} posts; not in Sathi"
    if c["delivered"]:
        return "ONBOARDED", "delivered, no counted post, not in Sathi"
    return None, "not delivered"


def plan(only, everyone):
    facts, cache = sc.local_facts(), sc.cached_stages()
    todo, flags = [], []
    for cid, c in facts.items():
        if only and cid not in only:
            continue
        want, why = correct(c)
        if not want:
            continue
        if c["status"].startswith(sc.SKIP_STATUS):
            flags.append(f"FLAG {cid} {c['name']}: correct stage {want} but our status is {c['status']!r} - not touched")
            continue
        if c["status"].startswith("affiliate_") and not c["sathi"]:
            flags.append(f"FLAG {cid} {c['name']}: our status {c['status']!r} but NOT in local Sathi - not touched")
            continue
        if not c["pid"]:
            flags.append(f"FLAG {cid} {c['name']}: correct stage {want} but no Saral profile link in creators.csv")
            continue
        seen = cache.get(c["email"].strip().lower(), set())
        if not (only or everyone) and seen == {want}:
            continue                                   # app's last Refresh already saw the right stage
        todo.append({**c, "want": want, "why": why, "seen": ",".join(sorted(seen)) or "?"})
    return todo, flags


def one(ctx, c, live):
    ids = sc.stage_ids()
    if c["want"] not in ids:
        raise sc.Stop(f"no learned id for stage {c['want']} (run saral_stage_ids.py)")
    g = sc.Guarded(ctx, c, live)
    try:
        g.open()
        now = g.stage()
        tag = f"{c['creator_id']} {c['name']}"
        if now == c["want"]:
            sc.log({"creator_id": c["creator_id"], "tool": "stages", "result": "already right", "stage": now, "live": live})
            return f"OK   {tag}: already {now}"
        # --from-active (the user 23 Nov, Lindaokuhle C127): ONLY with --only; lets a named creator leave ACTIVE AFFILIATE
        if now not in MOVABLE and not (c.get("from_active") and now == "ACTIVE AFFILIATE"):
            sc.log({"creator_id": c["creator_id"], "tool": "stages", "result": "flagged", "stage": now, "want": c["want"], "live": live})
            return f"FLAG {tag}: Saral shows {now}, correct is {c['want']} ({c['why']}) - not changed"
        label = next((o for o in g.menu_options() if o.strip().upper() == c["want"]), None)
        if not label:
            raise sc.Stop(f"{tag}: stage {c['want']} not in her stage menu")
        g.pick_stage(label, ids[c["want"]])
        if not live:
            ok = g.captured[-1:] == [{"profileId": c["pid"], "relationshipStageId": ids[c["want"]]}]
            sc.log({"creator_id": c["creator_id"], "tool": "stages", "result": "dry run", "from": now, "to": c["want"], "captured_ok": ok})
            if not ok:
                raise sc.Stop(f"{tag}: dry run captured an unexpected change request: {g.captured}")
            return f"DRY  {tag}: {now} -> {c['want']} ({c['why']}) (cancelled)"
        if g.sent != 1:
            raise sc.Stop(f"{tag}: the change request was not sent exactly once ({g.sent})")
        g.reload()
        after = g.stage()
        sc.log({"creator_id": c["creator_id"], "tool": "stages", "result": "changed" if after == c["want"] else "NOT CONFIRMED",
                "from": now, "to": c["want"], "after": after, "live": True})
        if after != c["want"]:
            raise sc.Stop(f"{tag}: after the change Saral shows {after!r}, not {c['want']}")
        # our status follows only forward: INVITED -> affiliate_invited; POSTED -> posted (never over affiliate_*);
        # ONBOARDED -> our status is left as it is (it already says delivered / followup_N)
        status = {"INVITED": "affiliate_invited", "POSTED": "posted"}.get(c["want"])
        if status == "posted" and c["status"].startswith(("posted", "affiliate_")):
            status = None
        sc.set_status(c["creator_id"], status, f"Saral stage {now} -> {c['want']} (check stages: {c['why']})")
        return f"MOVED {tag}: {now} -> {c['want']} (confirmed in Saral)"
    finally:
        g.close()


def main():
    a = sys.argv[1:]
    live = "--live" in a
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    mx = int(a[a.index("--max") + 1]) if "--max" in a else None
    if live and not mx:
        sys.exit("--live needs --max N (first live run: --max 1)")
    todo, flags = plan(only, "--all" in a)
    if "--from-active" in a:
        if not only:
            sys.exit("--from-active needs --only C123 (named creators only)")
        todo = [{**c, "from_active": True} for c in todo]
    # The user 29 Nov: --report <file> = a JSON summary for the local app's "Check stages" button
    rp = a[a.index("--report") + 1] if "--report" in a else None
    rep = {"live": live, "checked": len(todo), "planned": [], "ok": 0, "flags": list(flags), "results": [], "stopped": False}

    def save(**kw):
        if rp:
            import json, pathlib
            rep.update(kw)
            pathlib.Path(rp).write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"CHECK STAGES ({'LIVE' if live else 'DRY RUN'}): {len(todo)} profile(s) to check, {len(flags)} flagged from local files")
    for f in flags:
        print(" ", f)
    for c in todo:
        print(f"  to check {c['creator_id']} {c['name']}: correct {c['want']} | last seen in app: {c['seen']}")
    if todo and "--no-fast" not in a:                # the user 25 Nov: fast pre-check from Saral's data, no pages
        import saral_fast
        ff = saral_fast.fast_facts([c["pid"] for c in todo])
        keep = []
        for c in todo:
            st = ff.get(c["pid"], {}).get("stage", "?")
            code = ff.get(c["pid"], {}).get("code")
            tag = f"{c['creator_id']} {c['name']}"
            if code and c["want"] in ("POSTED", "ONBOARDED"):
                # she has a discount code = she was invited; our local Sathi file is just behind (25 Nov guard)
                print(f"  FAST FLAG {tag}: has code {code} (Saral {st}) but local files say {c['want']} - not moved; "
                      f"refresh the local Sathi file (sathi_read.py --apply)")
                rep["flags"].append(f"{tag}: has code {code} (Saral {st}) but local files say {c['want']} - not moved (refresh the Sathi list)")
            elif st == c["want"]:
                print(f"  FAST OK {tag}: already {st}")
                rep["ok"] += 1
            elif st in MOVABLE or (c.get("from_active") and st == "ACTIVE AFFILIATE"):
                print(f"  FAST would MOVE {tag}: {st} -> {c['want']} ({c['why']})")
                keep.append(c)
                rep["planned"].append({"creator_id": c["creator_id"], "name": c["name"], "action": f"{st} -> {c['want']} ({c['why']})"})
            else:
                print(f"  FAST FLAG {tag}: Saral shows {st}, correct is {c['want']} - not changed")
                rep["flags"].append(f"{tag}: Saral shows {st}, correct is {c['want']} - not changed")
        todo = keep
        if not live:
            print(f"DRY RUN (fast pre-check only, no pages): {len(todo)} creator(s) would be moved")
            save()
            return
    elif not live:
        rep["planned"] = [{"creator_id": c["creator_id"], "name": c["name"], "action": f"check -> {c['want']}"} for c in todo]
        save()
    if mx:
        todo = todo[:mx]
    if "--pages" in a:                               # old page-click path (fallback)
        done = sc.run_each(todo, one, live) or []
    else:                                            # 27 Nov: direct API, same checks (saral_direct.py)
        import saral_direct
        done = saral_direct.run_direct(todo, one_direct, live)
    save(results=done, stopped=len(done) < len(todo))


def one_direct(d, c):
    """Same decisions as one(), via saral_direct (stage re-read before, confirmed after)."""
    tag = f"{c['creator_id']} {c['name']}"
    now, code = d.stage(c["pid"]), d.code(c["pid"])
    if now == c["want"]:
        return f"OK   {tag}: already {now}"
    if code and c["want"] in ("POSTED", "ONBOARDED"):
        return f"FLAG {tag}: has code {code} (Saral {now}) but local files say {c['want']} - not moved; refresh sathi_read.py --apply"
    allowed = MOVABLE | ({"ACTIVE AFFILIATE"} if c.get("from_active") else set())
    if now not in allowed:
        sc.log({"creator_id": c["creator_id"], "tool": "stages", "result": "flagged", "stage": now, "want": c["want"], "method": "api"})
        return f"FLAG {tag}: Saral shows {now}, correct is {c['want']} ({c['why']}) - not changed"
    before = d.change_stage(c, allowed, c["want"])
    status = {"INVITED": "affiliate_invited", "POSTED": "posted"}.get(c["want"])
    if status == "posted" and c["status"].startswith(("posted", "affiliate_")):
        status = None
    sc.set_status(c["creator_id"], status, f"Saral stage {before} -> {c['want']} (check stages: {c['why']})")
    return f"MOVED {tag}: {before} -> {c['want']} (confirmed in Saral)"


if __name__ == "__main__":
    main()
