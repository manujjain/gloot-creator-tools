Run the Gloot story tracker now (rules: memory "story-tracker"; pipeline: tools/order_status/REVIEWER.md).

1. Start the collector in the BACKGROUND from the project root (standard run, the user 18 Nov):
   `python tools/order_status/story_check.py --all-delivered`
   (Instagram session expired -> ask the user to run tools/order_status/ig_login.py; Drive token problem -> drive_login.py.)
2. While it runs, review as creators become ready (follow tools/order_status/REVIEWER.md; a reviewer subagent may do this):
   - New `tools/order_status/review_ready/<creator_id>.json` with status "ready" -> `--review-sheet <creator_id>` -> look at every sheet page.
   - Compare with knowledge/research/product-visual-id.md (product guide + product_images/) and her shipped products (top of the sheet).
   - RULE: a VIDEO story is never judged from the screenshot alone: only from its whole-video frames on the sheet (1 per second + END). Gloot can appear only at the end. Grid incomplete -> `--unsure`.
   - Gloot product clearly visible -> `--approve ID`. Own post shared to story / bought herself -> `--not-counted ID`.
   - Clearly not Gloot (whole video seen) -> `--reject ID`.
   - Unsure -> `--unsure ID --note "why"`: it stays pending and the user decides. Add it to the report with the screenshot/grid path, rebuild the gallery (`python tools/order_status/story_gallery.py`), and republish the live page.
   - Decisions made during the run are queued and applied when the run ends. After that: `--marker-done <creator_id>` for each creator.
3. Before saying done, verify `tools/order_status/story_run_report.json`:
   - `ok` is true.
   - creators watched = opened + no live stories + flagged.
   - downloads all finished.
   - Every marker is done.
   - Rerun `recheck_handles` (`--all-delivered --only ...`) or list them for the user.
   - Do the @glootgirl audit.
4. Report:
   - new stories per creator (time IST, tagged or not)
   - new glootgirl reposts
   - this week's totals (Fri-Thu) from the "Weekly report" tab
   - anything left pending or flagged

Optional handles to check only: $ARGUMENTS
