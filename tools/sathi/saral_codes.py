"""DISCOUNT CODE GENERATOR - "generate codes" (the user 23 Nov 2026). From the LOCAL files only (assumed up to date):

Who: a counted story/post (local Creator stories / posts tabs) AND Saral stage ONBOARDED or POSTED.
  - NOT in local Sathi  -> on her Saral profile: + Generate Discount Code -> Default Discount Template -> Make Primary
                           -> Generate. Saral then makes her affiliate link, adds her to Sathi and moves her to INVITED
                           (backend trigger) and the campaign emails the invite. If the stage does NOT become INVITED,
                           she is only FLAGGED (never changed by us).
                           If her profile ALREADY shows a code -> no second code; FLAG (local Sathi doesn't know her).
  - "new" in local Sathi and a code shows -> stage -> INVITED
  - "active" in local Sathi and a code shows -> stage -> ACTIVE AFFILIATE (the user 23 Nov: this tool may do it here)
  - in Sathi but NO code on her profile -> FLAG
Skipped + flagged: our status declined / dormant / issue, no Saral profile link, any other Saral stage.
Whose profile is opened: counted posters who are not in Sathi, plus Sathi creators whom the app's last Refresh
(live_stamps.json) saw in ONBOARDED / POSTED. The stage and code are always re-read on her profile first.

  python tools/sathi/saral_codes.py                    dry run (Generate / stage change captured + cancelled)
  python tools/sathi/saral_codes.py --only C123
  python tools/sathi/saral_codes.py --live --max 1
"""
import sys

import saral_core as sc

FROM = {"ONBOARDED", "POSTED"}


def plan(only):
    facts, cache = sc.local_facts(), sc.cached_stages()
    todo, flags = [], []
    for cid, c in facts.items():
        if (only and cid not in only) or not c["posted"]:
            continue
        seen = cache.get(c["email"].strip().lower(), set())
        if c["sathi"] and not (only or seen & FROM):
            continue                                   # in Sathi and the app saw her past Posted: nothing to do
        if c["status"].startswith(sc.SKIP_STATUS):
            flags.append(f"FLAG {cid} {c['name']}: counted post but our status is {c['status']!r} - not touched")
            continue
        if not c["pid"]:
            flags.append(f"FLAG {cid} {c['name']}: counted post but no Saral profile link in creators.csv")
            continue
        todo.append({**c, "seen": ",".join(sorted(seen)) or "?"})
    return todo, flags


