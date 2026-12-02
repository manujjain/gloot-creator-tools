"""Offline tests for the reviewer decision queue (19 Nov fix: a run applied only 104 of 126 queued lines).
Every queued decision must be applied exactly once, even if the reviewer appends while the run is ending.
No Instagram, no network, no Drive, no real data: every path goes to a temp folder.
Run: python tools/order_status/test_story_queue.py"""
import sys, json, os, time, shutil, pathlib, tempfile, threading, types
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import story_check as sc
import check_orders as co

passed = failed = 0
TMP = pathlib.Path(tempfile.mkdtemp(prefix="story_queue_test_"))


def check(name, got, expect=True):
    global passed, failed
    ok = got == expect
    passed += ok
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> got {got!r}, expected {expect!r}"))


sc.READY_DIR = TMP / "review_ready"
sc.RUN_LOCK = sc.READY_DIR / "_collector_running.json"
sc.QUEUE = sc.READY_DIR / "_queued_decisions.jsonl"
sc.DECIDE_LOCK = sc.READY_DIR / "_decide.lock"
sc.SEEN = TMP / "story_seen.json"
sc.REVIEW = TMP / "story_review.json"
sc.RUN_REPORT = TMP / "story_run_report.json"
sc.HERE = TMP
sc.DRIVE_TOKEN = TMP / "no_drive_token.json"
sc.READY_DIR.mkdir(parents=True)
saved = dict(_run=sc._run, decide=sc.decide, refresh_gallery=sc.refresh_gallery, _refresh_local=sc._refresh_local,
             Tabs=sc.Tabs, recount=sc.recount)
sc.refresh_gallery = lambda: None
sc._refresh_local = lambda tool: None
PROC = sc.processing_path()


def ns(**k):
    return types.SimpleNamespace(**{**{x: None for x in sc.DECISION_KEYS}, "note": None, "by_user": False,
                                    "apply_queued": False, **k})


def reset():
    for p in sc.READY_DIR.glob("_*"):
        p.unlink()
    sc.save_json(sc.SEEN, {})
    sc.save_json(sc.REVIEW, {})
    sc.RUN_REPORT.unlink(missing_ok=True)


