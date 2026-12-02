"""Read ONE creator's conversation(s) by email - read-only. Since 24 Nov 2026 this runs the FAST
reader (read_fast.py: inbox list + thread messages straight from Saral's inbox API, no thread page opened, flags
compared before/after). Same contract as before for every caller (app server, verify_sent, affiliate_status):
exit 0 + "verifier OK" on success, "VERIFIER" on a flag change, tools/learning/output/threads/<email>.json written,
the messages printed. Old browser-page version kept as read_one_slow.py.
Usage: python tools/learning/read_one.py someone@example.com"""
import json, sys, pathlib
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
if len(sys.argv) < 2:
    sys.exit(__doc__)
EMAIL = sys.argv[1].lower().strip()
sys.argv = [sys.argv[0], "--emails", EMAIL]
import read_fast
import learn_guard as lg
try:
    read_fast.main()                      # prints "verifier OK ..." or exits with "VERIFIER: ..." / a stop reason
except lg.Stop as e:
    sys.exit(str(e))
d = json.loads((HERE / "output" / "threads" / f"{EMAIL}.json").read_text(encoding="utf-8"))
for t in d["threads"]:
    print(f"== {t['subject']} | stage {t['stage']} | {len(t['messages'])} msgs | flags {t['flags_before']} | {t['thread_url']}")
    for m in t["messages"]:
        print(f"--- {(m['date'] or '')[:16]} {'GLOOT' if m['ours'] else 'CREATOR'}\n{m['text'][:1500]}\n")
print("verifier OK: no unread/star/archive changes")