def one(ctx, c, live):
    ids = sc.stage_ids()
    tag = f"{c['creator_id']} {c['name']}"
    g = sc.Guarded(ctx, c, live)
    try:
        g.open()
        now = g.stage()
        code = g.existing_code()
        # CHECK 1 (the user 23 Nov): the code, on its own, whatever her stage. Can't read it -> stop, never guess.
        if code is None:
            raise sc.Stop(f"{tag}: could not read her discount code details from Saral")
        if code and not c["sathi"]:
            sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "flagged: code already exists", "stage": now, "live": live})
            return f"SKIP {tag}: discount code already exists on her profile (stage {now}; local Sathi file doesn't list her yet) - no new code"
        # CHECK 2: the stage
        if now not in FROM:
            sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "flagged", "stage": now, "live": live})
            return f"FLAG {tag}: Saral stage is {now}, not ONBOARDED/POSTED - nothing done"

        if c["sathi"]:                                 # already in Sathi: only put her in the right stage
            want = {"new": "INVITED", "active": "ACTIVE AFFILIATE"}.get(c["sathi"])
            if not code or not want:
                sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "flagged", "stage": now, "sathi": c["sathi"], "code": bool(code)})
                return f"FLAG {tag}: Sathi {c['sathi']!r} but {'no code on her Saral profile' if not code else 'unknown Sathi status'} - nothing done"
            sid = ids.get(want) or (sc.ACTIVE_ID if want == "ACTIVE AFFILIATE" else None)
            label = next((o for o in g.menu_options() if o.strip().upper() == want), None)
            if not sid or not label:
                raise sc.Stop(f"{tag}: stage {want} has no learned id / is not in her menu")
            g.pick_stage(label, sid)
            if not live:
                if g.captured[-1:] != [{"profileId": c["pid"], "relationshipStageId": sid}]:
                    raise sc.Stop(f"{tag}: dry run captured an unexpected change request: {g.captured}")
                return f"DRY  {tag}: has code, Sathi {c['sathi']} -> {now} -> {want} (cancelled)"
            if g.sent != 1:
                raise sc.Stop(f"{tag}: the change request was not sent exactly once ({g.sent})")
            g.reload()
            after = g.stage()
            sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "moved" if after == want else "NOT CONFIRMED",
                    "from": now, "to": want, "after": after, "live": True})
            if after != want:
                raise sc.Stop(f"{tag}: after the change Saral shows {after!r}, not {want}")
            sc.set_status(c["creator_id"], "affiliate_invited" if want == "INVITED" else "affiliate_active",
                          f"Saral stage {now} -> {want} (generate codes: code already there, Sathi {c['sathi']})")
            return f"MOVED {tag}: {now} -> {want} (code already there; confirmed in Saral)"

        if code:                                       # not in local Sathi, but Saral already has a code
            sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "flagged: code but not in Sathi", "stage": now})
            return f"FLAG {tag}: her Saral profile already has a code but she is NOT in local Sathi - no second code"

        g.generate_code()
        if not live:
            b0 = g.captured[0] if len(g.captured) == 1 and isinstance(g.captured[0], dict) else {}
            ok = b0.get("influencerId") == c["pid"] and b0.get("makePrimary") is True
            ids = sc.stage_ids()
            if ok and not ids.get("DEFAULT_DISCOUNT_TEMPLATE"):        # pin the Default template id (first dry run)
                ids["DEFAULT_DISCOUNT_TEMPLATE"] = b0.get("discountTemplateId")
                sc.STAGE_IDS.write_text(__import__("json").dumps(ids, indent=1), encoding="utf-8")
            ok = ok and b0.get("discountTemplateId") == ids.get("DEFAULT_DISCOUNT_TEMPLATE")
            sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "dry run", "stage": now, "captured_ok": ok,
                    "captured_keys": sorted(g.captured[0].keys()) if g.captured and isinstance(g.captured[0], dict) else None})
            if not ok:
                raise sc.Stop(f"{tag}: dry run captured an unexpected Generate request: {g.captured}")
            return f"DRY  {tag}: {now}, no code -> would GENERATE (request cancelled; body keys {sorted(g.captured[0].keys())})"
        if g.sent != 1:
            raise sc.Stop(f"{tag}: the Generate request was not sent exactly once ({g.sent})")
        new = (g.coupon_reply or {}).get("currentCode") or ""
        after = now
        for _ in range(3):                             # Saral's trigger moves her to INVITED; give it a little time
            g.reload()
            after = g.stage()
            if after == "INVITED":
                break
        got = g.existing_code() or new
        sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "generated", "code": got, "from": now, "after": after, "live": True})
        if not got:
            raise sc.Stop(f"{tag}: Generate was sent but no code shows on her profile")
        sc.set_status(c["creator_id"], "affiliate_invited", f"discount code {got} generated (generate codes); Saral stage {now} -> {after}")
        if after != "INVITED":
            return f"FLAG {tag}: code {got} generated, but her stage is still {after} (Saral trigger did not move her to INVITED)"
        return f"DONE {tag}: code {got} generated, {now} -> INVITED (Saral trigger)"
    finally:
        g.close()


