"""Claude marks queued requests as finished, so the page's "Claude working: N left" counts down (the user 15 Nov).
  python done.py --list                 pending requests (index, time, action, who)
  python done.py <index> [<index>..] "what was done"     mark these done + write a line in the check log
  python done.py all "what was done"    mark every pending request done
"""
import datetime as dt
import json
import pathlib
import sys

Q = pathlib.Path(__file__).resolve().parent / "queue"
REQ, DONE, LOG = Q / "requests.jsonl", Q / "done.json", Q / "claude_log.jsonl"   # NOT the check log (the user: log = checks only)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def load():
    reqs = [json.loads(l) for l in REQ.read_text(encoding="utf-8").splitlines() if l.strip()] if REQ.exists() else []
    done = set(json.loads(DONE.read_text(encoding="utf-8")).get("ats", [])) if DONE.exists() else set()
    return reqs, done


if __name__ == "__main__":
    reqs, done = load()
    key = lambda r: f"{r.get('at')}|{r.get('action')}|{r.get('id')}"
    pend = [r for r in reqs if key(r) not in done]
    if sys.argv[1:2] == ["--list"] or len(sys.argv) < 2:
        for i, r in enumerate(pend):
            print(i, r.get("at"), r.get("action"), "|", r.get("who") or r.get("id") or "", "|", (r.get("text") or "")[:80].replace("\n", " / "))
        sys.exit()
    note = sys.argv[-1] if len(sys.argv) > 2 and not sys.argv[-1].isdigit() else ""
    picks = pend if sys.argv[1] == "all" else [pend[int(x)] for x in sys.argv[1:] if x.isdigit()]
    done |= {key(r) for r in picks}
    DONE.write_text(json.dumps({"ats": sorted(x for x in done if x)}, indent=1), encoding="utf-8")
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": dt.datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S+05:30"), "kind": "Claude finished",
                             "ok": True, "text": note or ", ".join(sorted({r.get('action') for r in picks}))}, ensure_ascii=False) + "\n")
    print(f"marked {len(picks)} done; {len(pend) - len(picks)} still pending")