def applied_records():
    out = []
    for p in sorted(sc.READY_DIR.glob("_applied_*.jsonl")):
        out += [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    return out


class Recorder:
    """Fake decide(): records each story id it applied; optional delay / failure / lock check."""
    def __init__(self, delay=0.0, fail_on=None, watch_lock=False):
        self.ids, self.delay, self.fail_on, self.watch_lock, self.lock_seen = [], delay, fail_on, watch_lock, []
        self.lock = threading.Lock()

    def __call__(self, a):
        sids = [s for k in sc.DECISION_KEYS for s in (getattr(a, k) or [])]
        if self.fail_on and self.fail_on in sids:
            raise TimeoutError("The read operation timed out")
        if self.watch_lock:
            self.lock_seen.append(sc.RUN_LOCK.exists() and sc.collector_running())
        time.sleep(self.delay)
        with self.lock:
            self.ids += sids


# ============================================================ 1. concurrent appends while the run ends
reset()
rec = Recorder(delay=0.01, watch_lock=True)
sc.decide = rec
N_DURING, N_AFTER = 40, 40
reviewer_out = {}
started = threading.Event()


def reviewer():
    """A reviewer deciding one story at a time through the real command path (queue or direct)."""
    codes = []
    started.wait()
    for i in range(N_DURING + N_AFTER):
        codes.append(sc.decision_command(ns(approve=[f"9{i:03d}"])))
        time.sleep(0.004)
    reviewer_out["codes"] = codes


def fake_run(args):
    started.set()
    time.sleep(0.15)                 # the collector works while the reviewer queues decisions
    return {"ok": True, "problems": []}


sc._run = fake_run
t = threading.Thread(target=reviewer)
t.start()
rep = sc.run(types.SimpleNamespace(dry_run=False))
t.join()
want = [f"9{i:03d}" for i in range(N_DURING + N_AFTER)]
check("concurrent: every decision applied", sorted(rec.ids), want)
check("concurrent: each exactly once (no duplicates)", len(rec.ids), len(set(rec.ids)))
check("concurrent: applied in the order they were made", rec.ids, want)
check("concurrent: queue + processing file empty", (sc.queued_entries(), sc.QUEUE.exists(), PROC.exists()),
      ([], False, False))
check("concurrent: every reviewer command exited 0", set(reviewer_out["codes"]), {0})
q = rep["queue"]
check("concurrent: report queue counts add up (queued = applied, left 0)", (q["queued"] == q["applied"], q["left"]),
      (True, 0))
check("concurrent: some decisions went through the queue during the run", q["queued"] > 0)
check("concurrent: report saved with queue counts, ok", json.loads(sc.RUN_REPORT.read_text(encoding="utf-8"))["queue"]["left"]
      == 0 and rep["ok"])
check("concurrent: run lock released", sc.RUN_LOCK.exists(), False)
recd = [s for e in applied_records() for s in e["approve"]]
check("concurrent: every queued line kept once in the _applied_ record (run + any handoff apply)",
      (recd == rec.ids[:len(recd)], len(recd) >= q["applied"], len(recd) == len(set(recd))), (True, True, True))

# raw drain with a second thread appending straight into the queue file while drain_queue takes/applies it
reset()
rec = Recorder(delay=0.002)
stop = threading.Event()
appended = []


def appender():
    i = 0
    while not stop.is_set() or i < 5:
        sc.queue_decisions(ns(reject=[f"8{i:03d}"]))
        appended.append(f"8{i:03d}")
        i += 1
        time.sleep(0.001)


th = threading.Thread(target=appender)
th.start()
time.sleep(0.03)
tot = {"applied": 0}
with sc.DecideMutex():
    for _ in range(3):
        tot["applied"] += sc.drain_queue(decide_fn=rec)["applied"]
    stop.set()
    th.join()
    tot["applied"] += sc.drain_queue(decide_fn=rec)["applied"]
check("raw drain while appending: every appended line applied once", (sorted(rec.ids), len(rec.ids)),
      (sorted(appended), len(appended)))
check("raw drain while appending: applied count matches", tot["applied"], len(appended))

# ============================================================ 2. lock released only after the queue is empty
reset()
rec = Recorder(watch_lock=True)
sc.decide = rec
for i in range(5):
    sc.queue_decisions(ns(approve=[f"7{i:03d}"]))
more = {"done": False}


def run_with_late_decision(args):
    return {"ok": True, "problems": []}




def decide_and_add(a):
    rec(a)
    if not more["done"]:              # a reviewer decides WHILE the run is applying the queue
        more["done"] = True
        code = sc.decision_command(ns(not_counted=["7999"]))
        more["code"] = code


sc.decide = decide_and_add
sc._run = run_with_late_decision
rep = sc.run(types.SimpleNamespace(dry_run=False))
check("lock: held (collector running) during every applied decision", all(rec.lock_seen) and len(rec.lock_seen) == 6)
check("lock: decision made during the apply was QUEUED and applied by the same run",
      (rec.ids[-1], more["code"], rep["queue"]["applied"], rep["queue"]["left"]), ("7999", 0, 6, 0))
check("lock: released after the queue was empty", (sc.RUN_LOCK.exists(), sc.queued_entries()), (False, []))

# a reviewer who queued just as the run released its lock applies the queue herself (handoff)
reset()
sc.save_json(sc.RUN_LOCK, {"pid": os.getpid()})
rec = Recorder()
sc.decide = rec
real_running = sc.collector_running
calls = {"n": 0}


def running_then_gone(lock=None):
    calls["n"] += 1
    if calls["n"] == 1:
        return True                    # her first check: the run is going
    sc.RUN_LOCK.unlink(missing_ok=True)
    return False                      # it ended right after her append


sc.collector_running = running_then_gone
code = sc.decision_command(ns(approve=["6001"]))
sc.collector_running = real_running
check("handoff: line queued as the run ended is applied by the reviewer command", (code, rec.ids, sc.queued_entries()),
      (0, ["6001"], []))

# ============================================================ 3. exception mid-apply
reset()
for i in range(5):
    sc.queue_decisions(ns(approve=[f"5{i:03d}"]))
rec = Recorder(fail_on="5002")
with sc.DecideMutex():
    q = sc.drain_queue(decide_fn=rec)
check("mid-apply error: the lines before it applied", rec.ids, ["5000", "5001"])
check("mid-apply error: counts queued 5 = applied 2 + left 3, error kept", (q["queued"], q["applied"], q["left"],
      "TimeoutError" in (q["error"] or "")), (5, 2, 3, True))
check("mid-apply error: unapplied lines kept, in order (failed line first)",
      [e["approve"][0] for e in sc.queued_entries()], ["5002", "5003", "5004"])
r = sc.record_queue({"ok": True, "problems": []}, q)
check("mid-apply error: report ok=false + QUEUE NOT FULLY APPLIED problem",
      (r["ok"], r["problems"][0].startswith("QUEUE NOT FULLY APPLIED: 3 left - run --apply-queued")), (False, True))
check("mid-apply error: marker can't be closed while lines are left", sc.marker_done("C1")[0], False)
sc.queue_decisions(ns(approve=["5005"]))           # a new decision arrives meanwhile
rec2 = Recorder()
with sc.DecideMutex():
    q2 = sc.drain_queue(decide_fn=rec2)
check("--apply-queued after the error: the rest applied once, in order", (rec2.ids, q2["left"]),
      (["5002", "5003", "5004", "5005"], 0))
check("mid-apply error: across both applies every line exactly once", sorted(rec.ids + rec2.ids),
      [f"5{i:03d}" for i in range(6)])

# the same failure inside a real run(): report not ok, lock released, lines kept
reset()
for i in range(3):
    sc.queue_decisions(ns(approve=[f"4{i:03d}"]))
sc.decide = Recorder(fail_on="4001")
sc._run = lambda args: {"ok": True, "problems": []}
rep = sc.run(types.SimpleNamespace(dry_run=False))
saved_rep = json.loads(sc.RUN_REPORT.read_text(encoding="utf-8"))
check("run with a failing apply: report not ok, counts saved", (saved_rep["ok"], saved_rep["queue"]["queued"],
      saved_rep["queue"]["applied"], saved_rep["queue"]["left"]), (False, 3, 1, 2))
check("run with a failing apply: lock still released, 2 lines kept", (sc.RUN_LOCK.exists(), len(sc.queued_entries())),
      (False, 2))
sc.decide = Recorder()
code = sc.decision_command(ns(apply_queued=True))
check("--apply-queued finishes it (exit 0)", (code, sc.decide.ids, sc.queued_entries()), (0, ["4001", "4002"], []))

# a direct decision while old lines are still stuck goes BEHIND them (never applied first)
reset()
sc.queue_decisions(ns(approve=["3000"]))
sc.decide = Recorder(fail_on="3000")
code = sc.decision_command(ns(reject=["3001"]))
check("direct decision behind stuck lines: queued, not applied, exit 1",
      (code, sc.decide.ids, [e["approve"] + e["reject"] for e in sc.queued_entries()]), (1, [], [["3000"], ["3001"]]))

# ============================================================ 4. idempotent re-apply
reset()
sc.save_json(sc.SEEN, {"2001": {"decision": "gloot"}, "2002": {"decision": "not_gloot"},
                       "2003": {"decision": "gloot_not_counted"}})
sc.save_json(sc.REVIEW, {"2004": {"unsure": True, "note": "end cut"}, "2005": {"handle": "x"}})
sc.queue_decisions(ns(approve=["2001"]))
sc.queue_decisions(ns(reject=["2002"]))
sc.queue_decisions(ns(not_counted=["2003"]))
sc.queue_decisions(ns(unsure=["2004"], note="end cut"))
sc.queue_decisions(ns(approve=["2001", "2005"]))      # half done: only 2005 still to apply
rec = Recorder()
with sc.DecideMutex():
    q = sc.drain_queue(decide_fn=rec)
check("idempotent: already-applied lines skipped, only the open id applied", rec.ids, ["2005"])
check("idempotent: counts (5 lines, 4 already applied, 0 left)", (q["queued"], q["applied"], q["already_applied"],
      q["left"]), (5, 5, 4, 0))

# crash AFTER a decision was saved but BEFORE its line left the processing file -> no second apply
reset()
sc.save_json(sc.REVIEW, {"1001": {"handle": "x"}, "1002": {"handle": "x"}})
sc.queue_decisions(ns(not_counted=["1001"]))
sc.queue_decisions(ns(not_counted=["1002"]))
real_write = sc._write_lines
boom = {"armed": True}


def decide_saves(a):
    seen, review = sc.load_json(sc.SEEN, {}), sc.load_json(sc.REVIEW, {})
    for sid in a.not_counted or []:
        review.pop(sid, None)
        seen[sid] = {"decision": "gloot_not_counted"}
        uploads.append(sid)
    sc.save_json(sc.SEEN, seen)
    sc.save_json(sc.REVIEW, review)


def write_crash(path, lines):
    if boom["armed"] and path == PROC and len(lines) == 1:
        boom["armed"] = False
        raise OSError("crash after the decision was saved")
    return real_write(path, lines)


uploads = []
sc._write_lines = write_crash
with sc.DecideMutex():
    q = sc.drain_queue(decide_fn=decide_saves)
sc._write_lines = real_write
check("crash after save: line kept (2 left)", q["left"], 2)
with sc.DecideMutex():
    q = sc.drain_queue(decide_fn=decide_saves)
check("crash after save: re-apply skips the saved one, no second upload", (uploads, q["already_applied"], q["left"]),
      (["1001", "1002"], 1, 0))

# real decide(): --not-counted on a story already moved -> no second move / Drive upload
reset()
import media_rules as mr
moves = []
real_move = mr.move_not_counted
mr.move_not_counted = lambda paths, drive=None: moves.append(paths) or list(paths)


class FakeTabs:
    def __init__(self, main, dry):
        self.values = {sc.STORY_TAB: [sc.STORY_HEAD], sc.REPOST_TAB: [sc.REPOST_HEAD], sc.WEEK_TAB: [sc.WEEK_HEAD]}
    def save(self): pass


real_gs, real_cfg = co.GoogleSheet, co.CONFIG
co.GoogleSheet = lambda cfg: None
co.CONFIG = TMP / "config.json"
co.CONFIG.write_text("{}")
sc.Tabs, sc.recount = FakeTabs, (lambda tabs: None)
sc.save_json(sc.SEEN, {"0001": {"decision": "gloot_not_counted", "shot": "a.png", "orig": "a.mp4"}})
sc.save_json(sc.REVIEW, {"0002": {"handle": "x", "shot": "b.png", "orig": "b.mp4"}})
saved["decide"](ns(not_counted=["0001", "0002"]))
check("decide(): already not-counted story not moved/uploaded again; the new one is", moves, [["b.png", "b.mp4"]])
check("decide(): both end as gloot_not_counted", sorted(k for k, v in sc.load_json(sc.SEEN, {}).items()
      if v.get("decision") == "gloot_not_counted"), ["0001", "0002"])
mr.move_not_counted = real_move
co.GoogleSheet, co.CONFIG = real_gs, real_cfg

# ============================================================ done
for k, v in saved.items():
    setattr(sc, k, v)
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
