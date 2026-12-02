# Notes for anyone reusing this code

- This is a **reference copy** of a working setup, not a ready-to-run app. Paths, logins and local data files are not included.
- The original owner's name was replaced with **"the user"** throughout (comments, rules and a few labels).
- Two data labels changed with that replacement. If you reuse these parts, set a label that matches your own data:
  - `tools/registry/publish_sheet.py`: the sheet column header "Picked by the user".
  - `tools/registry/creators_lib.py`: the handle-source tag `"The user <date>"` (a typed correction counts as verified; `handle_verified()` checks the same prefix).
