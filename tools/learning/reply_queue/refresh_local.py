"""Refresh the local data files + the app page after a tracker run (16 Nov).

The app's cards read every fact from tools/registry/creators_lib.py, which reads the data/ files. Those files are
rebuilt by tools/registry/export_sources.py (local only, no sheet, ~0.4 s, idempotent) from:
  - story_seen.json  (written by story_check.py)
  - post_seen.json   (written by post_check.py)
  - posted_index.json (the local copy of the order sheet; refreshed here after the order tool, see below)
So every tool that changes one of those inputs calls after_run() at the end of a REAL run (never a dry run):
  1. orders only: posted_index.py refreshes the local copy of the order sheet (a read the order tool may do;
     re-reads only if the sheet changed)
  2. export_sources.py rebuilds data/orders.csv, stories.csv, posts.csv
  3. posted_tab.py rebuilds the app page (reply-queue.html), so the cards show the new facts after a reload
Never raises and never changes the tool's own exit code: a failure is printed as one LOCAL_REFRESH line.
Usage from a tool:  import refresh_local; refresh_local.after_run("stories")      # "stories" | "posts" | "orders"
By hand:            python tools/learning/reply_queue/refresh_local.py stories
"""
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STEPS = {
    "index": [HERE / "posted_index.py"],
    "export": [ROOT / "tools" / "registry" / "export_sources.py"],
    "page": [HERE / "posted_tab.py", HERE / "reply-queue.html", HERE / "reply-queue.html"],
}


def _run(args, timeout):
    r = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), args=[sys.executable, *map(str, args)], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def after_run(tool, steps=None):
    """-> the summary line (also printed)."""
    parts = []
    try:
        order = (["index"] if tool == "orders" else []) + ["export", "page"]
        for name in order:
            code, out = _run((steps or STEPS)[name], 300 if name == "index" else 120)
            lines = [l.strip() for l in out.splitlines() if l.strip()]
            if code != 0:
                parts.append(f"{name} FAILED: {(lines or ['no output'])[-1][:160]}")
                if name != "page":          # without fresh files a page rebuild would show the old facts anyway
                    break
                continue
            if name == "index":
                parts.append(next((l for l in lines if l.startswith("POSTED_INDEX")), "order sheet copy refreshed")[:120])
            elif name == "export":
                parts.append(next((l for l in lines if l.startswith("EXPORT")), "local files rebuilt")[:160])
            else:
                parts.append("app page rebuilt (reload the page to see it)")
        ok = not any("FAILED" in p for p in parts)
    except Exception as e:                  # never break the tool that called us
        ok, parts = False, parts + [f"error: {str(e)[:160]}"]
    line = f"LOCAL_REFRESH {'ok' if ok else 'INCOMPLETE'} after {tool} | " + " | ".join(parts)
    print(line, flush=True)
    return line


if __name__ == "__main__":
    after_run((sys.argv[1:] or ["stories"])[0])
