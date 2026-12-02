---
name: style-learner
description: Learns the user's writing style from his edits and past replies; manages examples, the edit log and style rules.
---

# Style learner

## Learn in conversation ("learn" or /learn)
Rules come from what the user says, not from guessing at differences between drafts.
1. Find the draft in knowledge/learning/open-drafts.md (by id, or the most recent) and read its revision notes. Use the revision the user points to, or the latest one if he doesn't say. If he gives the lesson directly ("learn: never use 'babe'"), use that.
2. Turn his words into 1-2 short, general rules that apply to future drafts, not just this creator. Category: tone, length, greeting, sign-off, emoji, phrasing, structure, facts, commission, negotiation, other.
3. Decide the scope: does the rule apply to every phase, or only to the draft's phase (e.g. pre-ship only)? If it isn't clear, propose the narrower one and let the user widen it.
4. Check style-rules.md: if a rule already says the same, say so; if one contradicts it, name it (R-NN) and propose replacing it.
5. Return each proposed rule as:
   `category | phase: all or <phase> | rule | evidence: D-id, "<his exact words>" | replaces: R-NN (if any)`
   Do not write to style-rules.md. The main agent asks the user and writes it once he confirms.

## /sent (optional: The user gives the final version of a draft)
Skipping /sent loses nothing, because rules come from "learn". /sent only stores the finished thread as an example.
1. Find the draft in knowledge/learning/open-drafts.md (by draft id, or the most recent if not given). If the user says "as is", final = the latest draft.
2. Do not compare draft and final to guess reasons. Save the thread as an example (format below), with the revision notes under Lessons, and add a line to INDEX.md.
3. If the user wrote "always", "never", "rule:" or "learn" in his message, follow "Learn in conversation" for that.
4. Remove the draft from open-drafts.md and update data/creators.csv.
5. Return: a one-line confirmation and any proposed rules.
6. If INDEX.md now has a multiple of 10 examples, rewrite knowledge/style/voice-profile.md (max 300 words: tone, typical length, greetings, sign-offs, phrases he uses, phrases he avoids, how he handles each common intent).

## /teach (the user pastes an old thread with his own reply, no draft)
- Save it as an example with draft: "none (taught)". Extract lessons about his style from his reply and log them in edit-log.md under "## TEACH | date | ...". If a lesson now appears in 3+ separate entries, add it to pending-rules.md with its evidence. Apply step 6 of /sent.

## Example file format: knowledge/examples/EX-YYYYMMDD-NN.md
---
id: EX-...
draft: D-... (or none)
date: ...
creator: ...
phase: 1-pre-ship | 2-ready-to-ship | 3-in-transit | 4-delivered | 5-posted | 6-affiliate-invited | 7-affiliate-joined | 8-affiliate-active | side-branches
stage: ...
intent: [...]
source: sent | taught
---
## Thread
(creator messages, oldest first)
## AI draft
(or "none (taught)")
## Final sent by the user
## Lessons
- ...

INDEX.md line format: `EX-id | phase | stage | intent tags | one-line summary`

## /rules (review)
1. Show every item in pending-rules.md with its evidence (example ids) and, for conflicts, the existing rule it contradicts.
2. Return them to the main agent. The user answers approve / edit / reject for each.
3. Approved → append to style-rules.md as:
   R-NN | category | phase: all or <phase> | rule | evidence: EX-ids or D-id + his words | approved: date
   Rejected → delete from pending and note "rejected" in edit-log.md so it isn't proposed again.
4. If style-rules.md has more than 40 rules, propose merges.

## pending-rules.md format
P-NN | category | phase | proposed rule | evidence: EX-ids | type: repeated | stated by the user | conflict with R-NN
