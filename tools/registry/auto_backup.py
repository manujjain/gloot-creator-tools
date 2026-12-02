"""Automatic GitHub backup, run by a Claude Code Stop hook in EVERY chat of this project (the user 15 Nov 2026).
- At most once every 15 minutes (state file), never two at once (lock file).
- Skips while a story / post check is running, so a half-written tracker file is never saved (catches up next time).
- Uses backup.py (which refuses to commit any of the 5 key files) and pushes to GitHub.
Always exits 0 and prints nothing on success, so it never disturbs a chat. Errors go to auto_backup.log.
Manual run:  python tools/registry/auto_backup.py --now
"""
import datetime as dt
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STATE = HERE / ".auto_backup_last"
LOCK = HERE / ".auto_backup.lock"
LOG = HERE / "auto_backup.log"
EVERY = 15 * 60


def log(msg):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


def tracker_running():
    """True if story_check.py / post_check.py is running (Windows)."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Select-Object -ExpandProperty CommandLine"],
                             capture_output=True, text=True, timeout=20).stdout
        return any(x in out for x in ("story_check.py", "post_check.py"))
    except Exception:
        return False


def main():
    now = time.time()
    force = "--now" in sys.argv
    if not force and STATE.exists() and now - STATE.stat().st_mtime < EVERY:
        return
    if LOCK.exists() and now - LOCK.stat().st_mtime < 600:
        return
    if tracker_running():
        log("skipped: story/post check running")
        return
    LOCK.write_text(str(os.getpid()))
    try:
        r = subprocess.run([sys.executable, str(HERE / "backup.py"), "auto backup"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", timeout=300,
                           env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
        out = (r.stdout + r.stderr).strip().replace("\n", " | ")
        log(("ok: " if r.returncode == 0 else f"FAILED ({r.returncode}): ") + out[:500])
        STATE.write_text(dt.datetime.now().isoformat())
    except Exception as e:
        log(f"FAILED: {e}")
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"FAILED (outer): {e}")
    sys.exit(0)
