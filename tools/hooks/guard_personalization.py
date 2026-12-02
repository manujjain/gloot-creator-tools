"""PreToolUse hook (Bash): personalization runs only on the user's confirmation in the window that runs it (the user 16 Nov).
Any command that runs the personalization tools (Instagram reader ig_recent.py, publish.py) makes Claude Code show a
permission dialog first. Reads the hook JSON on stdin; prints a decision only when it matches."""
import json
import re
import sys

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
cmd = ((d.get("tool_input") or {}).get("command") or "")
# 16 Nov (later): no permission prompt every time -> the Instagram reader ig_recent.py no longer
# asks (his clicks on "Write personalization" are the go-ahead). Only the retired publish.py still asks.
if re.search(r"(?<![\w-])publish\.py", cmd):     # personalize/publish.py (not publish_sheet.py)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": "PERSONALIZATION: this starts a personalization step (Instagram read or publish). "
                                    "It runs only when the user confirms here."}}))
sys.exit(0)
