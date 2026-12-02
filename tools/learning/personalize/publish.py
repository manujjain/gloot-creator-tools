"""Attach personalization options to cards (the user 15 Nov 2026). LOCAL FILES ONLY.
For each creator with options/<creator_id>.json (named by Creator ID or email on the command line; the Instagram
username is only a detail), writes onto her open card the four fields personal_options / personal_noted_at /
product_line / openers, so the local app can show the picker. Nothing else in the card is touched.

  python publish.py C123 her@email ...      (or --all)

This script NEVER writes the online sheet (the user 16 Nov: "the agent responsible for pushing to the server should be
one"): the only sheet writer is tools/registry/publish_sheet.py, which copies data/personalization.csv (written by
save_csv.py) to the Personalization tab. Never sends anything.
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OS = ROOT / "tools" / "order_status"
OPENERS = ["Hope you are having a lovely week!", "Hope you're having a lovely weekend!",
           "Hope your Gloot goodies arrived safely and you're having a lovely week!"]


def creators():
    """Keyed by creator_id (the user 16 Nov: the Creator ID is the key, never the Instagram username)."""
    return {c["creator_id"]: c for c in json.loads((HERE / "creators.json").read_text(encoding="utf-8"))}


def resolve(arg, cs):
    """A creator ID (C123) or her email -> creator_id. Never an Instagram username."""
    a = arg.strip().lower()
    if arg.strip().upper() in cs:
        return arg.strip().upper()
    hit = [k for k, c in cs.items() if (c.get("email") or "").lower() == a]
    return hit[0] if len(hit) == 1 else None


def _plain(products):
    import re
    ps = [re.sub(r"^Gloot ", "", p.strip()) for p in re.split(r",|\+| and ", products or "") if p.strip()]
    if not ps:
        return "your Gloot goodies"
    return "the " + (ps[0] if len(ps) == 1 else ", ".join(ps[:-1]) + " and " + ps[-1])


def status_safe(c, o, card):
    """The user 16 Nov (Clara): never assume she has the products. Not Delivered on the order sheet -> 'once they arrive'."""
    try:
        orders = json.loads((ROOT / "tools/learning/reply_queue/posted_index.json").read_text(encoding="utf-8"))["orders"]
    except Exception:
        return o
    # her order: by Creator ID, else email. Never by Instagram username (data-ownership rule, the user 16 Nov).
    email = (c.get("email") or "").lower()
    row = next((x for x in orders if x.get("creator_id") and x.get("creator_id") == c.get("creator_id")), None) or \
        next((x for x in orders if email and (x.get("email") or "").lower() == email), None)
    if row and row.get("status") != "Delivered":
        o["product_line"] = f"Can't wait for you to try {_plain(card.get('products') or row.get('products'))} once they arrive :)"
    return o


def attach(c, o):
    f = OS / c["file"]
    r = json.loads(f.read_text(encoding="utf-8"))
    o = status_safe(c, o, r)
    r["personal_options"] = [{k: x.get(k) for k in ("line", "source_type", "source_date", "source")} for x in o.get("options", [])]
    r["personal_noted_at"] = o.get("noted_at")
    r["product_line"] = o.get("product_line", "")
    r["openers"] = OPENERS
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")


def main(args):
    cs, done = creators(), []
    for arg in args:
        h = resolve(arg, cs)
        p = HERE / "options" / f"{h}.json"
        if not h or not p.exists():
            print(f"skip {arg}: no options file or not in creators.json")
            continue
        if not cs[h].get("file"):
            print(f"skip {arg}: no card yet (creators.json 'file' is empty)")
            continue
        o = json.loads(p.read_text(encoding="utf-8"))
        attach(cs[h], o)
        done.append(f"{h} {cs[h]['first']} ({len(o.get('options', []))})")
    print("CARDS UPDATED (local only): " + ", ".join(done))


if __name__ == "__main__":
    # RETIRED 16 Nov (the user, option b): this window no longer writes card files. Options live in
    # options/<creator_id>.json + data/personalization.csv (save_csv.py); the app reads them live via creator(id).
    sys.exit("publish.py is retired: the Personalization window does not write cards. Use save_csv.py.")
    a = sys.argv[1:]
    if any(x.startswith("--") and x != "--all" for x in a):
        sys.exit("publish.py writes cards only; there is no --sheet / --dry-run any more (the sheet is publish_sheet.py's job)")
    if a == ["--all"]:
        a = [p.stem for p in (HERE / "options").glob("C*.json")]
    main(a)
