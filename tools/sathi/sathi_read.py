"""'Check for active affiliates' - Sathi part (the user 18 Nov). READ-ONLY on Sathi (only sathi_api.get, GET allow-list).

1. Read the ambassador list (all pages) and keep the SARAL affiliates campaign only.
2. Status "active" = activated, "new"/other = not activated.
3. For each ACTIVE ambassador: take `email` (the Overview "Email"; NEVER paypal_email = payment email) and
   invite_accepted_at from the list itself (29 Nov); her profile (GET /affiliates/<id>) is read only if the list
   has no email for her.
4. Match the email to data/creators.csv -> creator_id (email only; never name / Instagram).
Writes ONLY: data/sathi_affiliates.csv (this tool is its only writer; one row per ambassador, updated in place by
Sathi id, never deleted) and tools/sathi/output/active_<date>.json. Never Sathi, never Saral, never the online sheet.

  python tools/sathi/sathi_read.py          dry run: prints, writes nothing
  python tools/sathi/sathi_read.py --apply  writes the two local files
"""
import csv
import datetime as dt
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import sathi_api as sa

OUT_CSV = ROOT / "data" / "sathi_affiliates.csv"
COLS = ["creator_id", "name", "email", "sathi_status", "sathi_id", "invite_accepted_at", "checked_at", "note"]
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def all_ambassadors():
    out, after, seen = [], None, set()
    for _ in range(100):                                  # hard stop: 100 pages
        d = sa.get("/affiliates" + (f"?after={after}" if after else ""))["data"]
        for e in d["edges"]:
            n = e["node"]
            if n["id"] not in seen:
                seen.add(n["id"]); out.append(n)
        if not d["pageInfo"]["hasNextPage"]:
            return out
        after = d["pageInfo"]["endCursor"]
    raise sa.Blocked("more than 100 pages: stopped")


def main(apply):
    now = dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    by_email = {}
    with (ROOT / "data" / "creators.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["email"].strip():
                by_email[r["email"].strip().lower()] = r
    amb = [n for n in all_ambassadors() if n.get("campaign_id") == sa.CAMPAIGN_ID]
    rows, report = [], {"active_matched": [], "active_not_in_list": [], "active_no_email": [], "not_active": []}
    for n in amb:
        name = f"{n.get('first_name') or ''} {n.get('last_name') or ''}".strip()
        st = (n.get("status") or "").strip().lower()
        if st != "active":
            le = (n.get("email") or "").strip().lower()          # list's Email (not paypal_email); profile not opened
            c = by_email.get(le)
            rows.append({"creator_id": c["creator_id"] if c else "", "name": name, "email": le, "sathi_status": st or "?",
                         "sathi_id": n["id"], "invite_accepted_at": "", "checked_at": now,
                         "note": "not active: profile not opened" + ("" if c else "; email not in creators.csv")})
            report["not_active"].append(name)
            continue
        # The user 29 Nov: the LIST already carries the Overview "Email" (separate from paypal_email) and
        # invite_accepted_at - checked: list email == profile email for all 112 actives. So the profile is opened
        # ONLY when the list has no email for her (was: every active profile, ~1.2 s each = ~2.5 min per refresh).
        p = n
        if not (n.get("email") or "").strip():
            pd = sa.get(f"/affiliates/{n['id']}").get("data") or {}
            edges = pd.get("edges") or []
            p = edges[0]["node"] if edges else pd              # the profile comes back as one edge
            if p.get("id") and p["id"] != n["id"]:
                raise sa.Blocked(f"profile {n['id']} returned a different ambassador: stopped")
        email = (p.get("email") or "").strip().lower()          # Overview "Email", never paypal_email
        c = by_email.get(email)
        rows.append({"creator_id": c["creator_id"] if c else "", "name": name, "email": email, "sathi_status": "active",
                     "sathi_id": n["id"], "invite_accepted_at": (p.get("invite_accepted_at") or "")[:10],
                     "checked_at": now, "note": "" if c else ("no email on profile" if not email else "email not in creators.csv")})
        key = "active_matched" if c else ("active_no_email" if not email else "active_not_in_list")
        report[key].append({"creator_id": c["creator_id"] if c else "", "name": name, "email": email,
                            "our_status": c["status"] if c else ""})
    print(f"SATHI READ {now} | campaign SARAL affiliates: {len(amb)} ambassadors | active {sum(1 for r in rows if r['sathi_status']=='active')}"
          f" | matched {len(report['active_matched'])} | not in our list {len(report['active_not_in_list'])}"
          f" | no email {len(report['active_no_email'])} | not active {len(report['not_active'])}")
    for x in report["active_matched"]:
        print(f"  ACTIVE {x['creator_id']} {x['name']} | our status {x['our_status']}")
    for x in report["active_not_in_list"] + report["active_no_email"]:
        print(f"  ACTIVE, NOT MATCHED: {x['name']} {x['email'] or '(no email)'}")
    if not apply:
        print("DRY RUN: nothing written")
        return
    old = {}
    if OUT_CSV.exists():
        with OUT_CSV.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                old[r["sathi_id"]] = r
    for r in rows:                                          # update in place by Sathi id; never delete old rows
        if not r["creator_id"] and old.get(r["sathi_id"], {}).get("creator_id"):
            r["creator_id"], r["email"] = old[r["sathi_id"]]["creator_id"], r["email"] or old[r["sathi_id"]]["email"]
        old[r["sathi_id"]] = r
    with OUT_CSV.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS); w.writeheader(); w.writerows(old.values())
    (HERE / "output").mkdir(exist_ok=True)
    (HERE / "output" / f"active_{now[:10]}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"WRITTEN {OUT_CSV} ({len(old)} rows)")


if __name__ == "__main__":
    main("--apply" in sys.argv)
