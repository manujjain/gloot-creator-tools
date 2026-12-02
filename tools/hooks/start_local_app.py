"""SessionStart hook: start the Reply Queue local app (http://127.0.0.1:8765) if it isn't running yet.
Starts it detached, so it keeps running after the chat that started it closes. Silent; never blocks the chat."""
import os
import pathlib
import socket
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SERVER = ROOT / "tools" / "learning" / "reply_queue" / "local_app" / "server.py"


def running():
    try:
        with socket.create_connection(("127.0.0.1", 8765), timeout=1):
            return True
    except OSError:
        return False


if not running() and SERVER.exists():
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    log = open(SERVER.parent / "queue" / "server.log", "a", encoding="utf-8")
    subprocess.Popen([sys.executable, str(SERVER)], cwd=str(SERVER.parent), stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True,
                     env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
sys.exit(0)