def main():
    a = sys.argv[1:]
    live = "--live" in a
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    mx = int(a[a.index("--max") + 1]) if "--max" in a else None
    if live and not mx:
        sys.exit("--live needs --max N (first live run: --max 1)")
    todo, flags = plan(only)
    # The user 29 Nov: --report <file> = a JSON summary for the local app's "Generate codes" button
    rp = a[a.index("--report") + 1] if "--report" in a else None
    rep = {"live": live, "planned": [], "skipped": [], "flags": list(flags), "results": [], "stopped": False}

    def save(**kw):
        if rp:
            import json, pathlib
            rep.update(kw)
            pathlib.Path(rp).write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"GENERATE CODES ({'LIVE' if live else 'DRY RUN'}): {len(todo)} profile(s) to check, {len(flags)} flagged from local files")
    for f in flags:
        print(" ", f)
    for c in todo:
        print(f"  to check {c['creator_id']} {c['name']}: Sathi {c['sathi'] or '-'} | last seen in app: {c['seen']}")
    if todo and "--no-fast" not in a:                # the user 25 Nov: fast pre-check from Saral's data, no pages
        import saral_fast
        ff = saral_fast.fast_facts([c["pid"] for c in todo])
        keep = []
        for c in todo:
            r = ff.get(c["pid"], {}); st, code = r.get("stage", "?"), r.get("code")
            tag = f"{c['creator_id']} {c['name']}"
            if code and st in ("INVITED", "ACTIVE AFFILIATE"):
                print(f"  FAST SKIP {tag}: code {code} already, stage {st} - nothing to do")
                rep["skipped"].append({"creator_id": c["creator_id"], "name": c["name"], "why": f"code {code} already, stage {st}"})
                continue
            elif not code and code is not None and st in FROM:
                print(f"  FAST would GENERATE {tag}: stage {st}, no code")
                act = f"generate code ({st}, no code yet)"
            elif code and st in FROM:
                print(f"  FAST needs stage fix {tag}: code {code} exists but stage {st} (page step decides)")
                act = f"stage fix (code {code} exists, stage {st})"
            else:
                print(f"  FAST page check {tag}: stage {st}, code {code!r}{' | ' + r['error'] if r.get('error') else ''}")
                act = f"check (stage {st}, code {code!r})"
            keep.append(c)
            rep["planned"].append({"creator_id": c["creator_id"], "name": c["name"], "action": act})
        todo = keep
        if not live:
            print(f"DRY RUN (fast pre-check only, no pages): {len(todo)} creator(s) would go to the page step")
            save()
            return
    else:
        rep["planned"] = [{"creator_id": c["creator_id"], "name": c["name"], "action": "check"} for c in todo]
        if not live:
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
    """Same decisions as one(), via saral_direct (stage/code re-read before, confirmed after)."""
    tag = f"{c['creator_id']} {c['name']}"
    now, code = d.stage(c["pid"]), d.code(c["pid"])
    if code is None:
        raise sc.Stop(f"{tag}: could not read her discount code details from Saral")
    if code and not c["sathi"]:
        sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "flagged: code already exists", "stage": now, "method": "api"})
        return f"SKIP {tag}: discount code already exists on her profile (stage {now}; local Sathi file doesn't list her yet) - no new code"
    if now not in FROM:
        sc.log({"creator_id": c["creator_id"], "tool": "codes", "result": "flagged", "stage": now, "method": "api"})
        return f"FLAG {tag}: Saral stage is {now}, not ONBOARDED/POSTED - nothing done"
    if c["sathi"]:
        want = {"new": "INVITED", "active": "ACTIVE AFFILIATE"}.get(c["sathi"])
        if not code or not want:
            return f"FLAG {tag}: Sathi {c['sathi']!r} but {'no code on her Saral profile' if not code else 'unknown Sathi status'} - nothing done"
        before = d.change_stage(c, FROM, want)
        sc.set_status(c["creator_id"], "affiliate_invited" if want == "INVITED" else "affiliate_active",
                      f"Saral stage {before} -> {want} (generate codes: code already there, Sathi {c['sathi']})")
        return f"MOVED {tag}: {before} -> {want} (code already there; confirmed in Saral)"
    if code:
        return f"FLAG {tag}: her Saral profile already has a code but she is NOT in local Sathi - no second code"
    before, got, after = d.generate(c, FROM)
    sc.set_status(c["creator_id"], "affiliate_invited", f"discount code {got} generated (generate codes); Saral stage {before} -> {after}")
    if after != "INVITED":
        return f"FLAG {tag}: code {got} generated, but her stage is still {after} (Saral trigger did not move her to INVITED)"
    return f"DONE {tag}: code {got} generated, {before} -> INVITED (Saral trigger)"


if __name__ == "__main__":
    main()
