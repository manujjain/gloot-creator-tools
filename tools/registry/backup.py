"""Backup = one restore point (the user 15 Nov 2026; BUILD_PLAN Phase 1).
  python tools/registry/backup.py "what changed"      copy memory in, commit everything (per .gitignore), push if a remote exists
  python tools/registry/backup.py --no-push "..."     local restore point only
Restore later: `git log` to find the time, then `git checkout <commit> -- <file>` (or the whole tree) - ask Claude.
Secrets and media are excluded by .gitignore; this script refuses to commit if a known secret file is staged."""
import datetime as dt
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
MEMORY = pathlib.Path.home() / ".claude/projects/c--projects-Glootnu-agent-gloot-influence-os/memory"
NEVER = ("service_account.json", "drive_token.json", "drive_client_secret.json", "saral_session.json", "ig_session.json")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def git(*a, check=True):
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode:
        sys.exit(f"git {' '.join(a)} failed: {r.stderr.strip()[:400]}")
    return r.stdout.strip()


def main():
    args = [a for a in sys.argv[1:] if a != "--no-push"]
    msg = args[0] if args else "backup"
    if MEMORY.exists():                                   # memory lives outside the project: copy it in
        dst = ROOT / "backup" / "memory"
        dst.mkdir(parents=True, exist_ok=True)
        for f in MEMORY.glob("*.md"):
            shutil.copy2(f, dst / f.name)
    git("add", "-A")
    staged = git("diff", "--cached", "--name-only").splitlines()
    bad = [f for f in staged if pathlib.Path(f).name in NEVER or "magic_token=" in f]
    if bad:
        git("reset", "-q")
        sys.exit(f"REFUSED: secret files staged: {bad}")
    if not staged:
        print("nothing changed")
    else:
        when = dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        git("-c", "user.name=backup", "-c", "user.email=noreply@local", "commit", "-q", "-m",
            f"{msg} ({when})\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
        print(f"restore point: {git('log', '-1', '--format=%h')} {when} | {len(staged)} files")
    if "--no-push" not in sys.argv and git("remote", check=False):
        r = subprocess.run(["git", "push", "-q", "origin", "main"], cwd=ROOT, capture_output=True, text=True)
        print("pushed to GitHub" if r.returncode == 0 else f"PUSH FAILED (kept locally): {r.stderr.strip()[:300]}")
    elif "--no-push" not in sys.argv:
        print("no GitHub remote yet - kept locally")


if __name__ == "__main__":
    main()
