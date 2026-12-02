# Workflow: how the original setup works

This repo is a **reference copy**. It can't be run as-is: it depends on the original laptop, its accounts (Saral, Instagram, Sathi, Google Sheet, Google Drive, Cloudflare) and 30 GB+ of local data that aren't included. The only way to run it unchanged is to transfer the whole original project folder with access to those accounts.

Use this page to understand **what each part does and how the parts connect**, so you can find the right code to learn from.


The setup is a small **local app** with buttons that runs scripts and Claude in the background. The code for every box below is in this repo.

```
LOCAL APP  (a page on the computer only, http://127.0.0.1:8765)      tools/learning/reply_queue/local_app/
  cards + buttons: Refresh · Write reply · Quick edit · Sent · daily checks
        │  button click
        ▼
LOCAL SERVER (Python) ── runs the right script for each button       local_app/server.py
        │
        ├─► 1. INBOX CHECK (Refresh)                                   reply_queue/refresh.py, stamp_check.py
        │      who wrote since last time? which drafts are outdated?
        │
        ├─► 2. DRAFT WORKER (background, one job at a time)           reply_queue/draft_worker.py
        │      a) live read of ALL her Saral threads (read-only)       tools/learning/read_fast.py
        │      b) her record from local files (order, delivery,        tools/registry/creators_lib.py
        │         posts, affiliate stage)
        │      c) a "brief": history + facts + approved paragraphs     reply_queue/draft_pack.py
        │      d) Claude, as the COMMUNICATION AGENT, writes the draft .claude/agents/communication.md
        │      e) quality check → card saved → page rebuilt            reply_queue/cards_from_drafts.py
        │
        └─► 3. DAILY DATA BUTTONS                                      tools/order_status/, tools/sathi/
               orders · stories · posts · affiliate status
               keep the local files fresh → feed step 2b
        ▼
The user reads the card → edits / approves → (optional) paste into Saral   tools/learning/paste_to_saral.py
        ▼
The user clicks Send in Saral → clicks "Sent" in the app
        ▼
Logged: what was sent + edits → lessons → style rules (only on a "yes")
```

1. **Local app and server.** A web page that runs only on the computer (127.0.0.1). Each creator who needs attention is a **card**: her latest message, the draft (sometimes 2–3 options), questions to check, and buttons. Nothing is ever sent to creators.
2. **Inbox check (Refresh).** Reads the top of the Saral inbox (read-only) and compares it with time-stamps on each card: creators who **wrote again** need a new draft, drafts **already answered directly in Saral** are closed, and creators with **no card yet** are listed.
3. **Draft worker.** Live read of every thread → her facts from local files via her permanent Creator ID → a brief with her full history (so nothing is repeated) and the exact approved paragraphs → a background Claude call acting as the communication agent → the answer becomes a card, older cards for her are closed, and the page rebuilds itself. It also runs Quick edit, Detailed rewrite and follow-ups.
4. **Inside the communication agent.** Reads the house rules (brand and programme files always win, approved style rules, standing decisions) → detects her **phase** (pre-ship → in transit → delivered → posted → affiliate invited → affiliate active, plus side branches) → loads that phase's **playbook** → picks 3–5 similar past replies → calls a **specialist** if needed (commission, product, negotiation) → writes in a fixed shape (opener → personal line → answer → approved paragraphs → one closing line → sign-off) → **quality check** (nothing outside the programme facts, no invented facts, no pressure to post, every question answered, open questions above the email).
5. **Daily data buttons.** Track orders / new onboarded orders (courier tracking), story check and post check (Gloot-tagged content on Instagram), affiliate checks (Sathi). All write **local files only**, dry run first where they change anything.
6. **Decide, send, teach.** The user sends in Saral, clicks Sent in the app, edits are logged word for word, and "learn" proposes rules saved only on a yes.

**Guard rails:** never sends; Saral read-only (except filling a reply box on request); never promises anything outside the programme facts; data changes go to local files only, with a dry run first; IDs are permanent and rows are never deleted. See `tools/DEV_CHECKLIST.md` for the build checks.
