"""Watch the user's "Write personalization" clicks (16 Nov 2026). Read-only.
Polls tools/learning/reply_queue/local_app/queue/personalize_requests.jsonl every few seconds and prints one line per
request that is NOT yet in requests_done.jsonl (this folder). Printing each request once per run; a request stays
pending until the Personalization window appends it to requests_done.jsonl, so nothing is lost between re-arms.
  python watch_requests.py            (runs until killed)
  python watch_requests.py --once     (print pending requests and exit)
"""
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REQ = HERE.parent / "reply_queue" / "local_app" / "queue" / "personalize_requests.jsonl"
DONE = HERE / "requests_done.jsonl"


def key(r):
    return f"{r.get('creator_id')}|{r.get('at')}"


def lines(p):
    if not p.exists():
        return []
    out = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(ln))
        except Exception:
            continue
    return out


def main(once):
    shown = set()
    while True:
        done = {key(r) for r in lines(DONE)}
        for r in lines(REQ):
            if r.get("done"):                         # our own "done, nothing changed" marker, not a request
                continue
            k = key(r)
            if k not in done and k not in shown:
                shown.add(k)
                print("REQUEST " + json.dumps(r, ensure_ascii=False), flush=True)
        if once:
            return
        time.sleep(5)


if __name__ == "__main__":
    main("--once" in sys.argv)
