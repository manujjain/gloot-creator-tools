"""One shared library for creator data (the user 16 Nov 2026). Every fact is stored ONCE, in one file, with ONE writer;
everything is keyed by creator_id; nothing is copied between files.

Source files (data/):
  creators.csv         identity + our own decisions          writer: get_creator_id() / drafting / the user's app answers
  orders.csv           one row per creator's order record    writer: the order tool (until switched: export_sources)
  stories.csv          one row per story seen (incl. reposts) writer: the story tracker (until switched: export_sources)
  posts.csv            one row per grid post seen            writer: the post tracker (until switched: export_sources)
  personalization.csv  one row per personal-line option      writer: the personalization window (export_sources)

  get_creator_id(email, handle, name, source)  -> the ONLY way to get or create an ID (IDs never change, never deleted)
                                                  (handle ignored since 18 Nov)
  set_handle_from_saral(...)                   -> the ONLY writer of the Instagram handle (from her Saral profile LINK)
  creator(cid) / all_creators()                -> everything a card shows about her, joined LIVE (never stored)
  computed_status(c)                           -> status worked out from the facts

CLI:  python creators_lib.py C112            print creator(C112)
      python creators_lib.py --status-diff   computed status vs the stored status column (no changes)
"""
import csv
import datetime as dt
import json
import pathlib
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
CSV = DATA / "creators.csv"
FILES = {"orders": DATA / "orders.csv", "stories": DATA / "stories.csv", "posts": DATA / "posts.csv",
         "personalization": DATA / "personalization.csv"}
_LOCK = threading.Lock()


def _read(p):
    if not p.exists():
        return []
    with p.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _norm_h(h):
    return (h or "").strip().lstrip("@").lower()


