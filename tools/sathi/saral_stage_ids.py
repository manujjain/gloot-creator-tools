"""LEARN the Saral stage ids (the user 23 Nov). Changes NOTHING in Saral: on ONE profile it lists the stage menu, then
picks each wanted stage with the change request CAPTURED and CANCELLED (aborted), and saves the ids it saw to
tools/sathi/output/saral_stage_ids.json. The page is reloaded at the end and the stage must be unchanged.

  python tools/sathi/saral_stage_ids.py C246
"""
import json
import sys

import saral_core as sc

WANT = ["Invited", "Posted", "Onboarded", "Active Affiliate"]


def main():
    cid = sys.argv[1]
    c = sc.local_facts().get(cid)
    if not c or not c["pid"]:
        sys.exit(f"{cid}: no Saral profile link in creators.csv")

    def learn(ctx, c, live):
        g = sc.Guarded(ctx, c, live=False)
        try:
            g.open()
            before = g.stage()
            opts = g.menu_options()
            print("  stage menu:", opts)
            ids = sc.stage_ids()
            for label in WANT:
                match = [o for o in opts if o.strip().lower() == label.lower()]
                if len(match) != 1 or label.upper() == before:
                    print(f"  skip {label!r}: {'current stage' if label.upper() == before else 'not in menu exactly once'}")
                    continue
                g.captured = []
                g.pick_stage(match[0], None, learn=True)
                got = [b for b in g.captured if isinstance(b, dict) and b.get("profileId") == c["pid"]]
                if len(got) != 1:
                    raise sc.Stop(f"learn {label}: expected 1 captured change request, got {g.captured}")
                ids[match[0].upper()] = got[0]["relationshipStageId"]
                print(f"  {match[0].upper()} = {ids[match[0].upper()]} (request cancelled)")
                g.reload()
                if g.stage() != before:
                    raise sc.Stop(f"after learning {label}: stage shows {g.stage()!r}, expected {before!r}")
            sc.STAGE_IDS.write_text(json.dumps(ids, indent=1), encoding="utf-8")
            sc.log({"creator_id": cid, "result": "learned stage ids", "ids": ids, "live": False})
            return f"LEARNED on {cid} (stage stays {before}): {ids}"
        finally:
            g.close()

    sc.run_each([c], learn, live=False)


if __name__ == "__main__":
    main()
