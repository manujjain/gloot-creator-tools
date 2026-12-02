"""Quick edit of a Reply Queue card (15 Nov: "Quick edit" = Claude edits directly; "Detailed" = communication agent).
  python revise.py <folder> <handle> <A|B|C> <new_text_file> "<the user's exact words>" [--no-rebuild]   (batch: rebuild once at the end)
folder: recent_replies | followups | conv_replies | to_review | invites
- keeps the old text in r["revisions"] (for learning), logs his words to knowledge/learning/edit-log.md,
  rebuilds the page. Then publish. The stamp is NOT changed (the conversation didn't change, only our draft).
"""
import datetime as dt, json, pathlib, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
KEY = {"A": "body", "B": "body_b", "C": "body_c", "D": "body_d"}
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

NO_REBUILD = "--no-rebuild" in sys.argv          # batch edits: rebuild once at the end (the user 17 Nov)
sys.argv = [x for x in sys.argv if x != "--no-rebuild"]
folder, handle, box, src, words = sys.argv[1:6]
f = ROOT / "tools" / "order_status" / folder / f"{handle}.json"
r = json.loads(f.read_text(encoding="utf-8"))
new = pathlib.Path(src).read_text(encoding="utf-8").strip()
now = dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30")
old = r.get(KEY[box], "")
r.setdefault("revisions", []).append({"at": now, "box": box, "mode": "quick", "his_words": words, "before": old})
r[KEY[box]] = new
f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
with open(ROOT / "knowledge" / "learning" / "edit-log.md", "a", encoding="utf-8") as log:
    log.write(f"\n{now[:16]} | QUICK EDIT | {r.get('draft_id', '')} {r.get('first_name', '')} (@{r.get('handle', handle)}) box {box} | "
              f"The user's words: \"{words}\" | applied directly by the main agent (no rule proposed).\n")
if NO_REBUILD:
    print(f"revised {folder}/{handle} box {box} | page NOT rebuilt (batch)")
    sys.exit(0)
p = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), args=[sys.executable, str(HERE / "posted_tab.py"), str(HERE / "reply-queue.html"), str(HERE / "reply-queue.html")],
                   capture_output=True, text=True, encoding="utf-8")
if p.returncode:
    sys.exit("REBUILD FAILED: " + p.stderr[-800:])
print(f"revised {folder}/{handle} box {box} | page rebuilt")
