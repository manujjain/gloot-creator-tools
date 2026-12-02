"""Tell the local app whether the main Claude chat is watching queue/requests.jsonl (the user 17 Nov).
When requests are pending and Claude is paused (or the last beat is older than 35 min), the page shows a yellow
"Claude is paused" bar so queued clicks don't look broken.
  python heartbeat.py on      Claude is watching (also counts as a beat)
  python heartbeat.py beat    still watching: refresh the time (run each time the watcher is (re-)armed)
  python heartbeat.py off     Claude is paused: queued work waits
  python heartbeat.py         show the current state
"""
import datetime as dt
import json
import pathlib
import sys

HB = pathlib.Path(__file__).resolve().parent / "queue" / "claude_heartbeat.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

if __name__ == "__main__":
    arg = (sys.argv[1:2] or [""])[0].lower()
    if arg in ("on", "beat", "off"):
        HB.write_text(json.dumps({"at": dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30"), "paused": arg == "off"}),
                      encoding="utf-8")
    print(HB.read_text(encoding="utf-8") if HB.exists() else "no heartbeat yet (page treats Claude as not watching)")
