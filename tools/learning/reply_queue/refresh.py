"""One command for the Reply Queue refresh (the user 15 Nov): inbox scan -> stamps -> rebuild page. Then publish.
  python refresh.py            full check (every card; ~20 s)
  python refresh.py --quick    top of inbox only (creators who wrote again; ~10 s)
Prints one summary line + any changed cards + how many creators wrote with no card yet."""
import contextlib, io, pathlib, subprocess, sys, time
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stamp_check
t = time.time()
quick = "--quick" in sys.argv
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out = stamp_check.scan(quick=quick)
sheet_lines = []
# The posted check (check_posted.py) is NOT run here: only by the "Check posted" button (the user 15 Nov).
if not quick:
    # affiliate status guesses from the conversations -> "To confirm" in the Affiliate tab (the user 15 Nov). No sheet reads:
    # the sheet (posted + follow-ups due) is read ONLY by the "Check posted" button.
    ra = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), args=[sys.executable, str(HERE / "affiliate_status.py")], capture_output=True, text=True, encoding="utf-8")
    sheet_lines += [l for l in ra.stdout.splitlines() if l.startswith("AFFILIATE_CHECK")] or ["AFFILIATE WARNING: " + ra.stderr[-200:]]
# One card per creator (the user 17 Nov), full AND quick: refresh the v2 store, then close the open drafts you already answered
# directly in Saral (v2 status "sent": "you replied in Saral" / "you emailed her" after the draft was written). Only the
# creator's CURRENT draft file is closed (archived, never deleted). If the import fails nothing is closed.
auto_closed = []
ROOT = HERE.parents[2]
ri = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), args=[sys.executable, str(ROOT / "tools" / "registry" / "v2" / "import_cards.py")],
                    capture_output=True, text=True, encoding="utf-8")
if ri.returncode:
    sheet_lines.append("V2 IMPORT WARNING (nothing auto-closed): " + ((ri.stdout or "") + (ri.stderr or ""))[-300:])
else:
    import card_close
    try:
        auto_closed = card_close.close_replied_in_saral(ROOT / "tools" / "order_status", ROOT / "data" / "v2" / "cards")
    except Exception as ex:
        sheet_lines.append(f"AUTO-CLOSE WARNING: {ex}")
# The user 18 Nov: Instagram handles come ONLY from her Saral profile link. For creators in the threads just checked whose
# handle is empty / not Saral-verified, read the link (guarded, read-only, capped per refresh) -> creators_lib.set_handle_from_saral.
# Runs before the page rebuild so new cards show the right handle. A failure here never blocks the refresh.
if "--no-ig" not in sys.argv:
    try:
        rg = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                            args=[sys.executable, str(HERE.parent / "saral_ig_refresh.py"), *(["--quick"] if quick else [])],
                            capture_output=True, text=True, encoding="utf-8", timeout=240)
        ig_lines = [l for l in rg.stdout.splitlines() if l.startswith("IG_CHECK")]
        sheet_lines += ig_lines or ["IG_CHECK WARNING: " + ((rg.stdout or "") + (rg.stderr or ""))[-300:]]
    except subprocess.TimeoutExpired:
        sheet_lines.append("IG_CHECK WARNING: timed out (nothing written by the unfinished run)")
r = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), args=[sys.executable, str(HERE / "posted_tab.py"), str(HERE / "reply-queue.html"), str(HERE / "reply-queue.html")],
                   capture_output=True, text=True, encoding="utf-8")
if r.returncode:
    sys.exit("REBUILD FAILED: " + r.stderr[-800:])
chg = [c for c in out["changed"] if not c.get("not_rechecked")]
cur_n = len([c for c in out["current"] if not c.get("not_rechecked")])
chg_n = len([c for c in out["changed"] if not c.get("not_rechecked")])
print(f"{'QUICK' if quick else 'FULL'} {time.time() - t:.0f}s | threads {out.get('threads_checked', '?')} | cards checked {cur_n + chg_n} "
      f"| current {cur_n} | changed {chg_n} | wrote, no card {len(out['she_wrote_last_no_card'])} | page rebuilt")
for c in out["changed"]:
    if not c.get("not_rechecked"):            # quick check: only cards whose thread was actually looked at
        print(f"  CHANGED {c['folder']}/{c['handle']} | {c['why']}")
for kid, src, why in auto_closed:
    print(f"  AUTO-CLOSED {src} ({kid}) | {why} -> Replied directly in Saral")
for l in sheet_lines:
    print(l)
