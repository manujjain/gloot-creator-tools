# Gloot creator tools

Code from a working Claude Code setup that runs Gloot's creator seeding and ambassador programme: reading creator emails in Saral, drafting replies, tracking orders, counting Instagram stories and posts, and managing affiliate stages.

**This is a reference library, not a ready-to-run app.** The tools were built around one laptop, one set of logins and local data files, none of which are included. Reuse a part by rebuilding it for your own setup (see "How to use it").

## What's inside

| Folder | What it does |
|---|---|
| `tools/learning/` | Read-only Saral inbox reader (`read_one.py`, `read_fast.py`) and the drafting system: local app (`reply_queue/local_app/`), background draft worker, inbox check, draft cards |
| `tools/order_status/` | Order tracking from courier links (`fast_orders.py`, `check_orders.py`), story check (`story_check.py`), post check (`post_check.py`), login scripts |
| `tools/sathi/` | Affiliate status from Sathi (read-only) and the Saral stage tools (codes, stages, active affiliates) |
| `tools/saral_campaign/` | Adds creators to a Saral email campaign |
| `tools/registry/` | Creator list helpers, sync between local files, and the sheet publisher |
| `tools/saral_helper_extension/`, `tools/saral_fill_extension/` | Chrome extensions used alongside Saral |
| `tools/hooks/` | Claude Code safety hooks (e.g. block live-site deploys, guard Saral browser actions) |
| `tools/story_vision/`, `tools/reference_videos/` | Helpers for checking story media and reference videos |
| `site/`, `site-test/` | Builders for the creator ideas website (live and test versions) |
| `.claude/` | Agents, skills and commands Claude uses (communication, follow-up, order checker, Saral/Sathi checkers, etc.) |
| `CLAUDE.md` | House rules the main Claude agent follows |
| `tools/DEV_CHECKLIST.md` | Checks to run before calling any change "done" |

## What's not included
Creator email threads, drafts, logs, data files (creator list, orders, stories, posts), media, logins/session files, API keys, and personal notes. Style rules and examples are personal and are not included either.

## Why it won't run as-is
- **Logins:** every tool needs its own Saral / Instagram / Google Drive / sheet login, created on your machine with the login scripts.
- **Paths:** some scripts point to the original project folder (`C:/projects/Glootnu agent/gloot-influence-os/...`).
- **Local data:** the tools read and write local files (`data/creators.csv`, order and story records) that aren't in this repo.
- **Linked steps:** after a run, tools update the creator list, rebuild the local app page and deploy the stories site. Missing pieces make those steps fail.

## How to use it
1. **Read [docs/WORKFLOW.md](docs/WORKFLOW.md)** to see how the parts connect (local app → inbox check → draft worker → drafting agent → daily data checks) and which folder does what.
2. **Learn from one part at a time.** Point Claude at a folder and ask it to explain how it works, e.g.:
   > Explain how `tools/learning/read_fast.py` and `learn_guard.py` keep the Saral reader read-only.
3. **Borrow proven pieces** (guardrails, edge-case fixes, safety rules) into your own setup. Don't run the code as-is, and don't ask Claude to rebuild the whole repo.

## Safety rules to keep
- Saral is **read-only** for automated tools unless a tool is explicitly built to write (and then only after a dry run and a human "yes").
- **Never send** emails to creators automatically. Claude drafts; a person sends.
- **Dry run first** for any bulk change. Creator IDs are permanent; rows are never deleted.
- Never promise anything (commission, products, dates) that isn't in the programme facts.
- The online sheet is written only by the publisher, only when explicitly asked.

## Requirements (of the original setup)
Python 3.10+, Playwright (with Chromium), Google Chrome. Story/post check also needs ffmpeg; the ideas site deploy needs Node + Wrangler (Cloudflare).

See [docs/WORKFLOW.md](docs/WORKFLOW.md) for the full workflow and [NOTES.md](NOTES.md) for naming notes.
