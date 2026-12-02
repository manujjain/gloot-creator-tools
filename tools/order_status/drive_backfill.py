"""Make sure every story/post ORIGINAL (and its screenshot) is in Drive ("Gloot Story Proof").

Rules: knowledge/rules/story-media-rules.md (15 Nov 2026 - replaces the 13 Nov rule that sent rejected media to Drive too).
  counted stories / posts -> Drive folder <handle>          (same as the trackers use)
  glootgirl reposts       -> Drive folder "_glootgirl reposts"
  Gloot, not counted      -> Drive folder "_gloot not counted"
  rejected (no Gloot)     -> NEVER uploaded anywhere (local only)
Files already in the folder (same name) are skipped, so this is safe to re-run.
Run: python tools/order_status/drive_backfill.py [--only-counted]
"""
import sys, json, pathlib, argparse

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import story_check as sc

HERE = pathlib.Path(__file__).parent


def files_of(x):
    o = x.get("orig")
    fs = [x.get("shot")] + (o if isinstance(o, list) else [o])
    return [pathlib.Path(p) for p in fs if p]


def folder_for(x, kind):
    d = x.get("decision")
    if d == "repost":
        return "_glootgirl reposts"
    if d == "gloot":
        return x["handle"]
    if d == "gloot_not_counted":
        return "_gloot not counted"
    return None                                  # not_gloot (rejected) is NEVER uploaded (the user 15 Nov)                                  # pending / before_delivery: skip for now


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only-counted", action="store_true")
    a = ap.parse_args()
    drive = sc.Drive()
    done = skipped = missing = failed = 0
    for name in ("story_seen.json", "post_seen.json"):
        seen = json.loads((HERE / name).read_text(encoding="utf-8"))
        for x in seen.values():
            sub = folder_for(x, name)
            if not sub:
                continue
            for p in files_of(x):
                if not p.exists():
                    missing += 1
                    continue
                try:
                    drive.upload(p, sub)
                    done += 1
                except Exception as e:
                    failed += 1
                    print("FAIL", p.name, str(e)[:100])
                if done % 50 == 0 and done:
                    print(f"  {done} files checked/uploaded...", flush=True)
    print(f"\nDone: {done} files in Drive, {missing} files not on disk, {failed} failed")


if __name__ == "__main__":
    main()
