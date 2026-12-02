# Setup guide: Saral reply-drafting assistant (Claude desktop app)

This guide sets up a **simple drafting assistant** in your own Claude Code project, then explains the **full workflow** of the original setup, so you can see how the pieces in this repo fit together and borrow parts later.

---

## Part 1: Before you start (5 min)
1. Install the **Claude desktop app** (claude.ai/download) and sign in.
2. Create an empty folder, e.g. `C:\projects\saral-assistant`.
3. In the app, switch to **Claude Code**, choose that folder, and start **one chat** for the whole setup.

**Tips for the Pro plan**
- Pro has usage limits that reset every few hours, so the setup is split into **7 small steps**, pasted one after another **in the same chat**. Paste the next step only when Claude has finished the current one.
- If Claude stops because of the limit, wait for the reset, then type **"continue step N"** in the same chat. Everything is saved in the folder.
- Use **Opus** for the setup steps and **Sonnet** for daily drafting (switch with `/model`). You can also try Sonnet for both.
- Approve commands when Claude asks. If one looks odd, ask Claude what it does first.

---

## Part 2: Setup prompts (paste one at a time, same chat)

### Step 1: Tools and house rules
> Step 1 of 7. Check for Python 3.10+ and install it if missing (winget on Windows), then install playwright and its Chromium browser, and check that Google Chrome is installed. Then create CLAUDE.md with these rules: I manage creator partnerships and reply to creators by email in Saral (app.getsaral.com). You only draft; never send, paste, archive, delete or mark anything in Saral. Saral is strictly read-only. Never promise anything not in config/program.md. Open questions go in a list above each draft, never inside the email. Always read all of a creator's threads live before drafting. Login files and creator data stay on this computer. Keep answers short to save usage. Also create .gitignore covering tools/saral_session.json, output/ and knowledge/drafts.md. Tell me when done.

### Step 2: Your rules book (you fill it in)
> Step 2 of 7. Create config/program.md as a short template with these sections: products we send, commission, follower discount, timelines, how codes and links work, what we must NEVER promise, my name and email sign-off. Then stop and wait for me to fill it in.

*You:* open the file, fill it in, save it, then type "done".

### Step 3: Saral login
> Step 3 of 7. Write tools/login.py: it opens Saral in a visible Chromium window, I log in, and when I close the window it saves the session to tools/saral_session.json. Never print its contents. Run it and wait for me.

*You:* log in with your own Saral account, then close the window.

### Step 4: The Reader
> Step 4 of 7. Write tools/saral_read.py, strictly read-only:
> - `--stage <name>`: list every conversation in that Saral stage (the inbox's "Filter by Stage"; find the stage ids from the requests the page makes when a stage is picked), and keep only creators where SHE sent the last message across ALL her threads, newest first.
> - `--email <address>`: all threads for one creator.
> - Save each creator's threads (subject, thread link https://app.getsaral.com/dashboard/inbox?threadId=..., every message with date and us/her) to output/threads/<email>.txt, plus a summary in output/stage_list.json.
> - Reuse the authorization of the page's own requests to api.getsaral.com. Block every click, key press and non-read request. Never mark anything read/unread/archived. Afterwards, check that the unread/star/archive flags didn't change.
> - If one creator fails, note it and carry on.
> - Use page.wait_for_timeout(), never time.sleep(). Match creators on the email in the API data (Saral shortens emails on screen). If Saral errors on big requests, read in small batches.
> Then ask me for one creator's email and one small stage name, test both, and show me a short result.

*Tip:* this repo's `tools/learning/read_fast.py`, `read_one.py` and `learn_guard.py` show a working version of this reader and its read-only guard.

### Step 5: The Writer and your voice
> Step 5 of 7. Create .claude/agents/communication.md, an agent that drafts a reply from a creator's thread file: read every thread first; never repeat what we already told her in any thread; only facts from config/program.md; warm, short, in my voice; open questions above the draft; sign off from program.md. Save each draft to knowledge/drafts.md (email, thread link, date) and log my feedback word for word to knowledge/edit-log.md. Create knowledge/examples.md and knowledge/style-rules.md, then ask me to paste 3–5 real replies I've written and liked into examples.md. Wait for me, then test one draft using the thread file from step 4.

### Step 6: The one-click command and the drafts page
> Step 6 of 7. Create .claude/commands/draft.md, used as `/draft <stage>`:
> 1. run `python tools/saral_read.py --stage <stage>`, tell me how many creators need a reply (names + date of her last message, newest first), and skip anyone whose last message is only an emoji reaction (say so);
> 2. draft each one with the communication agent;
> 3. write output/drafts.html and open it in my browser. One card per creator, newest first: name, email, stage, last-message date, open questions highlighted yellow above the draft, the draft, a Copy button (draft only), an "Open thread in Saral" link, and a Done tick that greys the card (remembered in the browser only). Clean, works on mobile, rebuilt every run.
> Never send or paste anything into Saral. Test it on the small stage from step 4.

### Step 7: Learning and edits
> Step 7 of 7. Create .claude/commands/learn.md: "learn: <lesson>" proposes a numbered style rule with the example it came from, and only adds it to knowledge/style-rules.md after I say yes. Add to CLAUDE.md: "redo <name>: <change>" revises that creator's draft, logs my words and rebuilds output/drafts.html; "response for <email>: <instruction>" drafts for one creator. Then give me a short summary of the whole setup and the daily commands.

---

## Part 3: Daily use
1. **`/draft <stage>`**: the drafts page opens.
2. Read each card. To change one: **`redo <name>: shorter, don't mention X`**.
3. Click **Copy**, then **Open thread in Saral**, paste, and **send it yourself**.
4. Tick **Done**.
5. One creator: **`response for name@email.com: <what to say>`**.
6. Teach it: **`learn: <lesson>`**.
7. If Saral logs you out: **"run the Saral login again"**.

To save usage: draft one stage at a time; for big stages ask for "the newest 10 first".

---

## Part 4: How the simple setup works
Three helpers work in a line, with you at the end.

1. **The Reader collects the emails.** It opens Saral in the background with your saved login, lists the stage, and keeps only creators who **wrote last across all their threads**. For each, it saves **all** her threads, so nothing earlier is missed or repeated. It only reads, and checks afterwards that nothing in your inbox changed.
2. **The Writer drafts each reply.** It reads her whole history, checks the **rules book** (`config/program.md`) for what can and can't be promised, copies **your style** from your examples and approved rules, and writes a short, warm reply to what she actually asked. When unsure, it writes a question **above** the draft instead of guessing.
3. **The Page shows everything:** one card per creator, newest first, with questions in yellow, the draft, a **Copy** button and an **Open thread in Saral** link.
4. **You decide and send.** Edit or ask Claude to redo it, paste it into Saral, send it yourself, tick Done.

**How it improves:** your corrections are logged; `learn:` proposes a rule that's saved only on your yes.

---

## Part 5: The full workflow of the original setup (how this repo fits together)

The original setup is a bigger version: a small **local app** with buttons that runs scripts and Claude in the background. The code for every box below is in this repo.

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

---

## Part 6: Rules to keep
- Claude never sends, pastes, archives, deletes or marks emails. **You** send.
- Only `config/program.md` decides what can be promised. Keep it up to date.
- Login files, creator data and the drafts page stay on your computer.
- Test on one creator before running a whole stage.
- If a draft states a fact you're unsure of, check `program.md` before sending.
