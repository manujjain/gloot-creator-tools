"""PreToolUse hook (Bash): any deploy to the LIVE creator ideas site (Cloudflare project 'glootideas') must be
confirmed by the user in a permission dialog, every time, in every chat (CLAUDE.md: live site frozen; new work goes to
'gloottest'). Reads the hook JSON on stdin; prints a permission decision only when it matches."""
import json
import re
import sys

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
cmd = ((d.get("tool_input") or {}).get("command") or "")
if re.search(r"wrangler", cmd) and re.search(r"deploy", cmd) and re.search(r"glootideas(?![\w-])", cmd):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": "LIVE SITE: this deploys to glootideas.pages.dev, which creators already use. "
                                    "Only allow it if the user explicitly asked for a live deploy. Test work goes to 'gloottest'."}}))
sys.exit(0)
