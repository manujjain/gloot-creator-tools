"""PreToolUse hook (Claude in Chrome tools): any browser action on Saral (app.getsaral.com) needs the user's OK in a
permission dialog. Saral is read-only for Claude (CLAUDE.md: never send anything); our own Saral readers are
already network-locked, this guards the browser route too. Reads the hook JSON on stdin."""
import json
import sys

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
ti = json.dumps(d.get("tool_input") or {}).lower()
if "getsaral.com" in ti or "getsaral" in ti:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": "SARAL: this browser action touches app.getsaral.com. Claude must never send, tag, move "
                                    "or mark anything in Saral. Allow only if the user asked for it."}}))
sys.exit(0)