def get_creator_id(email="", handle="", name="", source=""):
    """Find her by EMAIL (the user 16 Nov: lookups use creator ID or email, never the Instagram handle).
    Not found -> add her row (next C-number) and return it. No email -> returns None (caller reports it; a handle
    alone never matches or creates anyone). Never changes an existing ID.
    The user 18 Nov: `handle` is IGNORED (kept only so old callers don't break). Cards, drafts and agents guessed handles
    from email names; only Saral may set a handle, through set_handle_from_saral() with her Instagram profile LINK."""
    email, handle = (email or "").strip().lower(), ""
    if not email:
        return None
    with _LOCK:
        with CSV.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        head = rows[0]
        ie, ih, ii = head.index("email"), head.index("handle"), head.index("creator_id")
        hit = None
        if email:
            hit = next((r for r in rows[1:] if r[ie].strip().lower() == email), None)
        changed = False
        if hit:
            if email and not hit[ie].strip():
                hit[ie] = email; changed = True
            if handle and not hit[ih].strip():
                hit[ih] = handle; changed = True
            cid = hit[ii]
        else:
            cid = f"C{max(int(r[ii][1:]) for r in rows[1:]) + 1:03d}"
            rec = {k: "" for k in head}
            rec.update(creator_id=cid, name=name, handle=handle, email=email, platform="instagram", status="outreached",
                       posts_count="0", notes=f"Row added {dt.date.today()} via get_creator_id ({source or 'unknown'}).")
            rows.append([rec[k] for k in head]); changed = True
        if changed:
            tmp = CSV.with_suffix(".csv.tmp")
            with tmp.open("w", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerows(rows)
            tmp.replace(CSV)
        return cid


def fill_empty_names(names, source=""):
    """The user 25 Nov: fill EMPTY name cells only (never changes a name that is set), {creator_id: first name} from
    Saral's own profile data (intelligentFirstName / first_name). Returns the number filled."""
    names = {k: (v or "").strip() for k, v in (names or {}).items() if (v or "").strip()}
    if not names:
        return 0
    with _LOCK:
        with CSV.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        head = rows[0]
        ii, inm, ino = head.index("creator_id"), head.index("name"), head.index("notes")
        n = 0
        for r in rows[1:]:
            v = names.get(r[ii])
            if v and not r[inm].strip():
                r[inm] = v
                r[ino] = (r[ino] + " | " if r[ino].strip() else "") + f"{dt.date.today()}: name '{v}' from Saral ({source or 'saral'})"
                n += 1
        if n:
            tmp = CSV.with_suffix(".csv.tmp")
            with tmp.open("w", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerows(rows)
            tmp.replace(CSV)
        return n


def load_all():
    """All source files once, plus indexes by creator_id (fast: each creator() is then a dict lookup)."""
    d = {"creators": {r["creator_id"]: r for r in _read(CSV)}, **{k: _read(p) for k, p in FILES.items()}}
    d["by_id"] = {}
    for k in FILES:
        for r in d[k]:
            d["by_id"].setdefault(k, {}).setdefault(r.get("creator_id", ""), []).append(r)
    # latest Saral conversation per email (from the last inbox check; read-only copy)
    sar = {}
    try:
        live = json.loads((ROOT / "tools/learning/reply_queue/live_stamps.json").read_text(encoding="utf-8"))
        for tid, v in live.get("threads", {}).items():
            e = (v.get("email") or "").lower()
            last = max(x for x in (v.get("her_last"), v.get("our_last"), "") if x is not None)
            if e and (e not in sar or last > sar[e]["_last"]):
                sar[e] = {"thread_id": tid, "stage": v.get("stage") or "", "her_last": v.get("her_last") or "",
                          "our_last": v.get("our_last") or "", "tags": v.get("tags") or [], "_last": last,
                          "checked_at": live.get("checked_at", "")}
    except Exception:
        pass
    d["saral"] = sar
    return d


def creator(cid, data=None):
    """Everything a card shows about her, joined LIVE by creator_id (never stored). Card-owned things (draft text,
    checks, conversation stamp, log history) stay in the card file."""
    d = data or load_all()
    c = d["creators"].get(cid)
    if not c:
        return None
    idx = d.get("by_id") or {}
    mine = lambda k: idx.get(k, {}).get(cid, []) if idx else [r for r in d[k] if r.get("creator_id") == cid]
    stories, posts = mine("stories"), mine("posts")
    counted = [s for s in stories if s.get("decision") == "gloot" and not s.get("reshare")]   # = sheet "Story count"
    reshared = [s for s in stories if s.get("decision") == "gloot" and s.get("reshare")]       # = sheet "Reshares"
    reposts = [s for s in stories if s.get("decision") == "repost"]
    gposts = [p for p in posts if p.get("decision") == "gloot"]
    orows = [o for o in mine("orders") if o.get("order_status")]
    o = orows[-1] if orows else {}
    pers = sorted(mine("personalization"), key=lambda r: int(r.get("option") or 0))
    s = d.get("saral", {}).get((c.get("email") or "").strip().lower(), {})
    out = {"creator_id": cid, "name": c.get("name"), "handle": (c.get("handle") or "").strip().lstrip("@"),
           "handle_source": c.get("handle_source"), "handle_verified": handle_verified(c),
           "email": c.get("email"), "stored_status": c.get("status"), "notes": c.get("notes"),
           "saral_profile": c.get("saral_profile", "") or o.get("saral_profile", ""),
           "saral_profile_id": c.get("saral_profile_id", ""),
           "order": {k: o.get(k, "") for k in ("order_status", "products", "delivered_at", "last_updated", "tracking_link",
                                               "sheet_row")} if o else None,
           "stories": {"gloot": len(counted), "tagged": sum(1 for x in counted if x.get("tagged") == "True"),
                       "last": max((x.get("posted", "") for x in counted), default=""),
                       "items": [{"posted": x.get("posted"), "tagged": x.get("tagged"), "file": x.get("file")} for x in counted]},
           "story_reshares": len(reshared),
           "glootgirl_reposts": len(reposts),
           "posts": {"gloot": len(gposts), "last": max((x.get("posted", "") for x in gposts), default=""),
                     "items": [{"posted": x.get("posted"), "kind": x.get("kind"), "url": x.get("url")} for x in gposts]},
           "personal_options": [{k: r.get(k, "") for k in ("option", "line", "source_type", "source_date", "source", "noted_at")}
                                for r in pers if str(r.get("option")) != "0"],
           "no_option_reason": next((r.get("line", "") for r in pers if str(r.get("option")) == "0"), ""),
           "product_line": next((r.get("product_line", "") for r in pers if r.get("product_line")), ""),
           "saral": {k: s.get(k) for k in ("thread_id", "stage", "her_last", "our_last", "tags", "checked_at")} if s else None}
    out["product_line"] = safe_product_line(out)
    out["status"] = computed_status(out)
    return out


def _plain_products(products):
    import re as _re
    ps = [_re.sub(r"^Gloot ", "", x.strip()) for x in _re.split(r",|\+| and ", products or "") if x.strip()]
    ps = list(dict.fromkeys(ps))
    if not ps:
        return ""
    return "the " + (ps[0] if len(ps) == 1 else ", ".join(ps[:-1]) + " and " + ps[-1])


def safe_product_line(c):
    """The user 16 Nov (Clara rule): never assume she has the products. Not Delivered -> 'once they arrive'.
    Delivered -> the personalization wording if there is one, else a plain line from her order's products."""
    o = c.get("order") or {}
    prods = _plain_products(o.get("products", ""))
    if o and o.get("order_status") != "Delivered":
        return f"Can't wait for you to try {prods or 'your Gloot goodies'} once they arrive :)"
    if c.get("product_line"):
        return c["product_line"]
    return f"Hope {prods} have been a nice little addition to your days :)" if prods else ""


def all_creators(data=None):
    d = data or load_all()
    return {cid: creator(cid, d) for cid in d["creators"]}


ORDER_RANK = {"In Transit": "shipped", "Out for Delivery": "shipped", "Pending Collection": "shipped",  # 18 Nov
             "Delivered": "delivered"}
KEEP = ("declined", "dormant", "issue", "affiliate_invited", "affiliate_joined", "affiliate_active", "affiliate_declined")


def computed_status(c):
    """Facts first: The user's decisions (declined/affiliate/dormant/issue) stay; posted beats delivered beats shipped;
    follow-up counts stay on top of delivered; otherwise the stored early stage (outreached/accepted/address_received)."""
    s = c.get("stored_status") or ""
    if s in KEEP:
        return s
    if c["stories"]["gloot"] or c["posts"]["gloot"]:
        return "posted"
    ostat = ORDER_RANK.get((c.get("order") or {}).get("order_status", ""))
    if ostat == "delivered":
        return s if s.startswith("followup_") else "delivered"
    if ostat == "shipped":
        return "shipped"
    return s or "outreached"



# ---------------------------------------------------------------- downstream details (the user 16 Nov)
# creators.csv is the master. Every creator also has a row in data/orders.csv carrying what the ORDER TOOL needs to
# check her (creator_id, name, email, instagram, saral_profile_id, saral_profile). The order tool fills only its own
# columns (order_status, products, delivered_at, last_updated, tracking_link). The story checker reads delivered rows
# of orders.csv + her Instagram from creators.csv, so it needs nothing extra.
PROFILE_COLS = ["saral_profile_id", "saral_profile"]
IDENTITY = ["creator_id", "name", "email", "instagram", "saral_profile_id", "saral_profile"]
ORDER_COLS = ["creator_id", "sheet_row", "name", "saral_profile", "saral_profile_id", "instagram", "email", "products",
              "order_status", "last_updated", "delivered_at", "tracking_link"]


def _write_csv(p, cols, rows):
    tmp = p.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(p)


def fill_profiles():
    """Add/fill creators.csv saral_profile_id + saral_profile (EMPTY cells only: once set, never changed).
    Sources: orders.csv (full link) and saved Saral thread reads (profile id)."""
    with _LOCK:
        with CSV.open(encoding="utf-8", newline="") as fh:
            rd = csv.DictReader(fh)
            head, rows = list(rd.fieldnames), list(rd)
        for c in PROFILE_COLS:
            if c not in head:
                head.append(c)
        links = {o["creator_id"]: o.get("saral_profile", "") for o in _read(FILES["orders"]) if o.get("saral_profile")}
        ids = {}
        import glob as _g
        by_e = {r["email"].strip().lower(): r["creator_id"] for r in rows if r["email"].strip()}
        for f in _g.glob(str(ROOT / "tools" / "learning" / "output" / "threads" / "*.json")):
            try:
                t = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
            except Exception:
                continue
            cid = by_e.get((t.get("email") or "").lower())
            got = [x.get("profile_id") for x in t.get("threads", []) if x.get("profile_id")]
            if cid and got:
                ids[cid] = got[-1]
        n = 0
        for r in rows:
            cid = r["creator_id"]
            if not r.get("saral_profile") and links.get(cid):
                r["saral_profile"] = links[cid]; n += 1
            if not r.get("saral_profile_id"):
                v = (r.get("saral_profile") or "").rstrip("/").split("/")[-1] if r.get("saral_profile") else ids.get(cid, "")
                if v:
                    r["saral_profile_id"] = v; n += 1
        _write_csv(CSV, head, rows)
        return n


def propagate():
    """After any creators.csv change: every creator has an orders.csv row with up-to-date identity columns.
    Order-tool columns are never touched here. Never deletes rows."""
    cs = {r["creator_id"]: r for r in _read(CSV)}
    rows = _read(FILES["orders"])
    have = {r["creator_id"] for r in rows if r.get("creator_id")}
    for r in rows:
        c = cs.get(r.get("creator_id"))
        if not c:
            continue
        r["name"] = r.get("name") or c.get("name", "")
        r["email"] = c.get("email", "") or r.get("email", "")
        r["instagram"] = (c.get("handle") or "").strip().lstrip("@") or r.get("instagram", "")
        r["saral_profile_id"] = c.get("saral_profile_id", "") or r.get("saral_profile_id", "")
        r["saral_profile"] = r.get("saral_profile") or c.get("saral_profile", "")
    added = 0
    for cid, c in cs.items():
        if cid in have:
            continue
        rows.append({"creator_id": cid, "sheet_row": "", "name": c.get("name", ""), "email": c.get("email", ""),
                     "instagram": (c.get("handle") or "").strip().lstrip("@"), "saral_profile_id": c.get("saral_profile_id", ""),
                     "saral_profile": c.get("saral_profile", "")})
        added += 1
    _write_csv(FILES["orders"], ORDER_COLS, rows)
    return added, len(rows)


def correct_handle(cid, new_handle, reason):
    """The user 18 Nov: ONLY for the user's own explicit, typed correction of a handle (everything from Saral goes through
    set_handle_from_saral). Replace or clear; never touches the ID; keeps the old value in notes; marks the handle
    source "The user <date>" (counts as verified). -> (old, new) or None if the creator isn't found."""
    import re as _re
    new_handle = _re.sub(r"[^a-z0-9._]", "", (new_handle or "").strip().lstrip("@").lower())
    with _LOCK:
        with CSV.open(encoding="utf-8", newline="") as fh:
            rd = csv.DictReader(fh)
            head, rows = list(rd.fieldnames), list(rd)
        for r in rows:
            if r["creator_id"] == cid:
                old = (r.get("handle") or "").strip()
                if HANDLE_SOURCE in head:
                    r[HANDLE_SOURCE] = f"The user {dt.date.today()}"
                if old == new_handle:
                    r["notes"] = ((r.get("notes") or "") + f" | {dt.date.today()}: handle @{old} confirmed ({reason})").strip(" |")
                else:
                    r["handle"] = new_handle
                    r["notes"] = ((r.get("notes") or "") + f" | {dt.date.today()}: handle @{old or '-'} -> "
                                  f"{('@' + new_handle) if new_handle else 'cleared'} ({reason})").strip(" |")
                _write_csv(CSV, head, rows)
                return old, new_handle
    return None

# ---------------------------------------------------------------- Instagram handle: Saral is the ONLY source (the user 18 Nov)
# Agents once copied handles from email names (kathywanda3, cmsimango30). Rules now:
#  - only set_handle_from_saral() writes creators.csv `handle` (callers: the order tool / creators_sync with the order
#    sheet IG link, which the order tool reads from her Saral profile, and the Saral reader on Refresh);
#  - the handle always comes from her Instagram PROFILE LINK on Saral (ig_from_link), never from a username field;
#  - creators.csv `handle_source` (last column) says where it came from: "saral:<source> <date>" (verified),
#    "The user <date>" (his typed correction, verified), "saral-none:<source> <date>" (Saral has no Instagram link),
#    empty = not verified (old guesses). Cards show a handle only when verified.
HANDLE_SOURCE = "handle_source"
NOT_PROFILE = {"p", "reel", "reels", "stories", "explore", "tv", "accounts", "direct", ""}
QUEUE_DIR = ROOT / "tools" / "learning" / "reply_queue" / "local_app" / "queue"
HANDLE_CONFIRM = QUEUE_DIR / "handle_to_confirm.json"


def ig_from_link(url):
    """Instagram profile LINK -> handle: the first path segment after instagram.com/, without @ / query / slash,
    lowercase, only [a-z0-9._]. Not a profile link (post/reel/story/explore...) or no instagram.com in it -> ""."""
    import re as _re
    s = str(url or "").replace("\\/", "/")
    m = _re.search(r"instagram\.com/+([^\s\"'<>]*)", s, _re.I)
    if not m:
        return ""
    seg = m.group(1).split("?")[0].split("#")[0].strip("/").split("/")[0].strip().lstrip("@").lower()
    if seg in NOT_PROFILE or not _re.fullmatch(r"[a-z0-9._]{1,30}", seg):
        return ""
    return seg


def ig_urls(obj):
    """Every Instagram PROFILE link inside a Saral API response (same pattern as tools/learning/saral_profile_links.py)."""
    import re as _re
    s = json.dumps(obj, ensure_ascii=False).replace("\\/", "/")
    out = []
    for u in _re.findall(r'https?://(?:www\.|m\.)?instagram\.com/[^"\s\\<>]*', s, _re.I):
        if ig_from_link(u) and u not in out:
            out.append(u)
    return out


def handle_verified(row):
    """True = handle came from Saral (or the user typed it); False = not verified; None = column not set up yet."""
    if row is None or HANDLE_SOURCE not in row:
        return None
    s = (row.get(HANDLE_SOURCE) or "").strip()
    return s.startswith("saral:") or s.startswith("The user")


def set_handle_from_saral(email="", creator_id="", instagram_url="", source="", all_urls=None, dry=False):
    """The ONLY writer of creators.csv `handle`. instagram_url = the Instagram link from her Saral profile
    ("" / None = Saral has no Instagram link). -> result dict (see set_handles_from_saral)."""
    return set_handles_from_saral([{"email": email, "creator_id": creator_id, "instagram_url": instagram_url,
                                    "source": source, "all_urls": all_urls}], dry=dry)[0]


def set_handles_from_saral(items, dry=False):
    """Batch form (one read + one write). item: {creator_id or email, instagram_url, source, all_urls (optional)}.
    - empty handle -> set from the link, marked saral:<source>
    - same handle -> marked verified (if it wasn't)
    - different, ours NOT verified -> Saral replaces it; old value kept in notes
    - different, ours verified -> NOT changed: goes to the user (handle_to_confirm.json + a request for Claude)
    - Saral has no link -> unverified guess cleared (kept in notes), source saral-none; a verified one -> to confirm
    Before the handle_source column exists (backfill not applied): only fills EMPTY handles, the rest is reported.
    Never changes creator_id. dry=True: nothing written, results only."""
    today = str(dt.date.today())
    out, confirm = [], []
    with _LOCK:
        with CSV.open(encoding="utf-8", newline="") as fh:
            rd = csv.DictReader(fh)
            head, rows = list(rd.fieldnames), list(rd)
        has_col = HANDLE_SOURCE in head
        by_id = {r["creator_id"]: r for r in rows}
        by_e = {}
        for r in rows:
            if (r.get("email") or "").strip():
                by_e.setdefault(r["email"].strip().lower(), r)
        changed = False
        for it in items:
            src = (it.get("source") or "unknown").strip().replace(" ", "-")
            r = by_id.get((it.get("creator_id") or "").strip()) or by_e.get((it.get("email") or "").strip().lower())
            res = {"creator_id": (r or {}).get("creator_id", it.get("creator_id") or ""), "email": it.get("email") or (r or {}).get("email", ""),
                   "source": src, "old": (r or {}).get("handle", "").strip().lstrip("@").lower() if r else "", "new": None}
            out.append(res)
            if not r:
                res["result"] = "no creator row"
                continue
            url = (it.get("instagram_url") or "").strip()
            new = ig_from_link(url) if url else ""
            alls = {ig_from_link(u) for u in (it.get("all_urls") or []) if ig_from_link(u)}
            old, ver = res["old"], handle_verified(r)

            def note(text):
                r["notes"] = ((r.get("notes") or "") + f" | {today}: {text} (set_handle_from_saral)").strip(" |")

            def ask(why, saral):
                res["result"] = "to confirm"
                res["why"] = why
                confirm.append({"creator_id": r["creator_id"], "name": r.get("name", ""), "email": r.get("email", ""),
                                "ours": old, "ours_source": r.get(HANDLE_SOURCE, "") if has_col else "(not tracked yet)",
                                "saral": saral, "saral_link": url, "source": src, "why": why, "at": today})
            if url and not new:
                res["result"] = "link is not an Instagram profile link (nothing changed)"
                continue
            if len(alls) > 1:
                ask(f"her Saral profile has {len(alls)} Instagram links: " + ", ".join(sorted(alls)), ", ".join(sorted(alls)))
                continue
            res["new"] = new
            if not has_col:                                  # before the backfill: fill empty only, report the rest
                if new and not old:
                    r["handle"] = new; note(f"handle @{new} set from Saral link ({src})"); changed = True
                    res["result"] = "set (empty before)"
                elif new and old != new:
                    ask("Saral link differs from our handle", new)
                else:
                    res["result"] = "unchanged"
                continue
            if not new:                                      # Saral has no Instagram link
                if ver and old:
                    ask("Saral shows no Instagram link, ours is verified", "")
                    continue
                if old:
                    r["handle"] = ""; note(f"handle was @{old} (unverified), cleared: no Instagram link on Saral ({src})")
                    res["result"] = "cleared (no link on Saral)"
                else:
                    if not (r.get(HANDLE_SOURCE) or "").startswith("saral-none"):
                        note(f"no Instagram link on Saral ({src})")
                    res["result"] = "no link on Saral"
                r[HANDLE_SOURCE] = f"saral-none:{src} {today}"; changed = True
                continue
            if old == new:
                if not ver:
                    r[HANDLE_SOURCE] = f"saral:{src} {today}"; changed = True
                    res["result"] = "verified (same handle)"
                else:
                    res["result"] = "unchanged (already verified)"
            elif not old:
                r["handle"] = new; r[HANDLE_SOURCE] = f"saral:{src} {today}"; changed = True
                note(f"handle @{new} set from Saral link ({src})")
                res["result"] = "set (empty before)"
            elif not ver:
                r["handle"] = new; r[HANDLE_SOURCE] = f"saral:{src} {today}"; changed = True
                note(f"handle was @{old} (unverified), set from Saral link on {today} ({src})")
                res["result"] = "replaced (old not verified)"
            else:
                ask("Saral link differs from our verified handle", new)
        if changed and not dry:
            _write_csv(CSV, head, rows)
    if confirm and not dry:
        _handle_confirm_add(confirm)
    return out


def _handle_confirm_add(items):
    """Conflicts for the user: kept in queue/handle_to_confirm.json; each NEW one also goes to Claude's request queue
    (the main chat asks the user). Nothing in creators.csv changes until he decides."""
    try:
        cur = json.loads(HANDLE_CONFIRM.read_text(encoding="utf-8"))
    except Exception:
        cur = {"items": []}
    have = {(x.get("creator_id"), x.get("saral")) for x in cur.get("items", [])}
    new = [x for x in items if (x["creator_id"], x["saral"]) not in have]
    if not new:
        return
    cur.setdefault("items", []).extend(new)
    HANDLE_CONFIRM.parent.mkdir(parents=True, exist_ok=True)
    HANDLE_CONFIRM.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
    ist = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%dT%H:%M:%S+05:30")
    with (QUEUE_DIR / "requests.jsonl").open("a", encoding="utf-8") as fh:
        for x in new:
            fh.write(json.dumps({"action": "handle_to_confirm", "id": x["creator_id"], "who": x["name"], "email": x["email"],
                                 "text": f"Instagram handle to confirm for {x['creator_id']} {x['name']}: ours @{x['ours'] or '-'} "
                                         f"({x['ours_source'] or 'not verified'}), Saral {('@' + x['saral']) if x['saral'] else 'no link'} "
                                         f"({x['source']}): {x['why']}. Ask the user; fix only with creators_lib.correct_handle on his word.",
                                 "at": ist}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--propagate"]:
        n = fill_profiles()
        added, total = propagate()
        print(f"PROPAGATE profiles filled {n} | orders.csv rows added {added} | total {total}")
    elif a == ["--status-diff"]:
        d = load_all()
        diff = []
        for cid in d["creators"]:
            c = creator(cid, d)
            cs = computed_status(c)
            if cs != c["stored_status"]:
                diff.append((cid, c["name"], c["handle"], c["stored_status"], cs))
        print(f"STATUS_DIFF {len(diff)} of {len(d['creators'])} creators differ (stored -> computed)")
        for x in diff:
            print(f"  {x[0]} {x[1] or '?'} @{x[2] or '?'}: {x[3]} -> {x[4]}")
    elif a:
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(creator(a[0]), ensure_ascii=False, indent=1))
