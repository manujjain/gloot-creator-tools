# Dev checklist: before any tool or app change is called "done"

Added 1 Dec 2026 to stop basic mistakes in development.
Every builder (main chat, app-builder, any agent) goes through this list. Each real incident adds a line, so the
same mistake can't happen twice.

## 1. One bad item never stops the batch
- Every loop over creators / orders / threads / posts: a bad item is FLAGGED (in the report) and the loop goes on.
- A setup step that uses ONE item (e.g. "connect using the first order") must fall back to the next item.
- If everything fails: stop with a clear one-line message, never a raw traceback.

## 2. Test the awkward cases, not only normal data
- Run the tool's offline tests plus its awkward-cases file (orders: `python tools/order_status/test_edge_cases.py`).
- Think through: empty / missing field, unknown status, 404 / not found, duplicate creator, two rows for one email,
  very long text, emoji, non-South-African number, network timeout, page slow to load.
- Unknown values are FLAGGED, never guessed (e.g. a new courier status).

## 3. Failure-mode review by a second agent
- For a new tool or a big change: a separate agent reviews ONLY "what input would break this or stop the whole run?"
  It gets the code, not the builder's conclusion.

## 4. Dry run before live
- Every tool that writes: dry run by default; live only on the user's word. Read the dry-run report before saying done.

## 5. Waiting / timing (Playwright)
- Never `time.sleep()` inside a sync Playwright session (it blocks events): use `page.wait_for_timeout()` (30 Nov).
- Pages re-render after opening: wait for the element to stay stable before filling (30 Nov, Quill error).

## Incident log (add one line per incident)
| Date | Tool | What broke | Rule / test added |
|---|---|---|---|
| 30 Nov | phone_record.py | time.sleep blocked Playwright events, nothing recorded | section 5; `--selftest` |
| 30 Nov | paste_to_saral.py | Quill error on 3 of 7 tabs (box re-rendered) | section 5; stable wait + retries + typing fallback |
| 30 Nov | paste_to_saral.py | read-back check only compared parts of the text | full word-for-word check |
| 1 Dec | fast_orders.py (Track / Onboarded orders buttons) | first order "Returned to sender" stopped the whole tracking step | section 1; `connect_courier()` + test_edge_cases.py |
