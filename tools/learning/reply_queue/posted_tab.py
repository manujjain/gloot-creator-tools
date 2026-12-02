"""Add the "Posted creators" tab (ambassador-invite drafts) to the Gigi Reply Queue page.

Usage:  python posted_tab.py <in.html> <out.html>
Reads tools/order_status/invites/*.json (one per creator who posted; written by the communication agent).
Idempotent: anything between the POSTED-TAB markers is replaced on every run.
Prints the story_proof/... files the page links to (they must be published with the page,
copied from the stories artifact).
"""
import html
import json
import pathlib
import re
import sys
import datetime as dt
from urllib.parse import quote

ROOT = pathlib.Path(__file__).resolve().parents[3]
INV = ROOT / "tools" / "order_status" / "invites"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
e = html.escape
M = ("<!--POSTED-TAB:", "-->")


def fmt(p):
    d = dt.datetime.fromisoformat(p.replace("Z", "+00:00")).astimezone(IST)
    return d.strftime("%d %b")


def strip(s, name):
    return re.sub(rf"\n?<!--POSTED-TAB:{name}-->.*?<!--/POSTED-TAB:{name}-->\n?", "", s, flags=re.S)


def block(name, body):
    return f"<!--POSTED-TAB:{name}-->{body}<!--/POSTED-TAB:{name}-->"


FU = ROOT / "tools" / "order_status" / "followups"   # delivered 4+ days, no post yet -> follow-up drafts
TR = ROOT / "tools" / "order_status" / "to_review"        # Saral tag "To review": The user decides first
CR = ROOT / "tools" / "order_status" / "conv_replies"     # in conversation / reached out, she wrote last -> reply drafts
RR = ROOT / "tools" / "order_status" / "recent_replies"   # delivered < 4 days, she wrote last -> reply drafts


# Starting lines the user can swap in on Onboarded cards (follow-ups + "she wrote" replies). First one = default pick.
# The user 18 Nov: no "hope" about the products any more (style rule R-14).
OPENERS = [
    "Hope you are having a lovely week!",
    "Hope you're having a lovely week so far!",
    "Hope you're well!",
    "Hope your week is off to a lovely start!",
    "Hope you're having a good week!",
]


# Posted creators (ambassador invites): swappable first sentence
# "Change products" picker for In conversation / Reached out cards (the user 16 Nov: ported from the old Reply queue cards;
# same product list as build_queue.CATALOG, descriptor added only to products she wasn't offered before).
PROD_CAT = {"Protein Water+ Burn": "", "Protein Water": "", "Snooze Gummies": "for your nightly wind-down", "Beauty Gummies": "",
            "Loaded Water Hydrate": "sachets", "Loaded Water Creatine": "sachets", "Loaded Water Collagen": "sachets",
            "Loaded Water Energy": "sachets",
            "Sparkling Energy": "", "Flat Tummy Tea": "", "Flat Tummy Toner": "", "Flat Tummy Fibre": "",
            "30 Day Flat Tummy Transformation": ""}


def prod_picker(r, cid=""):
    """Change products (+ Flat Tummy / weight-loss choice) for one card; only when a draft names a Gloot product."""
    texts = " ".join(r.get(k) or "" for k in ("body", "body_b", "body_c"))
    names = sorted(PROD_CAT, key=len, reverse=True)
    found, t = [], texts
    for n in names:
        if n in t:
            found.append(n)
            t = t.replace(n, " ")
    if not found:
        return ""
    chips = "".join(f'<label class="pchip"><input type="checkbox" value="{e(n, quote=True)}"{" checked" if n in found else ""}> {e(n)}</label>'
                    for n in PROD_CAT)
    nm = "pm-" + re.sub(r"[^a-zA-Z0-9_-]", "_", cid or r.get("handle") or "")
    return (f'<details class="picker ppick"><summary>Change products</summary><div class="pchips">{chips}</div>'
            f'<div class="pmode"><label><input type="radio" name="{nm}" value="all" checked> Name every product</label>'
            f'<label><input type="radio" name="{nm}" value="main"> Main product + extra goodies</label>'
            '<label class="pmain">Main: <select class="pmainsel"></select></label></div>'
            '<div class="poffer"><label><input type="checkbox" class="pofr"> Offer Flat Tummy choice instead (14 Day KickStart / #1 Weight Loss Bundle / her own pick)</label>'
            '<label><input type="checkbox" class="pofl" checked> Add links</label></div>'
            '<div class="prow"><button type="button" class="papply pgo">Rewrite email</button><button type="button" class="preset pundo">Undo</button>'
            '<span class="pstat" role="status"></span></div></details>\n')


INV_OPEN = "Thank you so much for sharing Gloot!"
# Invite line picker (the user 16 Nov): swaps only this exact sentence on Posted cards
INV_SENT = "We'd love for you to join our ambassador programme!"
INV_SENTS = ["Because you clearly love it, I'd like to invite you to our ambassador programme!",
             "Because you clearly love it, I'd like to invite you to our ambassador programme, as a thank you from us.",
             "We'd love to invite you to our ambassador programme!",
             "I'd like to invite you to our ambassador programme!"]   # the user 19 Nov
INV_OPENERS = [
    "Thank you so much for all the Gloot love!",
    "Thank you so much for sharing Gloot with your followers!",
    "We loved seeing you share Gloot!",
    "Thank you so much for the lovely Gloot shoutout!",
]


def split_opener(txt):
    """(before, opener sentence, after, insert). The user 18 Nov: only the FIRST sentence of the paragraph after "Hi <name>,"
    is swappable, and only if it starts with "Hope you" / "I hope you". Otherwise the opener is empty and insert=True:
    the page puts the picked line at the start of that paragraph (plus a space), nothing removed.
    before + opener + after is always the draft exactly."""
    paras = txt.split("\n\n")
    if len(paras) < 2:
        return txt, "", "", False
    p = paras[1]
    sents = list(re.finditer(r".+?(?:[.!?](?:\s*:\))?|:\))(?=\s|$)|.+$", p, flags=re.S))
    pick = sents[0] if sents else None
    if not pick or not re.match(r"\s*(?:i\s+)?hope you", pick.group(0), flags=re.I):
        lead = len(p) - len(p.lstrip())
        return (paras[0] + "\n\n" + p[:lead], "", p[lead:] + ("\n\n" + "\n\n".join(paras[2:]) if len(paras) > 2 else ""), True)
    s, t = pick.start(), pick.end()
    lead = len(p[s:t]) - len(p[s:t].lstrip())
    s += lead
    before = paras[0] + "\n\n" + p[:s]
    after = p[t:] + ("\n\n" + "\n\n".join(paras[2:]) if len(paras) > 2 else "")
    return before, p[s:t], after, False


_ORD = {}


INDEX = pathlib.Path(__file__).resolve().parent / "posted_index.json"


def _orders():
    """creator ID / email -> order row and posting counts, from the LOCAL copy of the order sheet (posted_index.json,
    refreshed only by the "Check posted" button). Never reads the sheet itself. Creators are found by creator ID, else
    by email, NEVER by Instagram handle (knowledge/rules/data-ownership.md rule 1.0)."""
    if not _ORD:
        _ORD.update(i={}, e={}, c=None, read="")
        try:
            idx = json.loads(INDEX.read_text(encoding="utf-8"))
            _ORD["read"] = str(idx.get("read_at") or "")
            if isinstance(idx.get("by_id"), dict):                 # posting counts per creator ID
                _ORD["c"] = idx["by_id"]
            for o in idx.get("orders") or []:
                if (o.get("creator_id") or "").strip():
                    _ORD["i"].setdefault(o["creator_id"].strip(), o)
                if (o.get("email") or "").strip():
                    _ORD["e"].setdefault(o["email"].strip().lower(), o)
        except Exception:
            pass
    return _ORD


_LIB = {}


def _lib():
    """The ONE source of facts about a creator (the user 16 Nov): tools/registry/creators_lib.py, a live join of
    data/creators.csv + data/orders.csv / stories.csv / posts.csv / personalization.csv. Read once per page build.
    If it can't be loaded, the page falls back to the Check posted copy (posted_index.json) and says so on stderr."""
    if "all" not in _LIB:
        _LIB.update(all={}, by_email={}, ok=False)
        try:
            sys.path.insert(0, str(ROOT / "tools" / "registry"))
            import creators_lib as cl
            _LIB["all"] = cl.all_creators(cl.load_all())
            for cid, c in _LIB["all"].items():
                if (c.get("email") or "").strip():
                    _LIB["by_email"].setdefault(c["email"].strip().lower(), cid)
            _LIB["ok"] = bool(_LIB["all"])
        except Exception as ex:
            print(f"creators_lib not loaded ({ex}): labels fall back to posted_index.json", file=sys.stderr)
    return _LIB


def _creator(r):
    """creator(id) for a card: by the card's creator_id; a card without one is found by its email. Never by handle.
    A creator_id that the library doesn't know -> None (reported as missing, not guessed)."""
    lib = _lib()
    cid = (r.get("creator_id") or "").strip()
    if not cid:
        cid = lib["by_email"].get((r.get("email") or "").strip().lower(), "")
    return lib["all"].get(cid) if cid else None


def _find(r):
    """-> (creator_id or "", her order row or None) for a card: by the card's creator_id, else by its email."""
    if _lib()["ok"]:
        c = _creator(r)
        o = (c or {}).get("order")
        return ((c or {}).get("creator_id") or ""), ({"creator_id": c["creator_id"], "status": o.get("order_status", ""), "delivered_at": o.get("delivered_at", ""),
                                                      "products": o.get("products", ""), "tracking_link": o.get("tracking_link", "")} if o else None)
    od = _orders()
    cid = (r.get("creator_id") or "").strip()
    o = od["i"].get(cid) if cid else None
    if o is None:
        o = od["e"].get((r.get("email") or "").strip().lower())
        if o is not None and cid and (o.get("creator_id") or cid) != cid:
            o = None                                               # that email's order belongs to another creator ID
    return cid or ((o or {}).get("creator_id") or "").strip(), o


SITE_URL = "https://glootnu.pages.dev/"
SITE_PUB = ROOT / "stories-site" / "public"
REPORTS = ROOT / "reports"


def _site_link(path):
    """Public glootnu.pages.dev link for a saved file under reports/ (only if the stories site build has it)."""
    try:
        rel = pathlib.Path(path).resolve().relative_to(REPORTS.resolve()).as_posix()
    except (ValueError, OSError):
        return ""
    return SITE_URL + "/".join(map(quote, rel.split("/"))) if (SITE_PUB / rel).exists() else ""


def _post_file(code):
    """Saved feed-post file on the stories site for an Instagram post code (video first, else screenshot)."""
    for ext in ("mp4", "png", "jpg"):
        hits = sorted((SITE_PUB / "story_proof").rglob(f"*_{code}_post.{ext}")) if code else []
        if hits:
            return SITE_URL + "/".join(map(quote, hits[0].relative_to(SITE_PUB).as_posix().split("/")))
    return ""


def site_posts(r):
    """The user 16 Nov: her counted Gloot stories and feed posts, linked to OUR saved copies on glootnu.pages.dev (not IG)."""
    c = _creator(r) if _lib()["ok"] else None
    if not c:
        return []
    out = []
    for it in sorted((c.get("stories") or {}).get("items") or [], key=lambda x: x.get("posted") or ""):
        u, lab = _site_link(it.get("file") or ""), "Story" + ("" if str(it.get("tagged")) == "True" else " (not tagged)") + " · " + fmt(it.get("posted") or "")
        out.append(f'<a href="{e(u, quote=True)}" target="_blank" rel="noopener">{e(lab)} ↗</a>' if u else f'<span title="not on glootnu.pages.dev yet">{e(lab)} (not on site)</span>')
    for it in sorted((c.get("posts") or {}).get("items") or [], key=lambda x: x.get("posted") or ""):
        m = re.search(r"/(?:p|reel|tv)/([^/?#]+)", it.get("url") or "")
        u, lab = _post_file(m.group(1) if m else ""), "Feed post · " + fmt(it.get("posted") or "")
        out.append(f'<a href="{e(u, quote=True)}" target="_blank" rel="noopener">{e(lab)} ↗</a>' if u else f'<span title="not on glootnu.pages.dev yet">{e(lab)} (not on site)</span>')
    return out


_THR = {}


def threads_html(r):
    """The user 16 Nov: a creator with 2+ Saral threads gets a yellow strip listing every thread (latest first) so he knows
    which one to reply in. From live_stamps.json (written by Refresh); matched by email, never by handle."""
    if "by" not in _THR:
        _THR["by"] = {}
        try:
            d = json.loads((pathlib.Path(__file__).resolve().parent / "live_stamps.json").read_text(encoding="utf-8"))
            for tid, v in (d.get("threads") or {}).items():
                em = (v.get("email") or "").strip().lower()
                if em:
                    _THR["by"].setdefault(em, []).append((tid, v))
        except Exception:
            pass
    em = (r.get("email") or "").strip().lower()
    if not em:
        c = _creator(r) if _lib()["ok"] else None
        em = ((c or {}).get("email") or "").strip().lower()
    th = _THR["by"].get(em) or []
    if len(th) < 2:
        return ""
    def last(v):
        return max(v.get("her_last") or "", v.get("our_last") or "")
    th = sorted(th, key=lambda x: last(x[1]), reverse=True)
    rows = []
    for i, (tid, v) in enumerate(th):
        who = "her" if (v.get("her_last") or "") >= (v.get("our_last") or "") else "us"
        when = _day(last(v)) or "?"
        snip = html.unescape(v.get("snippet") or "").strip()[:70]
        rows.append(f'<li><a href="https://app.getsaral.com/dashboard/inbox?threadId={e(tid, quote=True)}" target="_blank" rel="noopener">'
                    f'Thread {i + 1}{" · latest" if i == 0 else ""} ↗</a> <span class="thw">last: {e(who)}, {e(when)}</span>'
                    + (f' <span class="ths">"{e(snip)}…"</span>' if snip else "") + '</li>')
    return f'<div class="multithr"><span class="lbl">{len(th)} threads with her · check which one to reply in</span><ul>{"".join(rows)}</ul></div>\n'


def ig(r):
    """Instagram handle to SHOW on a card (the user 16 Nov): from data/creators.csv (single source of truth, fixed from Saral
    profile links), found by creator_id/email; the card's own stored handle only if the creator has none. The card's
    handle is still used for its id (ids never change).
    The user 18 Nov: only a Saral-verified handle (creators.csv handle_source) is shown; otherwise "" and the card says
    "Instagram not verified" (no guessed link). Before the handle_source column exists: the old behaviour."""
    c = _creator(r) if _lib()["ok"] else None
    if "tracked" not in _LIB:
        _LIB["tracked"] = any(x.get("handle_verified") is not None for x in _lib()["all"].values())
    if _LIB["tracked"]:
        return (c.get("handle") or "").strip().lstrip("@") if c and c.get("handle_verified") else ""
    return ((c or {}).get("instagram") or (c or {}).get("handle") or r.get("handle") or "").strip().lstrip("@")


IG_NOT_VERIFIED = "Instagram not verified"


def ig_head(r):
    """Card header: '@handle' when verified, else 'Instagram not verified'."""
    h = ig(r)
    return f"@{e(h)}" if h else f'<span class="igunv" title="No Saral-verified Instagram link yet">{IG_NOT_VERIFIED}</span>'


def ig_link(r):
    """Card link row: Instagram link when verified, else plain 'Instagram not verified' text (no guessed link)."""
    h = ig(r)
    return (f'<a href="https://www.instagram.com/{e(h)}/" target="_blank" rel="noopener">Instagram ↗</a>' if h
            else f'<span class="igunv" title="No Saral-verified Instagram link yet">{IG_NOT_VERIFIED}</span>')


def id_attrs(r):
    """data-cid / data-email on a card (the "Write personalization" button sends them). The card's own creator_id, else
    the library's by email; never a handle. No ID -> no data-cid (the page then shows no button)."""
    cid = (r.get("creator_id") or "").strip() or _find(r)[0]
    # Saral profile id (from data/creators.csv): the Gloot Saral helper extension fills code + dashboard link by it
    spid = ((_lib()["all"].get(cid) or {}).get("saral_profile_id") or "").strip() if cid and _lib()["ok"] else ""
    return ((f' data-cid="{e(cid, quote=True)}"' if cid else "") + f' data-email="{e((r.get("email") or "").strip(), quote=True)}"'
            + (f' data-spid="{e(spid, quote=True)}"' if spid else "") + _kid_attr(r, cid))


# ---- v2 store (the user 17 Nov): ONE card per creator. data/v2 is rebuilt by tools/registry/v2/import_cards.py at the start
# of every build (main). Only the store's CURRENT draft of a creator is shown; her earlier open card files stay on disk,
# untouched, and are just not rendered. Each card gets data-kid="K###" (its permanent v2 card id). Ids are unchanged.
V2 = ROOT / "data" / "v2"
_V2 = {"hide": set(), "kid": {}}


def v2_import():
    """Refresh data/v2 from the current files. A failure never blocks the page: it is logged to stderr and the page is
    built from the card files as before."""
    import subprocess
    try:
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "registry" / "v2" / "import_cards.py")], capture_output=True, text=True,
                           encoding="utf-8", timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            print("v2 import FAILED (page built from card files):", ((r.stdout or "") + (r.stderr or ""))[-600:], file=sys.stderr)
    except Exception as ex:
        print("v2 import FAILED (page built from card files):", ex, file=sys.stderr)
    hide, kid = set(), {}
    try:
        for f in (V2 / "cards").glob("K*.json"):
            k = json.loads(f.read_text(encoding="utf-8"))
            for d in k.get("earlier_open_drafts") or []:
                if d.get("source"):
                    hide.add(d["source"])
            for d in [k.get("draft")] + list(k.get("earlier_open_drafts") or []):
                if d and d.get("source"):
                    kid[d["source"]] = k.get("card_id")
    except Exception as ex:
        print("v2 store not read (all open card files shown):", ex, file=sys.stderr)
        hide = set()
    _V2["hide"], _V2["kid"] = hide, kid


def _v2_keep(f, r):
    """False for an open card file that the v2 store keeps as an 'earlier open draft' (not shown). Tags the record with its K id."""
    src = f"{f.parent.name}/{f.name}"
    if src in _V2["hide"]:
        return False
    if _V2["kid"].get(src):
        r["_kid"] = _V2["kid"][src]
    return True


def _kid_attr(r, cid):
    k = r.get("_kid") or ""
    if not k and re.fullmatch(r"C\d{3,}", cid or ""):
        k = "K" + cid[1:]                      # same rule as the importer: K + creator number
    return f' data-kid="{e(k, quote=True)}"' if k else ""


def order_html(r):
    """'Order' line of follow-up / reply cards: the REAL status from the order sheet copy (the user 16 Nov: "on what basis
    did it show Delivered?"). Anything that isn't Delivered is amber: a reply must not assume she has the products."""
    od = _orders()
    _, o = _find(r)
    prods = (o or {}).get("products") or r.get("products") or ""
    tail = (" · " + e(prods)) if prods else ""
    asof = f' <span class="ordasof">order sheet as of {e(_day(od["read"]))} {e(od["read"][11:16])}</span>' if od["read"] else ""
    if not od["read"]:          # no local sheet copy at all: say what the card says, and that it is unverified
        val = f'<span class="ordwarn">Not verified (no order sheet copy)</span>' + (f' · card says: {e(r["delivered"])}' if r.get("delivered") else "")
    elif not o:
        val = '<span class="ordwarn">Not on the order sheet</span>'
    elif (o.get("status") or "").strip().lower() == "delivered":
        when = (o.get("delivered_at") or "").strip()
        days = ""
        try:
            now = dt.datetime.now(dt.timezone(dt.timedelta(hours=2)))
            d = dt.datetime.strptime(when, "%d %b, %I:%M%p").replace(year=now.year, tzinfo=now.tzinfo)
            if d > now + dt.timedelta(days=1):
                d = d.replace(year=now.year - 1)
            n = (now - d).days
            days = " · today" if n == 0 else f" · {n} day{'s' if n != 1 else ''} ago"
        except ValueError:
            pass
        val = "Delivered" + (f" {e(when)}" if when else " (no date on the sheet)") + days
    else:
        val = f'<span class="ordwarn">Not delivered yet: {e((o.get("status") or "no status").strip())}</span>'
    link = (o or {}).get("tracking_link") or ""
    track = f' · <a href="{e(link, quote=True)}" target="_blank" rel="noopener">track ↗</a>' if link.lower().startswith(("http://", "https://")) else ""
    return f'<p class="last"><span class="lbl">Order</span>{val}{track}{tail}{asof}</p>\n'


# ---- Status chips (the user 16 Nov, hard rule): every status label is computed from data at render time, never from
# the card type. Sources: the local order-sheet copy (posted_index.json: orders + posting counts, refreshed only by
# "Check posted") and the card's last Saral check (r["live"]). Missing data is shown as missing, never assumed.
def order_state(r):
    """-> ("nocopy",) | ("missing",) | ("delivered", when, days or None) | ("pending", status)"""
    od = _orders()
    if not od["read"]:
        return ("nocopy",)
    _, o = _find(r)
    if not o:
        return ("missing",)
    if (o.get("status") or "").strip().lower() != "delivered":
        return ("pending", (o.get("status") or "no status").strip())
    when, days = (o.get("delivered_at") or "").strip(), None
    try:
        now = dt.datetime.now(dt.timezone(dt.timedelta(hours=2)))
        d = dt.datetime.strptime(when, "%d %b, %I:%M%p").replace(year=now.year, tzinfo=now.tzinfo)
        if d > now + dt.timedelta(days=1):
            d = d.replace(year=now.year - 1)
        days = (now - d).days
    except ValueError:
        pass
    return ("delivered", when, days)


def post_state(r):
    """-> ("nocopy",) | ("absent",) | ("none",) | ("posted", stories, posts)   (counted Gloot stories / posts on the sheet)
    "nocopy" also covers: the local copy has no counts per creator ID yet (press Check posted), or the card has no
    creator ID and no known email, so nothing can be tied to her (never guessed from the handle)."""
    od = _orders()
    if _lib()["ok"]:
        if not od["read"]:
            return ("nocopy",)
        c = _creator(r)
        if c is None:
            return ("nocopy",)
        if not c.get("order"):                  # she has no order row, so no row in the posting tabs either
            return ("absent",)
        s, p = int((c.get("stories") or {}).get("gloot") or 0), int((c.get("posts") or {}).get("gloot") or 0)
        return ("posted", s, p) if s + p > 0 else ("none",)
    if not od["read"] or od["c"] is None:
        return ("nocopy",)
    cid, _ = _find(r)
    if not cid:
        return ("nocopy",)
    c = od["c"].get(cid)
    if c is None:
        return ("absent",)
    try:
        s, p = int(c.get("stories") or 0), int(c.get("posts") or 0)
    except (TypeError, ValueError):
        s = p = 0
    return ("posted", s, p) if s + p > 0 else ("none",)


def reply_state(r):
    """From the card's last Saral check. -> ("unknown",) | ("owed", her_last) | ("replied", our_last)"""
    lv = r.get("live") or {}
    her, our = lv.get("her_last"), lv.get("our_last")
    if her and (not our or her > our):
        return ("owed", her)
    if our:
        return ("replied", our)
    return ("unknown",)


def _counts(s, p):
    return f"{s} stor{'y' if s == 1 else 'ies'}, {p} post{'' if p == 1 else 's'}"


def _asof():
    rd = _orders()["read"]
    return f"order sheet copy as of {_day(rd)} {rd[11:16]} (updated by Check posted)" if rd else "no order sheet copy yet (press Check posted)"


def _chip(cls, text, title=""):
    return f'<span class="chip {cls}"' + (f' title="{e(title, quote=True)}"' if title else "") + f'>{e(text)}</span>'


def reply_chip(r):
    """Reply / conversation cards. -> (chip html, sub-stage label)"""
    st = reply_state(r)
    chk = (r.get("live") or {}).get("checked_at")
    note = f"from the last Saral check, {_nice(chk)}" if chk else ""
    if st[0] == "owed":
        return _chip("none", f"She wrote {_nice(st[1])} · reply owed", note), "She wrote · reply owed"
    if st[0] == "replied":
        return _chip("ok", f"You replied {_nice(st[1])}", note), "You replied"
    return _chip("warn", "Not checked in Saral yet", "No Saral check on this card yet: press Refresh or Check this one"), "Not checked"


def followup_chips(r):
    """Follow-up cards. -> (chips html, sub-stage label)"""
    o, p = order_state(r), post_state(r)
    if o[0] == "delivered":
        oc = _chip("none", "Delivered" + (f" {o[1].split(',')[0]}" if o[1] else "") + (f" · {o[2]} day{'s' if o[2] != 1 else ''}" if o[2] is not None else ""), _asof())
    elif o[0] == "pending":
        oc = _chip("warn", f"Not delivered: {o[1]}", _asof())
    elif o[0] == "missing":
        oc = _chip("warn", "Not on the order sheet", _asof())
    else:
        oc = _chip("warn", "Order not verified", _asof())
    if p[0] == "posted":
        pc = _chip("alert", f"She posted: {_counts(p[1], p[2])}", _asof())
    elif p[0] == "none":
        pc = _chip("none", "no post counted", _asof())
    elif p[0] == "absent":
        pc = _chip("none", "not on the posting sheet", _asof())
    else:
        pc = _chip("warn", "posts not verified", _asof())
    sub = "She posted" if p[0] == "posted" else "Delivered · no post" if o[0] == "delivered" else "Not delivered yet"
    return oc + pc, sub


def invite_chip(r):
    """Invite (Posted) cards. -> (chip html, sub-stage label, text for "What she posted" when the card has no links)"""
    p = post_state(r)
    if p[0] == "posted":
        return _chip("ok", f"Posted: {_counts(p[1], p[2])}", _asof()), "Invite to send", f"{_counts(p[1], p[2])} counted on the sheet"
    txt = {"none": "Nothing counted on the sheet", "absent": "Not on the posting sheet", "nocopy": "Posts not verified"}[p[0]]
    return _chip("warn", txt, _asof()), "Invite · post not on sheet", f'<span class="ordwarn">{e(txt)}</span>'


def _day(s):
    try:
        return dt.date.fromisoformat((s or "")[:10]).strftime("%d %b").lstrip("0")
    except ValueError:
        return s or ""


_SENT = {}


def _norm(t):
    t = re.sub(r"^\s*also,?\s*", "", (t or "").lower())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def _sent_texts(r, c):
    """Every email we already SENT this creator: our messages in her saved Saral threads + sent_text of her archived
    cards (any folder). -> [(date, normalised text)]. Matched by email / creator_id, never by handle."""
    em = ((r.get("email") or (c or {}).get("email") or "")).strip().lower()
    cid = (r.get("creator_id") or (c or {}).get("creator_id") or "").strip()
    key = em or cid
    if key in _SENT:
        return _SENT[key]
    out = []
    try:
        if em:
            tf = ROOT / "tools" / "learning" / "output" / "threads" / f"{em}.json"
            if tf.exists():
                for th in json.loads(tf.read_text(encoding="utf-8")).get("threads") or []:
                    for m in th.get("messages") or []:
                        if m.get("ours") and m.get("text"):
                            out.append(((m.get("date") or "")[:10], _norm(m["text"])))
        # 17 Nov: all archived sent texts are read ONCE per build (was: every card file re-read for every creator,
        # 33,787 reads = 6 of the 8 s rebuild)
        if "_idx" not in _SENT:
            idx = {}
            for f in (ROOT / "tools" / "order_status").glob("*/*.json"):
                try:
                    x = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                a = x.get("archived") if isinstance(x, dict) else None
                if not isinstance(a, dict) or not a.get("sent_text"):
                    continue
                item = ((a.get("at") or "")[:10], _norm(a["sent_text"]))
                for k in {(x.get("email") or "").strip().lower(), (x.get("creator_id") or "").strip()} - {""}:
                    idx.setdefault(k, []).append((id(item), item))
            _SENT["_idx"] = idx
        seen = set()
        for k in (em, cid):
            for i, item in _SENT["_idx"].get(k, []) if k else []:
                if i not in seen:
                    seen.add(i)
                    out.append(item)
    except Exception:
        pass
    _SENT[key] = out
    return out


def _used_on(line, sent):
    """Date the line was already used in an email to her ('' = not used). Same line, or most of its 5-word runs."""
    n = _norm(line)
    if len(n) < 12:
        return ""
    w = n.split()
    sh = {" ".join(w[i:i + 5]) for i in range(max(1, len(w) - 4))}
    for d, t in sent:
        if n in t or (sh and sum(1 for x in sh if x in t) / len(sh) >= 0.6):
            return d or "earlier"
    return ""


def inv_only_box(r, hidden=False):
    """19 Nov: the ambassador invite is mentioned on EVERY Onboarded card. Cards with no personal-line options had no
    box at all (pers_options returns ""), so they lost the tick box too: this is the box with only that tick box.
    hidden=True for In conversation cards (shown only if the app places the card in the Onboarded stage)."""
    if not (r.get("body") or r.get("body_b") or r.get("body_c")):
        return ""
    hid = ' data-onb-only="1" hidden' if hidden else ""
    return (f'<div class="popts poinvonly"{hid}>{INV_PICK}'
            f'<span class="post" role="status"></span></div>\n')


# The user 27 Nov: two wordings for the ambassador invite line (tick box + which wording; the page JS has the texts)
INV_PICK = ('<label class="popick poinvl"><input type="checkbox" class="poinv"> Mention ambassador invite</label>'
            '<label class="poinvw">Wording <select class="poinvsel"><option value="0">Original: once you\'ve tried everything…</option>'
            '<option value="1">Share + tag @glootgirl → your own link</option>'
            '<option value="2">Share as story/post + tag → link and code</option></select></label>')


def pers_options(r, invite=True):
    """Read-only list of the personal-line options found for this creator (card fields personal_options,
    personal_noted_at, product_line; written by the main chat). One Copy button per line. Step 1 of the picker
    (the user 15 Nov); cards without these fields show nothing."""
    c = _creator(r) if _lib()["ok"] else None
    if c is not None:        # facts from the library (data/personalization.csv), not from the copy saved in the card
        if not (c.get("personal_options") or c.get("no_option_reason")):
            return ""                                    # personalization has not looked at her yet
        raw = c.get("personal_options") or []
        r = {**r, "personal_options": raw, "product_line": c.get("product_line") or "",
             "personal_noted_at": max((str(o.get("noted_at") or "") for o in raw), default="") or r.get("personal_noted_at")}
    if "personal_options" not in r and not r.get("product_line"):
        return ""
    opts = [o for o in (r.get("personal_options") or []) if isinstance(o, dict) and str(o.get("line") or "").strip()]
    noted = f' · noted {_day(r.get("personal_noted_at"))}' if r.get("personal_noted_at") else ""
    key = re.sub(r"[^a-zA-Z0-9_-]", "_", r.get("handle") or "")
    rows = []
    sent = _sent_texts(r, c)     # the user 16 Nov: a line already used in an email to her can't be picked again
    # Picker (15 Nov): the picked line goes straight into the drafts (page JS).
    for i, o in enumerate(opts):
        line, src = str(o["line"]).strip(), str(o.get("source") or "")
        meta = " · ".join(x for x in (e(str(o.get("source_type") or "")), e(_day(str(o.get("source_date") or "")))) if x)
        if src.lower().startswith(("http://", "https://")):
            meta += f' · <a href="{e(src, quote=True)}" target="_blank" rel="noopener">view ↗</a>'
        elif src:
            meta += " · saved file"
        used = _used_on(line, sent)
        if used:
            rows.append(f'<li class="poused"><label class="popick"><input type="radio" name="po-{key}" value="{i}" data-line="{e(line, quote=True)}" disabled> '
                        f'<span class="poline">{e(line)}</span></label><span class="pometa">{meta} · <b>already used in an email sent {e(_day(used) or used)}</b></span></li>')
            continue
        rows.append(f'<li><label class="popick"><input type="radio" name="po-{key}" value="{i}" data-line="{e(line, quote=True)}"> '
                    f'<span class="poline">{e(line)}</span></label><span class="pometa">{meta}</span></li>')
    if rows:
        rows.append(f'<li><label class="popick"><input type="radio" name="po-{key}" value="none"> '
                    f'<span class="poline ponone">No personal line (drafts as written)</span></label></li>')
    else:
        rows.append(f'<li class="ponone">{e(((c or {}).get("no_option_reason") or "").strip() or "No good personal line in the last 7 days")}</li>')
    pl = str(r.get("product_line") or "").strip()
    prod = (f'<p class="poprod"><span class="lbl">Product line</span><span class="poline">{e(pl)}</span> '
            f'<button type="button" class="pocopy" data-src="{e(pl, quote=True)}">Copy</button></p>') if pl else ""
    return (f'<div class="popts"><span class="lbl">Personal line · pick one, it goes straight into the drafts{e(noted)}</span><ul>{"".join(rows)}</ul>'
            + ('<label class="popos">Where it goes <select class="poposel"><option value="para">Its own paragraph, before the closing line</option>'
               '<option value="open">Right after the opening sentence</option></select></label>' if opts else "")
            + (INV_PICK if invite else "")
            + f'<span class="post" role="status"></span>{prod}</div>\n')


LOVE_LINE = "Once you receive it, and if you love it and decide to share and tag us, we'd love to show you some love too :)"


def love_box(r):
    """Love line checkbox (the user 17 Nov, In conversation / Reached out): ticked = the line goes into every draft."""
    if not (r.get("body") or r.get("body_b") or r.get("body_c")):
        return ""
    had = any("show you some love" in (r.get(k) or "").lower() for k in ("body", "body_b", "body_c", "body_d"))
    return (f'<div class="lovebox" data-had="{1 if had else 0}"><label class="popick lovel"><input type="checkbox" class="lovechk"{" checked" if had else ""}> '
            f'Love line: \u201c\u2026we\'d love to show you some love too :)\u201d</label><span class="lovest" role="status"></span></div>\n')


# The user 19 Nov: ONE wording now (the 2-wording picker is gone). IDEAS_OLD = the 18 Nov wordings, only so a draft that
# still has one is cleaned up and gets the new line instead.
IDEAS_LINES = ["I've also put together some creative ideas here, just for inspiration :)"]
IDEAS_OLD = ["I've also put together some creative ideas for all our amazing Gloot fam like you, in case they're helpful: here",
             "Thought I'd share some ideas with you here if helpful, I've put these together for all our amazing fam like you :)"]


def ideas_box(r):
    """Creative Ideas line (the user 18 Nov, Onboarded: She wrote / Follow-ups): off by default; ticked = the line goes
    in as its own paragraph just before the sign-off, "here" linked to the ideas site (one wording since 19 Nov)."""
    if not (r.get("body") or r.get("body_b") or r.get("body_c")):
        return ""
    return (f'<div class="idbox"><label class="popick idlbl"><input type="checkbox" class="idchk"> Add Creative Ideas line: '
            f'“{e(IDEAS_LINES[0])}”</label><span class="idst" role="status"></span></div>\n')


CI_LINES = ["And if you ever need a little inspiration, I've put together some creative ideas from other creators here, no pressure at all!",
            "If you do decide to share, here are some creative ideas other creators have loved, totally optional, just in case it helps :)",
            "I've also put together some creative ideas here, just for inspiration :)"]


def ci_box(r, hidden=False):
    """Creative Ideas line picker (the user 19 Nov, In conversation / Reached out): No line or one of 3 wordings ("here" linked
    to the ideas site). A picked line replaces the "share and tag us" sentence (no tagging ask). Ready-to-ship cards
    default to wording 1 (set by the page from /api/ready_ship)."""
    if not (r.get("body") or r.get("body_b") or r.get("body_c")):
        return ""
    opts = '<option value="0">No line</option>' + "".join(f'<option value="{i + 1}">{i + 1}: {e(t)}</option>' for i, t in enumerate(CI_LINES))
    hid = ' data-posted-only="1" hidden' if hidden else ""
    return (f'<div class="cibox"{hid}><label class="lbl">Creative Ideas line <select class="cisel">{opts}</select></label>'
            f'<span class="cist" role="status"></span></div>\n')


def fu_card(r, kind="followup"):
    """Delivered tabs: follow-up check-in (kind=followup, 4+ days) or reply to her message (kind=recent, < 4 days).
    A + B (+ C), no dashboard box. Follow-ups and "she wrote" replies (all Onboarded cards) get the Starting line picker;
    In conversation (kind=conv) does not (the user 18 Nov)."""
    h = r["handle"]
    recent = kind in ("recent", "conv")
    cid = ("v-" if kind == "conv" else "r-" if recent else "f-") + re.sub(r"[^a-zA-Z0-9_-]", "_", h)
    who = f'{r.get("first_name") or h} @{h} {r.get("draft_id", "")} {"reply" if recent else "follow-up"}'.strip()
    links = [f'<a href="{e(r["thread_url"])}" target="_blank" rel="noopener">Open thread in Saral ↗</a>'] if r.get("thread_url") else []
    links.append(ig_link(r))
    checks = "".join(f"<li>{e(c)}</li>" for c in r.get("checks", []))
    nchk = len(r.get("checks", []))
    chip = f'<span class="chip warn">{nchk} to check</span>' if nchk else ""

    has_op = kind in ("followup", "recent")

    def box(letter, label, txt):
        if not has_op:      # In conversation: no Starting line picker, so no opener split
            return (f'<div class="draftwrap" data-box="{letter}"><span class="vlbl">{e(label)}</span>'
                    f'<pre class="draft">{e(txt)}</pre>\n<button class="copy" type="button" data-src="{e(txt, quote=True)}">Copy</button></div>\n')
        pre, op, post, ins = split_opener(txt)
        return (f'<div class="draftwrap" data-box="{letter}" data-pre="{e(pre, quote=True)}" data-op="{e(op, quote=True)}" data-post="{e(post, quote=True)}"'
                + (' data-ins="1"' if ins else '') + '>'
                f'<span class="vlbl">{e(label)}</span>'
                f'<pre class="draft">{e(txt)}</pre>\n<button class="copy" type="button" data-src="{e(txt, quote=True)}">Copy</button></div>\n')
    opts = "".join(f'<option value="{i}">{e(t)}</option>' for i, t in enumerate(OPENERS))
    opener = (f'<div class="opener"><label class="lbl" for="o-{cid}">Starting line</label>'
              f'<select id="o-{cid}" class="opsel"><option value="orig">Original (as drafted)</option>{opts}<option value="custom">Type my own…</option></select>'
              f'<input class="opcustom" type="text" placeholder="Type your own starting line" hidden><span class="ost" role="status"></span></div>\n')
    if not has_op:
        opener = ""
    if r.get("body_b"):
        boxes = opener + ('<div class="variants">' + box("A", "A · " + (r.get("a_label") or ("Reply" if recent else "Check-in")), r.get("body", ""))
                 + box("B", "B · " + (r.get("b_label") or ("Reply + personal touch" if recent else "Check-in + light share line")), r["body_b"])
                 + (box("C", "C · " + (r.get("c_label") or "Personal touch from her recent posts"), r["body_c"]) if r.get("body_c") else "")
                 + (box("D", "D · " + (r.get("d_label") or "Personal opener first, then product question"), r["body_d"]) if r.get("body_d") else "")
                 + "</div>\n"
                 + (f'<p class="vnote">B: {e(r["b_note"])}</p>\n' if r.get("b_note") else "")
                 + (f'<p class="vnote">C: {e(r["c_source"])}</p>\n' if r.get("body_c") and r.get("c_source") else "")
                 + (f'<p class="vnote">D: {e(r["d_source"])}</p>\n' if r.get("body_d") and r.get("d_source") else ""))
        sent = ('<button type="button" class="pick done" data-t="Sent A as is">Sent A</button>'
                '<button type="button" class="pick done" data-t="Sent B as is">Sent B</button>'
                + ('<button type="button" class="pick done" data-t="Sent C as is">Sent C</button>' if r.get("body_c") else "")
                + ('<button type="button" class="pick done" data-t="Sent D as is">Sent D</button>' if r.get("body_d") else ""))
    else:
        boxes = opener + box("A", "Reply" if recent else "Follow-up", r.get("body", ""))
        sent = '<button type="button" class="pick done" data-t="Sent as is">Sent as is</button>'
    order_line = order_html(r)
    st_chips, lsub = reply_chip(r) if recent else followup_chips(r)      # computed from data, never from the card type
    return (
        f'<article class="card fu" id="{cid}" data-h="{e(h)}"{id_attrs(r)} data-lsub="{e(lsub, quote=True)}" data-open="1" data-miss="0" data-sent="0">\n'
        f'<header><span class="num">{ig_head(r)}</span><h3>{e(r.get("first_name") or h)}</h3><span class="did">{e(r.get("draft_id", ""))}</span>'
        f'<span class="tags">{st_chips}{chip}</span></header>\n'
        + (order_line if kind != "conv"
           else f'<p class="last"><span class="lbl">She wrote</span>{e(r.get("her_date", "?"))}{(" · " + e(r["products"])) if r.get("products") else ""}</p>\n')
        + (f'<p class="last"><span class="lbl">Her last message</span>{e(r["last_msg"])}</p>\n' if r.get("last_msg") else "")
        + f'<div class="links">{" · ".join(links)}</div>\n' + threads_html(r)
        + (f'<div class="pers"><span class="lbl">Personal line from</span><ul><li>{e(r["personal_source"])}</li></ul></div>\n' if r.get("personal_source") else "")
        + (pers_options(r) or inv_only_box(r, hidden=(kind == "conv"))) + boxes + (love_box(r) + ci_box(r) + prod_picker(r, cid) if kind == "conv" else ideas_box(r) + (ci_box(r, hidden=True) if kind == "recent" else "") if kind in ("recent", "followup") else "") + f'<form class="fb" data-who="{e(who)}">\n<div class="picks">{sent}'
        f'<button type="button" class="pick sentbtn done" data-t="Already replied (sent text unknown; do not assume the draft was used)">Replied my own way</button></div>\n'
        f'<label class="lbl" for="t-{cid}">Changes for Claude</label>\n'
        f'<textarea id="t-{cid}" rows="2" maxlength="3500" placeholder="e.g. shorter, mention the Snooze tip"></textarea>\n'
        f'<div class="fbrow"><button type="submit" class="send">Send to Claude</button><span class="status" role="status"></span></div>\n</form>\n'
        + (f'<div class="checks"><span class="lbl">Check before sending</span><ul>{checks}</ul></div>\n' if checks else "")
        + "</article>")


def review_card(r):
    """To review tab: Saral-tagged 'To review'. Info only (her last message + thread); a draft is shown if one exists."""
    if r.get("body"):
        c = fu_card(r, kind="conv").replace('id="v-', 'id="t-', 1)
        return c
    h = r["handle"]
    cid = "t-" + re.sub(r"[^a-zA-Z0-9_-]", "_", h)
    who = f'{r.get("first_name") or h} @{h} to-review'.strip()
    tags = ", ".join(r.get("tags") or [])
    return (f'<article class="card fu" id="{cid}" data-h="{e(h)}"{id_attrs(r)} data-open="1" data-miss="0" data-sent="0">\n'
            f'<header><span class="num">{e(r.get("email", h))}</span><h3>{e(r.get("first_name") or h)}</h3>'
            f'<span class="tags"><span class="chip none">{e(r.get("stage_label", ""))} · to review</span></span></header>\n'
            f'<p class="last"><span class="lbl">Last message in thread</span>{e(r.get("last_date", "?"))} · Saral tags: {e(tags)}</p>\n'
            f'<p class="last"><span class="lbl">Her last message ({e(r.get("her_date", "?"))})</span>{e(r.get("her_text", ""))}</p>\n'
            f'<div class="links"><a href="{e(r.get("thread_url", "#"), quote=True)}" target="_blank" rel="noopener">Open thread in Saral ↗</a></div>\n' + threads_html(r) +
            f'<p class="vnote">{e(r.get("review_note", ""))}</p>\n' + pers_options(r)
            + f'<form class="fb" data-who="{e(who)}">\n<div class="picks">'
            f'<button type="button" class="pick done" data-t="Decision: draft a reply (go ahead)">Draft a reply</button>'
            f'<button type="button" class="pick done" data-t="Decision: no reply (reject)">No reply</button>'
            f'<button type="button" class="pick sentbtn done" data-t="Already replied (sent text unknown; do not assume the draft was used)">Replied my own way</button></div>\n'
            f'<label class="lbl" for="tx-{cid}">Notes for Claude</label>\n'
            f'<textarea id="tx-{cid}" rows="2" maxlength="3500" placeholder="e.g. send Beauty Gummies"></textarea>\n'
            f'<div class="fbrow"><button type="submit" class="send">Send to Claude</button><span class="status" role="status"></span></div>\n</form>\n</article>')


def card(r, files):
    h = r["handle"]
    cid = "p-" + re.sub(r"[^a-zA-Z0-9_-]", "_", h)
    who = f'{r.get("first_name") or h} @{h} {r.get("draft_id", "")}'.strip()
    posts = []
    for l in r.get("links", []):
        if l["type"] == "story":
            files.add(l["path"])
            lab = "Story" + ("" if l.get("tagged") else " (not tagged)")
            posts.append(f'<a href="{e(l["path"])}" target="_blank">{lab} · {fmt(l["posted"])} ↗</a>')
        else:
            posts.append(f'<a href="{e(l["url"])}" target="_blank" rel="noopener">Feed post · {fmt(l["posted"])} ↗</a>')
    if not posts:
        posts = site_posts(r)          # our saved copies on glootnu.pages.dev (the user 16 Nov)
    links = [f'<a href="{e(r["thread_url"])}" target="_blank" rel="noopener">Open thread in Saral ↗</a>'] if r.get("thread_url") else []
    if r.get("saral_profile"):
        links.append(f'<a href="{e(r["saral_profile"])}" target="_blank" rel="noopener">Saral profile ↗</a>')
    links.append(ig_link(r))
    body = r.get("body", "")
    checks = "".join(f"<li>{e(c)}</li>" for c in r.get("checks", []))
    nchk = len(r.get("checks", []))
    chk_chip = f'<span class="chip warn">{nchk} to check</span>' if nchk else ""

    def box(letter, label, txt):
        # Starting line picker: only the exact "Thank you so much for sharing Gloot!" sentence is swappable
        i = txt.find(INV_OPEN)
        sp = (f' data-pre="{e(txt[:i], quote=True)}" data-op="{e(INV_OPEN, quote=True)}" data-post="{e(txt[i + len(INV_OPEN):], quote=True)}"'
              if i >= 0 else "")
        return (f'<div class="draftwrap" data-box="{letter}" data-raw="{e(txt, quote=True)}"{sp}><span class="vlbl">{e(label)}</span>'
                f'<pre class="draft">{e(txt)}</pre>\n<button class="copy" type="button" data-src="{e(txt, quote=True)}">Copy</button></div>\n')
    if r.get("body_b"):
        boxes = ('<div class="variants">' + box("A", "A · " + (r.get("a_label") or "Current draft"), body)
                 + box("B", "B · " + (r.get("b_label") or "Alternative"), r["body_b"]) + "</div>\n"
                 + (f'<p class="vnote">B: {e(r["b_note"])}</p>\n' if r.get("b_note") else ""))
        sent_btns = ('<button type="button" class="pick done" data-t="Sent A as is">Sent A</button>'
                     '<button type="button" class="pick done" data-t="Sent B as is">Sent B</button>')
    else:
        boxes = box("A", "Ambassador invite · reply in her thread", body)
        sent_btns = '<button type="button" class="pick done" data-t="Sent as is">Sent as is</button>'
    inv_chip, lsub, counted = invite_chip(r)                # what the sheet copy really counted, never a fixed "Posted"
    return (
        f'<article class="card pc" id="{cid}" data-h="{e(h)}"{id_attrs(r)} data-lsub="{e(lsub, quote=True)}" data-open="1" data-miss="0" data-sent="0">\n'
        f'<header><span class="num">{ig_head(r)}</span><h3>{e(r.get("first_name") or h)}</h3><span class="did">{e(r.get("draft_id", ""))}</span>'
        f'<span class="tags">{inv_chip}{chk_chip}</span></header>\n'
        f'<p class="last"><span class="lbl">What she posted</span>{" · ".join(posts) + (" · " if posts else "") + counted}'
        f' <span class="ordasof">{e(_asof())}</span></p>\n'
        + (f'<p class="last"><span class="lbl">Latest in the thread</span>{e(r["last_msg"])}</p>\n' if r.get("last_msg") else "")
        + f''
        f'<div class="links">{" · ".join(links)}</div>\n' + threads_html(r)
        + (f'<div class="pers"><span class="lbl">Personal line from</span><ul><li>{e(r["personal_source"])}</li></ul></div>\n' if r.get("personal_source") else "")
        + (f'<div class="opener"><label class="lbl" for="o-{cid}">Starting line</label>'
           f'<select id="o-{cid}" class="opsel"><option value="orig">Original: {e(INV_OPEN)}</option>'
           + "".join(f'<option value="{k}">{e(t)}</option>' for k, t in enumerate(INV_OPENERS))
           + '<option value="custom">Type my own…</option></select>'
           f'<input class="opcustom" type="text" placeholder="Type your own starting line" hidden><span class="ost" role="status"></span></div>\n'
           if INV_OPEN in body or INV_OPEN in (r.get("body_b") or "") else "")
        + (f'<div class="opener"><label class="lbl" for="iv-{cid}">Invite line</label>'
           f'<select id="iv-{cid}" class="invsel"><option value="orig">Original: {e(INV_SENT)}</option>'
           + "".join(f'<option value="{k}">{e(t)}</option>' for k, t in enumerate(INV_SENTS))
           + '</select></div>\n' if INV_SENT in body or INV_SENT in (r.get("body_b") or "") else "")
        + f'<div class="dash"><label class="lbl" for="k-{cid}">Her discount code (optional)</label>'
        f'<input id="k-{cid}" class="codein" type="text" placeholder="e.g. ZUNAIDRA10 - leave empty to say &quot;find your code there&quot;"></div>\n'
        + f'<div class="dash"><label class="lbl" for="d-{cid}">Her dashboard link</label>'
        f'<input id="d-{cid}" class="dashin" type="url" placeholder="Paste her Sathi dashboard link"><span class="dst" role="status"></span></div>\n'
        + pers_options(r, invite=False) + boxes + ci_box(r) + f'<form class="fb" data-who="{e(who)}">\n'
        f'<div class="picks">{sent_btns}'
        f'<button type="button" class="pick sentbtn done" data-t="Already replied (sent text unknown; do not assume the draft was used)">Replied my own way</button></div>\n'
        f'<label class="lbl" for="t-{cid}">Changes for Claude</label>\n'
        f'<textarea id="t-{cid}" rows="2" maxlength="3500" placeholder="e.g. make the personal line shorter"></textarea>\n'
        f'<div class="fbrow"><button type="submit" class="send">Send to Claude</button><span class="status" role="status"></span></div>\n</form>\n'
        + (f'<div class="checks"><span class="lbl">Check before sending</span><ul>{checks}</ul></div>\n' if checks else "")
        + "</article>"
    )


CSS = """<style>
/* personal line already used in an email to her (the user 16 Nov) */
.poused .poline{text-decoration:line-through;color:#9ca3af}.poused .pometa b{color:#b45309}
/* several Saral threads with one creator (the user 16 Nov) */
.multithr{background:#fef3c7;border:1px solid #f59e0b;border-radius:10px;padding:8px 12px;font-size:14px}
.multithr .lbl{color:#92400e;font-weight:700}
.multithr ul{margin:4px 0 0;padding-left:18px}.multithr li{margin:2px 0}
.multithr a{color:#92400e;font-weight:700}.multithr .thw{color:#78350f}.multithr .ths{color:#a16207;font-style:italic}
/* VIP marker (the user 16 Nov) */
.draftwrap.is-vip{border-left:5px solid #dc2626;padding-left:8px;border-radius:4px}
.vip-tag{display:inline-block;background:#dc2626;color:#fff;font-weight:800;font-size:11px;letter-spacing:.06em;border-radius:999px;padding:1px 8px;margin-right:6px}
.chip.vip-chip{background:#dc2626!important;color:#fff!important;border-color:#dc2626!important;font-weight:800}
mark.vipw{background:#fee2e2;color:#b91c1c;font-weight:800;padding:0 2px;border-radius:3px}
/* Two columns per card (the user 16 Nov): everything else left, the email copy right (sticky). CSS only, no DOM moves. */
@media (min-width:1100px){
body .wrap{max-width:1720px}
article.card:has(> .variants, > .draftwrap){display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);column-gap:24px;row-gap:0;align-items:start}
article.card:has(> .variants, > .draftwrap) > *{grid-column:1;margin-top:0;margin-bottom:12px;min-width:0}
article.card:has(> .variants, > .draftwrap) > .variants,
article.card:has(> .variants, > .draftwrap) > .draftwrap{grid-column:2;grid-row:1 / span 80;position:sticky;top:12px;align-self:start;max-height:calc(100vh - 24px);overflow:auto;margin-bottom:0}
article.card:has(> .variants, > .draftwrap) > .variants{grid-template-columns:minmax(0,1fr)}
}
.stbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;margin:6px 0 14px}
.stbar .vnote{flex-basis:100%;margin:0}
.stbtn,.stone{font:inherit;font-size:14px;padding:6px 14px;border-radius:999px;border:1px solid var(--line,#ccc);background:none;color:inherit;cursor:pointer}
.stbtn[data-act="refresh"]{background:#1f1a1c;color:#fff;border-color:#1f1a1c}
.stone{font-size:12px;padding:2px 10px;margin-left:4px}
.thl{font-size:13px;margin:-2px 0 6px}
.senddet{margin-left:8px;background:none!important;color:inherit!important;border:1px solid var(--line,#ccc)!important}
.stst{font-size:13px}
.stamp{font-size:13px;border-radius:8px;padding:6px 10px;margin:6px 0}
.stamp.ok{background:#e9f6ec;color:#14532d}
.stamp.chg{background:#fff4e5;color:#7a4100;border:1px solid #f0b45c}
.stamp.none{background:#f3f1f2;color:#555}
h3.sec2{margin:28px 0 4px;font-size:16px;color:#7a4100}
@media (prefers-color-scheme: dark){.stamp.ok{background:#12301d;color:#bfe8cb}.stamp.chg{background:#3a2a10;color:#ffd99a}.stamp.none{background:#2a2628;color:#ccc}.stbtn[data-act="refresh"]{background:#eee;color:#111}}

.ambwrap{overflow-x:auto;margin:12px 0}
table.amb{border-collapse:collapse;width:100%;font-size:14px}
table.amb th,table.amb td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line,#ddd);white-space:nowrap}
table.amb th{font-weight:600}
table.amb td.id-sent{color:#1a7f37;font-weight:600}
table.amb td.id-card-waiting{color:#9a6700;font-weight:600}
ul.ambv{margin:8px 0 0 18px;font-size:14px}
.ambpick{display:flex;flex-wrap:wrap;gap:10px 16px;margin:10px 0}
.ambpick label{display:flex;flex-direction:column;gap:4px;font-size:13px;font-weight:600;max-width:100%}
.ambpick select,.ambpick input{font:inherit;font-weight:400;padding:6px 8px;border:1px solid var(--line,#ccc);border-radius:8px;max-width:100%}
button.ambuse{font:inherit;font-size:13px;padding:2px 10px;border:1px solid var(--line,#ccc);border-radius:999px;background:none;cursor:pointer}
.ptabs{display:flex;gap:8px;flex-wrap:wrap}
.ptabs button{font:600 15px var(--body);border:1px solid var(--line);background:var(--surface);color:var(--fg);padding:8px 16px;border-radius:10px;cursor:pointer}
.ptabs button[aria-selected="true"]{background:var(--fg);border-color:var(--fg);color:var(--bg)}
.ptabs button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
#posted{display:flex;flex-direction:column;gap:20px}
.dash{display:flex;flex-direction:column;gap:2px}
.dash input{font:15px var(--body);color:var(--fg);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:7px 10px;width:100%;box-sizing:border-box}
.dash input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.dst{font-size:13px;color:var(--muted)}
.pc .last a{color:var(--accent);font-weight:600;text-decoration:none}
.opener{display:flex;flex-direction:column;gap:4px}
.opener select,#opall,.opener input{font:15px var(--body);color:var(--fg);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:7px 10px;width:100%;box-sizing:border-box;max-width:100%}
.opener select:focus-visible,#opall:focus-visible,.opener input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.ost{font-size:13px;color:var(--ok)}
.chg .cmrow{display:flex;gap:8px;flex-wrap:wrap;align-items:center} .chg #opall{flex:1;min-width:0;width:auto}
.checks.top{border:2px solid var(--warn);background:var(--warn-bg);border-radius:10px;padding:10px 14px}
.checks.top .lbl{color:var(--warn);font-weight:700;text-transform:uppercase;letter-spacing:.04em}
.popts{border:1px solid var(--line,#ddd);border-radius:10px;padding:8px 12px;margin:8px 0}
.popts ul{margin:6px 0 0;padding:0;list-style:none;display:flex;flex-direction:column;gap:8px}
.popts li,.poprod{font-size:15px}
.pometa{display:block;font-size:12px;color:var(--muted,#777)}
.pometa a{color:var(--accent);font-weight:600;text-decoration:none}
.pocopy{font:inherit;font-size:12px;padding:1px 9px;margin-left:6px;border:1px solid var(--line,#ccc);border-radius:999px;background:none;color:inherit;cursor:pointer}
.poprod{margin:10px 0 0}.poprod .lbl{display:block}
.ponone{color:var(--muted,#777);font-style:italic}
.chip.alert{background:#fde8e8;color:#b42318;font-weight:700}
@media (prefers-color-scheme: dark){.chip.alert{background:#4a1512;color:#ffc9c2}}
.ordwarn{background:#fff4e5;color:#7a4100;border:1px solid #f0b45c;border-radius:6px;padding:1px 7px;font-weight:600}
.ordasof{font-size:12px;color:var(--muted,#777);margin-left:6px}
@media (prefers-color-scheme: dark){.ordwarn{background:#3a2a10;color:#ffd99a}}
.popick{display:flex;gap:8px;align-items:flex-start;cursor:pointer}
.popick input{margin-top:4px;flex:none}
.popts li .pometa{margin-left:26px}
.poinvl{margin:10px 0 0;font-size:15px}.poinvw{display:inline-block;margin:6px 0 0 26px;font-size:13px}.poinvw select{font:inherit;margin-left:6px}
.popos{display:block;margin:10px 0 0;font-size:13px;font-weight:600}
.popos select{font:inherit;font-weight:400;font-size:14px;margin-left:6px;padding:4px 8px;border:1px solid var(--line,#ccc);border-radius:8px;background:var(--bg,#fff);color:inherit;max-width:100%}
.post{display:block;font-size:13px;color:var(--ok,#1a7f37);margin-top:4px}
.po-tag{margin-left:4px;font-weight:400;text-transform:none;letter-spacing:0}
.lovebox{margin:10px 0 0;font-size:15px}
.cibox{margin:10px 0 0;font-size:15px}.cisel{display:block;max-width:100%;margin-top:4px;font-size:13px}.cist{display:block;font-size:13px;color:var(--ok,#1a7f37);margin-top:4px}
.idbox{margin:10px 0 0;font-size:15px}.idsel{max-width:100%;margin-top:4px;font-size:13px}.idst{display:block;font-size:13px;color:var(--ok,#1a7f37);margin-top:4px}
.lovest{display:block;font-size:13px;color:var(--ok,#1a7f37);margin-top:4px}
</style>"""

JS = r"""<script>
(function(){
  const P='[DASHBOARD LINK]', ok=u=>/^https?:\/\/\S+$/i.test(u||'');
  const CODE_LINE='- Create your own product or collection links and find your code there';
  // accept links pasted without https:// or with stray spaces / line breaks
  const fixUrl=u=>{ u=(u||'').replace(/\s+/g,''); if(u && !/^https?:\/\//i.test(u) && /^[\w-]+(\.[\w-]+)+\//.test(u)) u='https://'+u; return u; };
  // Rich copy (keeps hyperlinks when pasted into Saral): select a hidden copy of the email as HTML and copy it,
  // the same as selecting the text and pressing Ctrl+C. Falls back to the page's own copy.
  function richCopy(bx, btn){
    const html=bx.dataset.html, txt=bx.querySelector('.copy').dataset.src;
    if(!html) return false;
    const d=document.createElement('div'); d.contentEditable='true';
    d.style.cssText='position:fixed;left:-9999px;top:0;white-space:pre-wrap;font:14px Arial,sans-serif;color:#000;background:#fff';
    d.innerHTML=html.replace(/\n/g,'<br>'); document.body.appendChild(d);
    const r=document.createRange(); r.selectNodeContents(d); const s=getSelection(); s.removeAllRanges(); s.addRange(r);
    const on=e=>{ try{ e.clipboardData.setData('text/html','<div style="white-space:pre-wrap">'+html.replace(/\n/g,'<br>')+'</div>'); e.clipboardData.setData('text/plain',txt); e.preventDefault(); }catch(x){} };
    const bare=/glootideas\.pages\.dev/i.test(txt||''); if(bare) document.addEventListener('copy', on, true);
    let okc=false; try{ okc=document.execCommand('copy'); }catch(e){}
    if(bare) document.removeEventListener('copy', on, true); s.removeAllRanges(); d.remove();
    if(okc){ btn.textContent='Copied with link'; setTimeout(()=>btn.textContent='Copy',1800); }
    return okc;
  }
  document.querySelectorAll('.card.pc .copy').forEach(btn=>btn.addEventListener('click',ev=>{
    if(richCopy(btn.closest('.draftwrap'), btn)) ev.stopImmediatePropagation(); }, true));
  function render(card){
    const u=card.querySelector('.dashin').value.trim();
    const DL='Dashboard Link (';
    // only the bare Login Page URL (not inside an href, not followed by ?magic_token=... - magic links start with the same URL)
    const login=h=>h.replace(/(^|[^"=\w\/])(https:\/\/glootnu\.mysathi\.app\/ambassador\/login)(?![?&=\w\/])/g, (m,pre,u)=>pre+'<a href="'+u+'">'+u+'</a>');
    // Creative Ideas is always a link (the user 16 Nov: it was lost once the dashboard link was pasted)
    const idl=h=>h.split('Creative Ideas').join('<a class="idl" href="https://glootideas.pages.dev/" target="_blank" rel="noopener">Creative Ideas</a>');
    const op=card._op;   // chosen starting line (null = original)
    card.querySelectorAll('.draftwrap').forEach(bx=>{
      const swapped = op && bx.dataset.op!==undefined;
      let raw = swapped ? bx.dataset.pre + op + bx.dataset.post : bx.dataset.raw;
      const code=(card.querySelector('.codein')||{}).value; const cd=(code||'').trim();
      if(card._iv) raw = raw.split(INVS).join(card._iv);   // invite line picker (the user 16 Nov)
      if(card._po && card._po.line && window.poWithLine) raw = window.poWithLine(raw, card._po.line, card._po.pos);   // personal line picker (the user 16 Nov)
      if(cd) raw = raw.replace(CODE_LINE, '- Create your own product or collection links there, and your discount code is: '+cd);
      const codeUsed = cd && raw.includes('your discount code is: '+cd);
      const ciUsed = !!(card._ci && window.ciPcPut); if(ciUsed) raw = window.ciPcPut(raw, card._ci);   // Creative Ideas line picker (19 Nov)
      const lk = h=>window.idLink ? window.idLink(h,'idl') : h;
      const mark=()=>{ if(!swapped && !codeUsed && !ciUsed) return; bx.dataset.edited='1'; const l=bx.querySelector('.vlbl'); const s=document.createElement('span'); s.className='edited-tag';
        s.textContent='· '+[swapped?'starting line changed':'', codeUsed?'code added':'', ciUsed?'creative ideas line':''].filter(Boolean).join(', '); l.appendChild(s); };
      if(!ok(u)){ setBox(bx, raw, false, lk(idl(esc(raw).split(esc(P)).join('<mark>'+esc(P)+'</mark>').replace(DL,'<mark>Dashboard Link</mark> (')))); bx.dataset.html=''; mark(); return; }
      const a=t=>'<a href="'+esc(u)+'">'+t+'</a>';
      // link the Login Page URL first, then insert her dashboard link (which may start with the same URL)
      const h=login(esc(raw)).replace(/ here:\s*\[DASHBOARD LINK\]/g,' '+a('here')).split(esc(P)).join(a(esc(u))).replace(DL, a('Dashboard Link')+' (');
      const t=raw.replace(/ here:\s*\[DASHBOARD LINK\]/g,' here: '+u).split(P).join(u).replace(DL,'Dashboard Link: '+u+' (');
      setBox(bx, t, false, lk(idl(h))); mark(); });
  }
  window.pcRender=render;
  const INVS=__INV_SENT__;
  function pcOpener(card, v, custom){
    const sel=card.querySelector('.opsel'), inp=card.querySelector('.opcustom'), st=card.querySelector('.ost'); if(!sel) return;
    sel.value=v; inp.hidden = v!=='custom'; if(custom!==undefined) inp.value=custom;
    card._op = v==='orig' ? null : v==='custom' ? (inp.value.trim()||null) : sel.options[sel.selectedIndex].text;
    render(card);
    const skipped=[...card.querySelectorAll('.draftwrap')].filter(b=>b.dataset.op===undefined).map(b=>b.dataset.box);
    st.textContent = card._op ? 'Starting line changed' + (skipped.length ? ' (not in '+skipped.join(', ')+', which opens differently)' : '') + '. Copy and Sent use the new text.' : '';
    LS.set('popen:'+card.dataset.h, {v:v, c:inp.value});
  }
  document.querySelectorAll('.card.pc').forEach(card=>{
    const inp=card.querySelector('.dashin'), st=card.querySelector('.dst'), k='dash:'+card.dataset.h;
    const v=LS.get(k); if(v) inp.value=v;
    const osel=card.querySelector('.opsel');
    if(osel){ const oc=card.querySelector('.opcustom');
      osel.addEventListener('change',()=>pcOpener(card, osel.value));
      oc.addEventListener('input',()=>pcOpener(card, 'custom'));
      const so=LS.get('popen:'+card.dataset.h); if(so && so.v && so.v!=='orig'){ pcOpener(card, so.v, so.c||''); } }
    const isel=card.querySelector('.invsel');
    if(isel){ const sv=LS.get('pinv:'+card.dataset.h); if(sv && [...isel.options].some(o=>o.value===sv)) isel.value=sv;
      const setIv=()=>{ card._iv = isel.value==='orig' ? null : isel.options[isel.selectedIndex].text; };
      setIv(); isel.addEventListener('change',()=>{ setIv(); LS.set('pinv:'+card.dataset.h, isel.value); render(card); if(window.poRefresh) window.poRefresh(card); }); }
    render(card);
    inp.addEventListener('input',()=>{ const fx=fixUrl(inp.value); if(fx!==inp.value.trim()) inp.value=fx; const u=inp.value.trim();
      if(u && !ok(u)){ st.textContent='Paste the full link (starting with https://).'; return; }
      if(u) LS.set(k,u); else LS.del(k); render(card);
      st.textContent = u ? 'Saved in this browser. "Dashboard Link" is now the link; Copy includes it.' : ''; });
    // when he logs Sent, tell Claude which link went out
    const cin=card.querySelector('.codein'), ck='code:'+card.dataset.h;
    if(cin){ const cv=LS.get(ck); if(cv){ cin.value=cv; render(card); }
      cin.addEventListener('input',()=>{ const c=cin.value.trim(); if(c) LS.set(ck,c); else LS.del(ck); render(card);
        st.textContent = c ? 'Discount code added to the third bullet.' : ''; }); }
    card.querySelector('.fb').addEventListener('click',ev=>{ if(!ev.target.closest('.pick')) return; const ta=card.querySelector('.fb textarea');
      const c=cin?cin.value.trim():''; if(c && !ta.value.includes(c)) ta.value=(ta.value?ta.value+' — ':'')+'Discount code: '+c; }, true);
    card.querySelector('.fb').addEventListener('click',ev=>{ if(!ev.target.closest('.pick')) return; const u=inp.value.trim(); const ta=card.querySelector('.fb textarea');
      // never put the link itself in the comment: Sathi magic links are login tokens
      if(ok(u) && !ta.value.includes('Dashboard link included')) ta.value=(ta.value?ta.value+' — ':'')+'Dashboard link included';
      // the page attaches the final text to Sent when a draft was edited: strip the link from that copy, restore right after
      if(ok(u)) card.querySelectorAll('.draftwrap .copy').forEach(c=>{ const src=c.dataset.src; if(src && src.includes(u)){
        c.dataset.src=src.split(u).join('[her real dashboard link was in the email - hidden here]'); setTimeout(()=>{ c.dataset.src=src; },0); } }); }, true);
  });
  const pall=document.getElementById('popall'), pbtn=document.getElementById('popallbtn');
  if(pall && pbtn) pbtn.addEventListener('click',()=>{ document.querySelectorAll('.card.pc').forEach(c=>pcOpener(c, pall.value));
    document.getElementById('popallst').textContent = pall.value==='orig' ? 'All cards back to the original starting line.' : 'Starting line applied to every card.'; });
  // follow-up cards: swap the starting line (the "arrived safely" sentence) in A, B and C
  function setOpener(card, txt){
    card.querySelectorAll('.draftwrap[data-op]').forEach(bx=>{
      const t = txt===null ? bx.dataset.op : txt + (bx.dataset.ins ? ' ' : '');   // no "Hope you..." opener: insert the line + a space
      const full = bx.dataset.pre + t + bx.dataset.post;
      bx.querySelector('pre').textContent = full; bx.querySelector('.copy').dataset.src = full;
      bx.dataset.edited = txt===null ? '' : '1';
      const l=bx.querySelector('.vlbl'); const old=l.querySelector('.edited-tag'); if(old) old.remove();
      if(txt!==null){ const s=document.createElement('span'); s.className='edited-tag'; s.textContent='· starting line changed'; l.appendChild(s); }
    });
  }
  function applyOpenerChoice(card, v, custom){
    const sel=card.querySelector('.opsel'), inp=card.querySelector('.opcustom'), st=card.querySelector('.ost');
    sel.value=v; inp.hidden = v!=='custom'; if(custom!==undefined) inp.value=custom;
    let txt=null;
    if(v==='custom'){ txt=inp.value.trim()||null; }
    else if(v!=='orig'){ txt=sel.options[sel.selectedIndex].text; }
    setOpener(card, txt);
    const nb=card.querySelectorAll('.draftwrap[data-op]').length, ni=card.querySelectorAll('.draftwrap[data-ins]').length;
    st.textContent = txt===null ? '' : (ni===0 ? 'Opening line swapped' : ni===nb ? 'Added at the start (the draft had no "Hope you..." opening)' : 'Swapped, or added at the start where a draft had no "Hope you..." opening')
      + (nb>1 ? ' in every draft' : '') + '. Copy and Sent use the new text.';
    LS.set('open:'+card.dataset.h, {v:v, c:inp.value});
  }
  document.querySelectorAll('.card.fu').forEach(card=>{
    const sel=card.querySelector('.opsel'), inp=card.querySelector('.opcustom'); if(!sel) return;
    sel.addEventListener('change',()=>applyOpenerChoice(card, sel.value));
    inp.addEventListener('input',()=>applyOpenerChoice(card, 'custom'));
    const s=LS.get('open:'+card.dataset.h); if(s && s.v && s.v!=='orig') applyOpenerChoice(card, s.v, s.c||'');
  });
  const oall=document.getElementById('opall'), obtn=document.getElementById('opallbtn');
  if(oall && obtn) obtn.addEventListener('click',()=>{ document.querySelectorAll('.card.fu[id^="f-"]').forEach(c=>{ if(c.querySelector('.opsel')) applyOpenerChoice(c, oall.value); });
    document.getElementById('opallst').textContent = oall.value==='orig' ? 'All cards back to their original starting line.' : 'Starting line applied to every card.'; });
  const tabs=document.querySelectorAll('.ptabs button'), main=document.querySelector('main');
  const qnav=document.querySelector('nav.index:not(.tabnav)'), navs={posted:document.getElementById('pnav'), followup:document.getElementById('fnav'), recent:document.getElementById('rnav'), conv:document.getElementById('vnav'), review:document.getElementById('tnav'), amb:document.getElementById('anav')};
  const XS=['posted','followup','recent','conv','review','amb'];
  function show(t){
    if(t!=='queue' && !document.getElementById(t)) t='queue';
    tabs.forEach(b=>b.setAttribute('aria-selected', b.dataset.t===t));
    [...main.children].forEach(el=>{ if(el.classList.contains('intro')||el.classList.contains('ptabs')) return;
      el.hidden = XS.includes(el.id) ? el.id!==t : t!=='queue'; });
    if(qnav) qnav.hidden = t!=='queue'; Object.entries(navs).forEach(([k,n])=>{ if(n) n.hidden = k!==t; });
    try{localStorage.setItem('rq:tab',t)}catch(e){}
  }
  tabs.forEach(b=>b.addEventListener('click',()=>{ show(b.dataset.t);
    const pt=document.querySelector('.ptabs'); if(pt) pt.scrollIntoView({block:'start'}); }));
  let t0='queue'; try{ t0=localStorage.getItem('rq:tab')||'queue' }catch(e){}
  show(t0);
})();
// Conversation stamps (the user 15 Nov): Refresh / Check latest replies / Check this one -> comment to Claude.
(function(){
  async function ask(text, st, anchorEl){
    if(typeof C==='undefined' || !C){ st.textContent='Can not reach Claude from this view. Say it in the chat.'; return; }
    try{ canSend=await C.canSendToClaude() }catch(e){}
    try{ const a=await C.anchorFor(anchorEl||document.querySelector('.intro h1'));
      if(canSend==='available') await C.sendToClaude({anchor:a,text:text}); else await C.create({anchor:a,text:text});
      st.textContent='Asked Claude. Current cards stay usable; the page updates when the check is done.'; }
    catch(e){ st.textContent='Not sent. Say it in the chat instead.'; }
  }
  const tabName={posted:'Posted creators',followup:'Delivered 4+ days',recent:'Onboarded reply owed',conv:'In conversation',review:'To review'};
  document.querySelectorAll('.stbar .stbtn').forEach(b=>b.addEventListener('click',()=>{
    const bar=b.closest('.stbar'), t=bar.dataset.tab, st=bar.querySelector('.stst');
    const msg = b.dataset.act==='latest' ? '[Page] Check latest replies: '+tabName[t]+' ('+t+')'
      : b.dataset.act==='quick' ? '[Page] Quick check (top of inbox): '+tabName[t]+' ('+t+')' : '[Page] Refresh stamps: '+tabName[t]+' ('+t+')';
    st.textContent='Sending...'; ask(msg, st, bar.closest('section').querySelector('h2'));
  }));
  document.querySelectorAll('.stamp .stone').forEach(b=>b.addEventListener('click',()=>{
    const c=b.closest('article'), st=document.createElement('span'); st.className='stst'; b.after(st);
    ask('[Page] Check this one: @'+b.dataset.h+' '+b.dataset.m, st, c.querySelector('header'));
  }));
})();
// Quick vs Detailed edits (the user 15 Nov): Quick = Claude edits directly; Detailed = communication agent.
(function(){
  document.querySelectorAll('form.fb').forEach(f=>{
    const row=f.querySelector('.fbrow'), q=row&&row.querySelector('button.send'), ta=f.querySelector('textarea');
    if(!q||!ta||row.querySelector('.senddet')) return;
    q.textContent='Quick edit'; q.title='Claude makes the change directly (seconds)';
    const d=document.createElement('button'); d.type='button'; d.className='send senddet'; d.textContent='Detailed (agent)';
    d.title='Goes to the communication agent: full rewrite with the style rules and examples (a few minutes)';
    q.after(d);
    d.addEventListener('click',()=>{ const t=ta.value.trim(); if(!t){ ta.focus(); return; } ta.value='[Detailed] '+t.replace(/^\[(Quick|Detailed)\]\s*/,''); f.requestSubmit(q); });
    f.addEventListener('submit',()=>{ const t=ta.value.trim(); if(t && !/^\[(Quick|Detailed)\]/.test(t)) ta.value='[Quick] '+t; }, true);
  });
})();
// Creative ideas link (14 Nov): "Creative Ideas" in a draft is always hyperlinked to the ideas site; Copy keeps the link.
(function(){
  const TOK='Creative Ideas', URL='https://glootideas.pages.dev/';
  const esc=s=>(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  // plain (24 Nov): when given, the clipboard's text/plain is exactly the draft text (bare URL kept), text/html the linked version
  function copyHtml(html, plain){ const d=document.createElement('div'); d.contentEditable='true';
    d.style.cssText='position:fixed;left:-9999px;top:0;white-space:pre-wrap;font:14px Arial,sans-serif;color:#000;background:#fff';
    d.innerHTML=html.replace(/\n/g,'<br>'); document.body.appendChild(d); const r=document.createRange(); r.selectNodeContents(d);
    const on=e=>{ try{ e.clipboardData.setData('text/html','<div style="white-space:pre-wrap">'+html.replace(/\n/g,'<br>')+'</div>'); e.clipboardData.setData('text/plain',plain); e.preventDefault(); }catch(x){} };
    if(plain!=null) document.addEventListener('copy', on, true);
    const s=getSelection(); s.removeAllRanges(); s.addRange(r); let ok=false; try{ok=document.execCommand('copy')}catch(e){}
    document.removeEventListener('copy', on, true); s.removeAllRanges(); d.remove(); return ok; }
  document.querySelectorAll('article.card .draftwrap').forEach(b=>{
    const cp=b.querySelector('.copy'), pre=b.querySelector('pre'); if(!cp) return;
    const has=t=>t.includes(TOK) || !!(window.idHas && window.idHas(t));
    if((cp.dataset.src||'').includes(TOK) && pre && !pre.querySelector('a.idl')) pre.innerHTML=esc(pre.textContent).split(TOK).join('<a class="idl" href="'+URL+'" target="_blank" rel="noopener">'+TOK+'</a>');
    cp.addEventListener('click',ev=>{ const t=cp.dataset.src||''; if(!has(t)) return;
      const bare=/glootideas\.pages\.dev/i.test(t);   // draft with the ideas-site URL written out (24 Nov)
      let h=esc(t).split(TOK).join('<a href="'+URL+'">'+TOK+'</a>'); if(window.idLink) h=window.idLink(h, '');
      if(b.dataset.html && window.ciHas && window.ciHas(t)) h=b.dataset.html;   // In conversation: keep the product links too
      else if(b.dataset.html && bare && window.idLink) h=window.idLink(b.dataset.html, '');   // product links too
      if(bare && window.idUrlLink) h=window.idUrlLink(h, '');
      if(copyHtml(h, bare ? t : null)){ ev.stopImmediatePropagation(); cp.textContent='Copied with link'; setTimeout(()=>cp.textContent='Copy',1800); } }, true);
  });
})();
// Rule (14 Nov): no [CHECK ...] notes inside email copy. Strip them from every draft box (all tabs) and
// list them in a highlighted "Check before sending" box ABOVE the drafts, so nothing can be sent by mistake.
(function(){
  const RX=/[ \t]*\[CHECK[^\]]*\]/g, clean=t=>(t||'').replace(RX,'').replace(/ +([.,!?])/g,'$1').replace(/\n{3,}/g,'\n\n');
  function topBox(card){
    let cb=card.querySelector(':scope > .checks');
    if(!cb){ cb=document.createElement('div'); cb.className='checks'; cb.innerHTML='<span class="lbl">Check before sending</span><ul></ul>'; }
    cb.classList.add('top');
    const anchor=card.querySelector(':scope > .opener, :scope > .variants, :scope > .draftwrap, :scope > .dash');
    if(anchor && cb.nextElementSibling!==anchor) anchor.parentNode.insertBefore(cb, anchor);
    return cb;
  }
  function scrub(card){
    const found=[];
    card.querySelectorAll('.draftwrap').forEach(w=>{
      const pre=w.querySelector('pre'), cp=w.querySelector('.copy');
      [pre&&pre.textContent, cp&&cp.dataset.src, w.dataset.pre, w.dataset.post].forEach(t=>{ (t||'').replace(RX,m=>{ const s=m.trim(); if(!found.includes(s)) found.push(s); return ''; }); });
      if(pre && RX.test(pre.textContent)){ pre.textContent=clean(pre.textContent); } RX.lastIndex=0;
      if(cp && cp.dataset.src && cp.dataset.src.includes('[CHECK')) cp.dataset.src=clean(cp.dataset.src);
      ['pre','post'].forEach(k=>{ if(w.dataset[k] && w.dataset[k].includes('[CHECK')) w.dataset[k]=clean(w.dataset[k]); });
    });
    const has=card.querySelector(':scope > .checks');
    if(!found.length && !has) return;
    const cb=topBox(card), ul=cb.querySelector('ul');
    found.forEach(s=>{ const li=document.createElement('li'); li.textContent='Was in the email (removed): '+s.replace(/^\[CHECK:?\s*/,'').replace(/\]$/,''); ul.prepend(li); });
  }
  document.querySelectorAll('article.card').forEach(scrub);
  // copy is always clean, even after product/line pickers rebuild the text
  document.addEventListener('click',ev=>{ const b=ev.target.closest('.copy'); if(b && b.dataset.src && b.dataset.src.includes('[CHECK')) b.dataset.src=clean(b.dataset.src); },true);
  new MutationObserver(ms=>ms.forEach(m=>{ const pre=(m.target.nodeType===3?m.target.parentNode:m.target); if(pre && pre.matches && pre.matches('pre') && pre.textContent.includes('[CHECK')) pre.textContent=clean(pre.textContent); }))
    .observe(document.body,{subtree:true,childList:true,characterData:true});
})();
// Personal-line options (the user 15 Nov): Copy one line
document.addEventListener('click',ev=>{ const b=ev.target.closest('button.pocopy'); if(!b) return;
  const t=b.dataset.src||''; const done=()=>{ b.textContent='Copied'; setTimeout(()=>{ b.textContent='Copy'; },1500); };
  const fb=()=>{ const ta=document.createElement('textarea'); ta.value=t; ta.style.cssText='position:fixed;left:-9999px;top:0'; document.body.appendChild(ta); ta.select();
    try{ document.execCommand('copy'); }catch(e){} ta.remove(); done(); };
  try{ navigator.clipboard.writeText(t).then(done,fb); }catch(e){ fb(); } });
// Change products (the user 16 Nov, In conversation / Reached out): tick products, or offer the Flat Tummy / weight-loss choice.
// Works on the draft as the server wrote it; a product she already had keeps its own words ("for those busy mom days").
(function(){
  const CAT=__PROD_CAT__, NAMES=Object.keys(CAT).sort((a,b)=>b.length-a.length);
  const KICK2='14 Day Flat Tummy KickStart', WLB2='Weight Loss Bundle';
  const OFFER="I'd love to know what you'd like to try first: our "+KICK2+" or our "+WLB2+"? Or if there's something else from our range you've had your eye on, just let me know.";
  const store={get(k){try{return JSON.parse(localStorage.getItem('rq:'+k))}catch(e){return null}},set(k,v){try{localStorage.setItem('rq:'+k,JSON.stringify(v))}catch(e){}},del(k){try{localStorage.removeItem('rq:'+k)}catch(e){}}};
  function hits(t){ const h=[]; for(const n of NAMES){ let i=0; while((i=t.indexOf(n,i))>=0){ if(!h.some(x=>i<x.e && i+n.length>x.s)) h.push({n:n,s:i,e:i+n.length}); i+=n.length; } } return h.sort((a,b)=>a.s-b.s); }
  function parse(t){
    const h=hits(t); if(!h.length) return null;
    const f=h[0];
    let ss=0; const re=/[.!?](?:\s*:\))?\s+|\n+/g; let m; while((m=re.exec(t)) && m.index+m[0].length<=f.s) ss=m.index+m[0].length;
    const endRe=/[.!?](?:\s|$)|\n/g; endRe.lastIndex=f.e; const em=endRe.exec(t); const se=em ? em.index+1 : t.length;
    const hs=h.filter(x=>x.s<se);
    const last=hs[hs.length-1];
    const tail=/( should be| on their way| on its way| are on| is on| to try| in your package)/.exec(t.slice(last.e, se));
    const spEnd = tail ? last.e+tail.index : (em ? em.index : se);
    let spStart=f.s; if(t.slice(f.s-4,f.s)==='our ') spStart=f.s-4;
    const items=hs.map((x,k)=>{ const nxt=hs[k+1]; let end = nxt ? nxt.s : spEnd;
      let seg=t.slice(x.s,end); if(nxt) seg=seg.replace(/(?:,\s*and\s+|,\s*|\s+and\s+|\s*\+\s*)(?:our\s+)?$/,'');
      return {n:x.n, phrase:seg.trim()}; });
    return {pre:t.slice(0,spStart), post:t.slice(spEnd), ss:ss, se:se, items:items, t:t};
  }
  const jl=a=>a.length<2?a.join(''):a.slice(0,-1).join(', ')+' and '+a[a.length-1];
  function rebuild(p, picked, main){
    const old={}; p.items.forEach(x=>{ old[x.n]=x.phrase; });
    const pos=n=>{ const i=p.items.findIndex(x=>x.n===n); return i<0 ? 99 : i; };
    picked=[...picked].sort((a,b)=>pos(a)-pos(b));          // kept products stay in her order, new ones go last
    const parts=picked.map(n=>old[n] || (CAT[n]==='sachets' ? n+' sachets' : CAT[n] ? n+' '+CAT[n] : n));
    let post=p.post;
    if(main){                       // main product + extra goodies (the user 16 Nov, as in the old picker)
      const mp=parts[picked.indexOf(main)] || main;
      return p.pre+'our '+mp+', plus a few extra Gloot goodies'+(/^[.!?]/.test(post) ? ' to try' : ',')+post;
    }
    if(picked.length===1) post=post.replace(/^ on their way/,' on its way');
    return p.pre+'our '+jl(parts)+post;
  }
  function offerText(p){ return (p.t.slice(0,p.ss)+OFFER+p.t.slice(p.se).replace(/^[ \t]*/,' ')).replace(/ \n/g,'\n').replace(/ +$/,''); }
  function boxesOf(card){ return [...card.querySelectorAll('.draftwrap')].filter(b=>b.querySelector('.copy') && b.querySelector('pre')); }
  function put(bx, txt, html){ const cp=bx.querySelector('.copy'); if(cp.dataset.orig===undefined) cp.dataset.orig=cp.dataset.src||'';
    if(typeof setBox==='function') setBox(bx, txt, txt!==cp.dataset.orig, html||''); else { bx.querySelector('pre').textContent=txt; cp.dataset.src=txt; } }
  function run(card, pk, save){
    const picked=[...pk.querySelectorAll('.pchips input:checked')].map(i=>i.value), offer=pk.querySelector('.pofr').checked, links=pk.querySelector('.pofl').checked, st=pk.querySelector('.pstat');
    if(!picked.length && !offer){ st.textContent='Tick at least one product.'; return; }
    const mode=(pk.querySelector('.pmode input:checked')||{}).value||'all', msel=pk.querySelector('.pmainsel');
    const main = mode==='main' ? (picked.includes(msel.value) ? msel.value : picked[0]) : null;
    let done=0, n=0;
    boxesOf(card).forEach(bx=>{ const cp=bx.querySelector('.copy'); const base = cp.dataset.orig!==undefined ? cp.dataset.orig : (cp.dataset.src||''); n++;
      const p=parse(base); if(!p) return;
      const txt = offer ? offerText(p) : rebuild(p, picked, main);
      put(bx, txt, offer && links && typeof toHtml==='function' ? toHtml(txt) : ''); done++; });
    if(save!==false) store.set('prod:'+card.id, {p:picked, of:offer, ol:links, m:mode, mn:main});
    if(window.poRefresh) window.poRefresh(card);
    if(window.loveApply) window.loveApply(card);
    st.textContent = done ? 'Rewritten in '+done+' of '+n+' draft'+(n>1?'s':'')+'. Copy and Sent use the new text.' : 'No product sentence found in these drafts: edit by hand or ask Claude.';
  }
  document.querySelectorAll('article.card .ppick').forEach(pk=>{
    const card=pk.closest('article.card'), msel=pk.querySelector('.pmainsel');
    const fillMain=keep=>{ const p=[...pk.querySelectorAll('.pchips input:checked')].map(i=>i.value); const cur=keep||msel.value; msel.innerHTML='';
      p.forEach(n=>{ const o=document.createElement('option'); o.value=n; o.textContent=n; msel.appendChild(o); }); if(p.includes(cur)) msel.value=cur; };
    fillMain();
    pk.addEventListener('change',ev=>{ if(ev.target.matches('.pchips input')) fillMain(); });
    pk.querySelector('.pgo').addEventListener('click',()=>run(card, pk, true));
    pk.querySelector('.pundo').addEventListener('click',()=>{ boxesOf(card).forEach(bx=>{ const cp=bx.querySelector('.copy'); if(cp.dataset.orig!==undefined) put(bx, cp.dataset.orig, ''); });
      store.del('prod:'+card.id); const init=hits(boxesOf(card).map(b=>b.querySelector('.copy').dataset.src).join(' ')).map(x=>x.n);
      pk.querySelectorAll('.pchips input').forEach(i=>i.checked=init.includes(i.value)); pk.querySelector('.pofr').checked=false;
      pk.querySelector('.pmode input[value="all"]').checked=true; fillMain();
      if(window.poRefresh) window.poRefresh(card); if(window.loveApply) window.loveApply(card); pk.querySelector('.pstat').textContent='Back to the original draft.'; });
    const sv=store.get('prod:'+card.id);
    if(sv){ pk.querySelectorAll('.pchips input').forEach(i=>i.checked=(sv.p||[]).includes(i.value)); pk.querySelector('.pofr').checked=!!sv.of; pk.querySelector('.pofl').checked=sv.ol!==false;
      const mr=pk.querySelector('.pmode input[value="'+(sv.m||'all')+'"]'); if(mr) mr.checked=true; fillMain(sv.mn); run(card, pk, false); pk.open=true; }
  });
})();
// Personal line picker (the user 15 Nov): pick an option and it goes straight into the drafts (A, B and C); Copy and Sent
// use that text. A sentence starting "Also," is replaced; otherwise the line goes right after the opener sentence.
(function(){
  const INVL=["And once you've had a chance to try everything, I'd love to get you set up on the ambassador programme, no rush at all \u{1F49B}",
    "We'd love to have you as a Gloot ambassador! As soon as you share Gloot in a story or post and tag us at @glootgirl, I'll get you all set up with your own link, so you can start earning on every sale \u{1F49B}",
    "We'd love to have you as a Gloot ambassador! When you share Gloot as story or post, just tag us at @glootgirl and I'll get you all set up with your own link and code \u{1F49B}"];   // the user 27 Nov: 2nd + 3rd wording
  let INV=INVL[0];
  const HEAR="We'd love to hear what you think!", TOK='Creative Ideas', IDEAS='https://glootideas.pages.dev/';
  const esc=s=>(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  function sents(p){ const re=/.+?(?:[.!?](?:\s*:\))?|:\))(?=\s|$)|.+$/gs, out=[]; let m;
    while((m=re.exec(p))){ if(!m[0]){ re.lastIndex++; continue; } out.push({s:m.index, e:m.index+m[0].length, t:m[0]}); } return out; }
  const HEARRX=/love to hear what you think/i, SIGN=/^(?:Best|Chat soon|Warm regards|Lots of love|Speak soon),?\n/;
  function withLine(base, line, opEnd, pos){
    const paras=base.split('\n\n'); let off=0;
    for(const p of paras){
      for(const x of sents(p)){ const lead=x.t.length-x.t.trimStart().length;
        if(/^Also,/.test(x.t.trimStart())) return base.slice(0, off+x.s+lead)+line+base.slice(off+x.e); }
      off+=p.length+2; }
    if(pos==='para'){      // its own paragraph, just before the closing line ("...love to hear what you think"), else before the sign-off
      let k=paras.findIndex(p=>HEARRX.test(p)); if(k<1) k=paras.findIndex((p,i)=>i>0 && SIGN.test(p+'\n'));
      if(k<1) k=paras.length;
      return paras.slice(0,k).concat([line], paras.slice(k)).join('\n\n');
    }
    let at=opEnd;
    if(at==null){ if(paras.length<2) return base; const ss=sents(paras[1]); if(!ss.length) return base; at=paras[0].length+2+ss[0].e; }
    return base.slice(0,at)+' '+line+base.slice(at);
  }
  // ambassador invite line = its own paragraph (the user 19 Nov: it was glued under "...love to hear what you think!"):
  // right after the "love to hear what you think" paragraph, else just before the sign-off
  function withInvite(t){
    INVL.forEach(x=>{ if(x!==INV && t.includes(x)) t=t.split('\n\n').filter(p=>p.trim()!==x).join('\n\n'); });   // never both wordings
    if(t.includes(INV)) return t;
    const paras=t.split('\n\n');
    let k=paras.findIndex(p=>HEARRX.test(p));
    if(k>=0) k++;
    else { k=paras.findIndex((p,i)=>i>0 && /^(?:So grateful|I'm so excited|I'm genuinely so excited|Can't wait|Honestly can't wait)/i.test(p.trimStart()));   // before a closing line
      if(k<1) k=paras.findIndex((p,i)=>i>0 && SIGN.test(p.trimStart()+'\n')); if(k<1) k=paras.length; }
    return paras.slice(0,k).concat([INV], paras.slice(k)).join('\n\n');
  }
  window.poWithLine=(t,line,pos)=>withLine(t,line,null,pos);
  window.poRefresh=card=>{ if(card.querySelector(':scope > .popts')){ rebase(card); apply(card, true); } };   // after "Change products"
  function boxes(card){ return [...card.querySelectorAll('.draftwrap')].filter(b=>b.querySelector('.copy') && b.querySelector('pre')); }
  function rebase(card){ boxes(card).forEach(bx=>{ bx._poBase=bx.querySelector('.copy').dataset.src||''; }); }
  function apply(card, quiet){
    const box=card.querySelector(':scope > .popts'); if(!box || box.hidden) return;
    const ib=box.querySelector('.poinv');
    const r=box.querySelector('input[type=radio]:checked'), inv=!!(ib && ib.checked), st=box.querySelector('.post');
    const iw=box.querySelector('.poinvsel'); INV=INVL[iw ? (+iw.value||0) : 0]; if(iw) iw.disabled=!inv;
    const line = r && r.value!=='none' ? r.dataset.line : null;
    const ps=box.querySelector('.poposel'), pos=ps ? ps.value : 'para';
    let placed=0, n=0, opener=null;
    if(card.classList.contains('pc') && window.pcRender){      // posted invites: the card's own render() builds the text (links, code, opener)
      card._po={line:line, pos:pos}; window.pcRender(card);
      boxes(card).forEach(bx=>{ n++; const t=bx.querySelector('.copy').dataset.src||''; if(line!==null && t.includes(line)) placed++;
        const l=bx.querySelector('.vlbl'); if(l && line!==null && t.includes(line)){ const s=document.createElement('span'); s.className='edited-tag po-tag'; s.textContent='· personal line '+(+r.value+1); l.appendChild(s); } });
      opener = card._op || null;
    } else
    boxes(card).forEach(bx=>{ const cp=bx.querySelector('.copy'), pre=bx.querySelector('pre'); n++;
      if(bx._poBase===undefined) bx._poBase=cp.dataset.src||'';
      // the text as the server wrote it (the local app compares against this to spot a rewritten draft)
      if(cp.dataset.orig===undefined) cp.dataset.orig = bx.dataset.op!==undefined && bx.dataset.pre!==undefined ? bx.dataset.pre+bx.dataset.op+(bx.dataset.post||'') : bx._poBase;
      const base=bx._poBase; let t=base, opEnd=null;
      if(bx.dataset.op!==undefined && base.startsWith(bx.dataset.pre||'') && base.endsWith(bx.dataset.post||'')){
        opEnd=base.length-(bx.dataset.post||'').length; opener=base.slice((bx.dataset.pre||'').length, opEnd);
        while(opEnd>0 && base[opEnd-1]===' ') opEnd--;                  // an inserted starting line ends with a space
        opener=opener.trim(); if(!opener){ opEnd=null; opener=null; } }   // no opener at all: after the first sentence, as before
      if(line!==null && bx.dataset.box!=='D'){ t=withLine(base, line, opEnd, pos); if(t!==base) placed++; }   // D opens with its own personal line
      else if(line!==null) n--;
      if(inv) t=withInvite(t);
      cp.dataset.src=t;
      if(t.includes(TOK)) pre.innerHTML=esc(t).split(TOK).join('<a class="idl" href="'+IDEAS+'" target="_blank" rel="noopener">'+TOK+'</a>'); else pre.textContent=t;
      const l=bx.querySelector('.vlbl'); if(l){ const old=l.querySelector('.po-tag'); if(old) old.remove();
        const bits=[line!==null && t!==base ? 'personal line '+(+r.value+1) : '', inv ? 'invite line' : ''].filter(Boolean);
        if(bits.length){ const s=document.createElement('span'); s.className='edited-tag po-tag'; s.textContent='· '+bits.join(', '); l.appendChild(s); } }
    });
    if(window.loveApply) window.loveApply(card);   // love line is always the last step (the user 17 Nov)
    card.dataset.poPick=JSON.stringify({option: line===null ? null : +r.value, line: line, position: line===null ? null : pos, invite: inv, opener: opener});
    LS.set('ppick:'+card.dataset.h, {v: r ? r.value : 'none', inv: inv});
    if(!n){ st.textContent = line===null ? '' : 'No draft on this card yet.'; }
    else if(!quiet || line!==null || inv) st.textContent = (line===null ? 'No personal line: drafts as written' : placed===n ? 'In all '+n+' draft'+(n>1?'s':'') : 'In '+placed+' of '+n+' drafts')
      + (inv ? ' · invite line added' : '') + '. Copy and Sent use this text.';
  }
  document.querySelectorAll('article.card > .popts').forEach(box=>{
    const card=box.closest('article.card'), radios=[...box.querySelectorAll('input[type=radio]')], saved=LS.get('ppick:'+card.dataset.h);
    let pick = saved && radios.find(x=>x.value===String(saved.v) && !x.disabled); if(!pick) pick=radios.find(x=>!x.disabled);     // first UNUSED option by default
    if(pick) pick.checked=true;
    if(saved && saved.inv && box.querySelector('.poinv')) box.querySelector('.poinv').checked=true;
    const iws=box.querySelector('.poinvsel'); if(iws){ const w=LS.get('pinvw'); if(w==='0' || w==='1' || w==='2') iws.value=w; }   // wording: one choice for every card
    const ps=box.querySelector('.poposel'); if(ps){ const gp=LS.get('ppos'); if(gp==='open' || gp==='para') ps.value=gp; }
    apply(card, true);
    box.addEventListener('change',ev=>{
      if(ev.target.classList.contains('poinvsel')){     // invite wording: one choice for every card, remembered (27 Nov)
        LS.set('pinvw', ev.target.value);
        document.querySelectorAll('article.card > .popts').forEach(b=>{ const s=b.querySelector('.poinvsel'); if(s && b!==box){ s.value=ev.target.value; if(b.querySelector('.poinv') && b.querySelector('.poinv').checked) apply(b.closest('article.card'), true); } });
      }
      if(ev.target.classList.contains('poposel')){      // where the line goes: one choice for every card, remembered
        LS.set('ppos', ev.target.value);
        document.querySelectorAll('article.card > .popts').forEach(b=>{ const s=b.querySelector('.poposel'); if(s && b!==box){ s.value=ev.target.value; apply(b.closest('article.card'), true); } });
      }
      apply(card); });
  });
  // the Starting line picker rewrites the drafts: take its result as the new base, then put the picked line back in
  // (only on the events where that picker has just rewritten the boxes, so the base never contains our own line)
  const again=ev=>{ const t=ev.target; if(!t || !t.closest || !t.closest(ev.type==='change' ? '.opsel' : '.opcustom')) return;
    const c=t.closest('article.card'); if(c && c.querySelector(':scope > .popts') && c.querySelector('.opsel')){ rebase(c); apply(c, true); } };
  document.addEventListener('change', again); document.addEventListener('input', again);
  document.addEventListener('click', ev=>{ if(!ev.target.closest || !ev.target.closest('#opallbtn')) return;
    document.querySelectorAll('article.card[id^="f-"] > .popts').forEach(b=>{ const c=b.closest('article.card'); if(c.querySelector('.opsel')){ rebase(c); apply(c, true); } }); });
})();
// Love line (the user 17 Nov, In conversation / Reached out): one checkbox puts this line into every draft (A/B/C) as its own
// paragraph before the closing paragraph; unticking takes it (or an existing "show you some love" sentence) out.
// Runs as the LAST step after the personal line and Change products pickers, so all three combine.
(function(){
  const LINE=__LOVE_LINE__, RX=/show you some love/i;
  const CLOSE=/^(?:I'm so excited|I'm genuinely so excited|Can't wait|Honestly can't wait)/i, SIGN=/^(?:Best|Chat soon|Warm regards|Lots of love|Speak soon),?\n/;
  const TOK='Creative Ideas', IDEAS='https://glootideas.pages.dev/';
  const esc=s=>(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  function boxes(card){ return [...card.querySelectorAll('.draftwrap')].filter(b=>b.querySelector('.copy') && b.querySelector('pre')); }
  function add(t){
    if(RX.test(t)) return t;
    const paras=t.split('\n\n');
    let k=paras.findIndex((p,i)=>i>0 && CLOSE.test(p.trimStart()));
    if(k<1) k=paras.findIndex((p,i)=>i>0 && SIGN.test(p.trimStart()+'\n'));
    if(k<1) k=paras.length;
    return paras.slice(0,k).concat([LINE], paras.slice(k)).join('\n\n');
  }
  function strip(t){
    if(!RX.test(t)) return t;
    const out=[];
    t.split('\n\n').forEach(p=>{
      if(!RX.test(p)){ out.push(p); return; }
      let q=p.split(LINE).join('');
      if(RX.test(q)){ const re=/[^.!?\n]*?(?:[.!?](?:\s*:\))?|:\))(?=\s|$)|[^\n]+$/g; let m, keep='';
        let last=0; while((m=re.exec(q))){ if(!m[0]){ re.lastIndex++; continue; } keep+=q.slice(last,m.index); if(!RX.test(m[0])) keep+=m[0]; last=m.index+m[0].length; }
        q=keep+q.slice(last); }
      q=q.split('\n').map(l=>l.replace(/[ \t]{2,}/g,' ').trim()).filter((l,i,a)=>l || a.length===1).join('\n');
      if(q.trim()) out.push(q);
    });
    return out.join('\n\n');
  }
  window.loveApply=card=>{
    const lb=card.querySelector('.lovebox'); if(!lb) return;
    const on=lb.querySelector('.lovechk').checked; let n=0, k=0;
    boxes(card).forEach(bx=>{ const cp=bx.querySelector('.copy'), pre=bx.querySelector('pre'); n++;
      if(cp.dataset.orig===undefined) cp.dataset.orig=cp.dataset.src||'';
      const t0=cp.dataset.src||'', t=on ? add(t0) : strip(t0);
      if(on && RX.test(t)) k++;
      if(t===t0) return;
      cp.dataset.src=t;
      if(bx.dataset.html && typeof toHtml==='function'){ bx.dataset.html=toHtml(t); pre.innerHTML=bx.dataset.html; }
      else if(t.includes(TOK)) pre.innerHTML=esc(t).split(TOK).join('<a class="idl" href="'+IDEAS+'" target="_blank" rel="noopener">'+TOK+'</a>');
      else pre.textContent=t;
    });
    const st=lb.querySelector('.lovest');
    if(st) st.textContent = on ? (n ? 'Love line in '+k+' of '+n+' draft'+(n>1?'s':'')+'. Copy and Sent use this text.' : '') : '';
  };
  document.querySelectorAll('article.card .lovebox').forEach(lb=>{
    const card=lb.closest('article.card'), cb=lb.querySelector('.lovechk'), sv=LS.get('love:'+card.dataset.h);
    boxes(card).forEach(bx=>{ const cp=bx.querySelector('.copy'); if(cp.dataset.orig===undefined) cp.dataset.orig=cp.dataset.src||''; });
    if(sv===true || sv===false) cb.checked=sv;
    window.loveApply(card);
    cb.addEventListener('change',()=>{ LS.set('love:'+card.dataset.h, cb.checked); window.loveApply(card); });
  });
})();
// Creative Ideas line (the user 18 Nov, Onboarded cards: She wrote / Follow-ups): tick box, one wording (19 Nov). Ticked = the line is its
// own paragraph just before the sign-off in every draft (A/B/C), "here" linked to the ideas site; Copy and Sent use that text.
// Runs after the personal line / Starting line pickers (hooked onto loveApply, which they call last).
(function(){
  const LINES=__IDEAS_LINES__, OLD=__IDEAS_OLD__, IDEAS='https://glootideas.pages.dev/', TOK='Creative Ideas';
  const SIGN=/^(?:Best|Chat soon|Warm regards|Lots of love|Speak soon),?\n/;
  const esc=s=>(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  window.idHas=t=>LINES.some(l=>t.includes(l)) || /glootideas\.pages\.dev/i.test(t||'');
  // Bare ideas-site URL in a draft (24 Nov): "...story ideas here: https://glootideas.pages.dev" -> "here" is the link and
  // the colon + URL go (also "here if you'd like some inspiration: <url>", "here (<url>)"); "Creative Ideas page: <url>" -> the
  // URL goes; any other bare URL -> "Creative Ideas page" as the link. Escaped html in/out; a URL already inside a link (href or
  // link text) is left alone. Only the html changes: text/plain on the clipboard and the Sent text keep the URL.
  window.idUrlLink=(h,cls)=>{ if(!/glootideas\.pages\.dev/i.test(h)) return h;
    const href=p=>'https://glootideas.pages.dev'+(p && p!=='/' ? p : '/');
    const A=(t,p)=>'<a'+(cls?' class="'+cls+'"':'')+' href="'+href(p)+'"'+(cls?' target="_blank" rel="noopener"':'')+'>'+t+'</a>';
    const close=(op,cl)=>cl && !op ? ')' : '';
    h=h.replace(/(Creative Ideas(?:<\/a>)?(?: page| website| site)?)\s*:?\s*(\()?(?:https?:\/\/)?(?:www\.)?glootideas\.pages\.dev(\/[\w\-\/]*)?(\))?(?![^<]*<\/a>)/g,
      (m,lead,op,p,cl)=>(lead.includes('</a>') ? lead : A(lead,p))+close(op,cl));
    h=h.replace(/\b(here)\b((?:(?!\bhere\b)[^\n.!?<>])*?)\s*[:\u2013\u2014-]?\s*(\()?(?:https?:\/\/)?(?:www\.)?glootideas\.pages\.dev(\/[\w\-\/]*)?(\))?(?![^<]*<\/a>)/gi,
      (m,w,mid,op,p,cl)=>A(w,p)+mid.replace(/\s+$/,'')+close(op,cl));
    return h.replace(/(?<![\w"'=\/.@-])(\()?(?:https?:\/\/)?(?:www\.)?glootideas\.pages\.dev(\/[\w\-\/]*)?(\))?(?![^<]*<\/a>)/gi,
      (m,op,p,cl)=>(op||'')+A('Creative Ideas page',p)+(cl||'')); };
  // escaped html in, the Creative Ideas line's "here" turned into a link (cls '' = plain link for the clipboard)
  window.idLink=(h,cls)=>{ LINES.forEach(l=>{ const x=esc(l); if(h.includes(x)) h=h.split(x).join(x.replace(/\bhere\b/,'<a'+(cls?' class="'+cls+'"':'')+' href="'+IDEAS+'"'+(cls?' target="_blank" rel="noopener"':'')+'>here</a>')); }); return window.idUrlLink(h,cls); };
  function boxes(card){ return [...card.querySelectorAll('.draftwrap')].filter(b=>b.querySelector('.copy') && b.querySelector('pre')); }
  function strip(t){ return t.split('\n\n').filter(p=>!LINES.includes(p.trim()) && !OLD.includes(p.trim())).join('\n\n'); }
  function add(t, line){ const paras=t.split('\n\n'); let k=paras.findIndex((p,i)=>i>0 && SIGN.test(p.trimStart()+'\n')); if(k<1) k=paras.length;
    return paras.slice(0,k).concat([line], paras.slice(k)).join('\n\n'); }
  function apply(card){
    const ib=card.querySelector('.idbox'); if(!ib) return;
    const on=ib.querySelector('.idchk').checked, line=LINES[0]; let n=0;
    boxes(card).forEach(bx=>{ const cp=bx.querySelector('.copy'), pre=bx.querySelector('pre');
      if(cp.dataset.orig===undefined) cp.dataset.orig = bx.dataset.op!==undefined && bx.dataset.pre!==undefined ? bx.dataset.pre+bx.dataset.op+(bx.dataset.post||'') : (cp.dataset.src||'');
      const t0=cp.dataset.src||''; let t=strip(t0); if(on){ t=add(t, line); n++; }
      if(t===t0) return;
      cp.dataset.src=t;
      let h=esc(t); if(t.includes(TOK)) h=h.split(TOK).join('<a class="idl" href="'+IDEAS+'" target="_blank" rel="noopener">'+TOK+'</a>');
      if(on) h=window.idLink(h, 'idl');
      if(h!==esc(t)) pre.innerHTML=h; else pre.textContent=t;
    });
    const st=ib.querySelector('.idst'); if(st) st.textContent = on ? 'Creative Ideas line in '+n+' draft'+(n===1?'':'s')+', before the sign-off. Copy and Sent use this text.' : '';
  }
  const prev=window.loveApply;
  window.loveApply=card=>{ if(prev) prev(card); apply(card); };
  document.querySelectorAll('article.card .idbox').forEach(ib=>{
    const card=ib.closest('article.card'), cb=ib.querySelector('.idchk'), sv=LS.get('ideas:'+card.dataset.h);
    if(sv && typeof sv==='object') cb.checked=!!sv.on;   // an old saved wording choice (v) is ignored: one wording now
    if(cb.checked) apply(card);
    const save=()=>{ LS.set('ideas:'+card.dataset.h, {on:cb.checked}); apply(card); };
    cb.addEventListener('change', save);
  });
  // the Starting line picker rebuilds the text (also on cards without a personal-line box): put the line back
  const again=ev=>{ const t=ev.target; if(!t || !t.closest) return;
    if(ev.type==='click' ? t.closest('#opallbtn') : t.closest(ev.type==='change' ? '.opsel' : '.opcustom'))
      (ev.type==='click' ? [...document.querySelectorAll('article.card[id^="f-"] .idbox')].map(b=>b.closest('article.card')) : [t.closest('article.card')]).forEach(c=>{ if(c) apply(c); }); };
  document.addEventListener('change', again); document.addEventListener('input', again); document.addEventListener('click', again);
})();
// Creative Ideas line picker (the user 19 Nov, In conversation / Reached out): No line, or 1 of 3 wordings with "here" linked to
// the ideas site. A picked line takes the place of the "share and tag us" sentence (we skip asking for tagging); with no such
// sentence it is its own paragraph before the closing line. No line puts the draft back exactly. Ready-to-ship cards
// (/api/ready_ship) default to wording 1. Runs as the very last step (wraps loveApply, which every picker calls last).
(function(){
  const LINES=__CI_LINES__, IDEAS='https://glootideas.pages.dev/', TOK='Creative Ideas', TAG=/share and tag us/i;
  const CLOSE=/^(?:I'm so excited|I'm genuinely so excited|Can't wait|Honestly can't wait)/i, SIGN=/^(?:Best|Chat soon|Warm regards|Lots of love|Speak soon),?\n/;
  const esc=s=>(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  const mine=t=>LINES.find(l=>t.includes(l));
  window.ciHas=t=>!!mine(t||'');
  const pHas=window.idHas, pLink=window.idLink;
  window.idHas=t=>window.ciHas(t) || !!(pHas && pHas(t));
  window.idLink=(h,cls)=>{ if(pLink) h=pLink(h,cls);
    LINES.forEach(l=>{ const x=esc(l); if(h.includes(x)) h=h.split(x).join(x.replace(/\bhere\b/,'<a'+(cls?' class="'+cls+'"':'')+' href="'+IDEAS+'"'+(cls?' target="_blank" rel="noopener"':'')+'>here</a>')); }); return h; };
  function boxes(card){ return [...card.querySelectorAll('.draftwrap')].filter(b=>b.querySelector('.copy') && b.querySelector('pre')); }
  // take our line out: the replaced sentence goes back in its place, or the inserted paragraph is removed
  function unput(bx, t){ const l=mine(t); if(!l) return t;
    const was=bx.dataset.ciWas||'';
    if(was) return t.replace(l, was);
    return t.split('\n\n').filter(p=>p.trim()!==l).join('\n\n'); }
  // Posted stage (19 Nov): the "Creative Ideas" sentence is replaced first, then "share and tag us", else its own
  // paragraph before the closing lines ("So grateful to have you as part of Gloot now." stays last before the sign-off)
  const IDEA=/Creative Ideas/, GRAT=/^So grateful/i;
  function swapSent(paras, RX, line){
    for(let i=0;i<paras.length;i++){ const p=paras[i]; if(!RX.test(p)) continue;
      const re=/[^.!?\n]*?(?:[.!?](?:\s*:\))?|:\))(?=\s|$)|[^\n]+$/g; let m;
      while((m=re.exec(p))){ if(!m[0]){ re.lastIndex++; continue; }
        if(RX.test(m[0])){ const lead=m[0].match(/^\s*/)[0].length, s=m[0].slice(lead);
          paras[i]=p.slice(0,m.index+lead)+line+p.slice(m.index+m[0].length); return s; } } }
    return null; }
  function postedPut(t, line){ const paras=t.split('\n\n');
    let was=swapSent(paras, IDEA, line); if(was===null) was=swapSent(paras, TAG, line);
    if(was!==null) return {t:paras.join('\n\n'), was:was};
    let k=paras.findIndex((p,i)=>i>0 && (GRAT.test(p.trimStart()) || CLOSE.test(p.trimStart())));
    if(k<1) k=paras.findIndex((p,i)=>i>0 && SIGN.test(p.trimStart()+'\n'));
    if(k<1) k=paras.length;
    return {t:paras.slice(0,k).concat([line], paras.slice(k)).join('\n\n'), was:''}; }
  window.ciPcPut=(t, line)=>postedPut(t, line).t;     // invite cards: their own render() rebuilds from the raw text every time
  const isPosted=card=>card.classList.contains('pc') || card.dataset.ciPosted==='1';
  function put(bx, t, line){
    if(isPosted(bx.closest('article.card'))){ const r=postedPut(t, line); bx.dataset.ciWas=r.was; return r.t; }
    const paras=t.split('\n\n');
    for(let i=0;i<paras.length;i++){ const p=paras[i]; if(!TAG.test(p)) continue;
      const re=/[^.!?\n]*?(?:[.!?](?:\s*:\))?|:\))(?=\s|$)|[^\n]+$/g; let m;
      while((m=re.exec(p))){ if(!m[0]){ re.lastIndex++; continue; }
        if(TAG.test(m[0])){ const lead=m[0].match(/^\s*/)[0].length, s=m[0].slice(lead);
          paras[i]=p.slice(0,m.index+lead)+line+p.slice(m.index+m[0].length); bx.dataset.ciWas=s; return paras.join('\n\n'); } } }
    bx.dataset.ciWas='';
    let k=paras.findIndex((p,i)=>i>0 && CLOSE.test(p.trimStart()));
    if(k<1) k=paras.findIndex((p,i)=>i>0 && SIGN.test(p.trimStart()+'\n'));
    if(k<1) k=paras.length;
    return paras.slice(0,k).concat([line], paras.slice(k)).join('\n\n');
  }
  function render(bx, t){ const pre=bx.querySelector('pre');
    if(bx.dataset.html && typeof toHtml==='function'){ const h=window.idLink(toHtml(t),'idl'); bx.dataset.html=h; pre.innerHTML=h; return; }
    let h=esc(t); if(t.includes(TOK)) h=h.split(TOK).join('<a class="idl" href="'+IDEAS+'" target="_blank" rel="noopener">'+TOK+'</a>');
    h=window.idLink(h,'idl');
    if(h!==esc(t)) pre.innerHTML=h; else pre.textContent=t; }
  const prev=window.loveApply;
  window.loveApply=card=>{
    const cb=card.querySelector('.cibox');
    if(!cb || cb.hidden || card.classList.contains('pc')){ if(prev) prev(card); return; }
    const v=+cb.querySelector('.cisel').value||0, line=LINES[v-1]||null, bx=boxes(card), before=bx.map(b=>b.querySelector('.copy').dataset.src||'');
    bx.forEach(b=>{ const cp=b.querySelector('.copy'); if(cp.dataset.orig===undefined) cp.dataset.orig=cp.dataset.src||''; cp.dataset.src=unput(b, cp.dataset.src||''); });
    if(prev) prev(card);
    let n=0, rep=0;
    bx.forEach((b,i)=>{ const cp=b.querySelector('.copy'); let t=cp.dataset.src||'', t1=t;
      if(line){ t=put(b, t, line); n++; if(b.dataset.ciWas) rep++; }
      cp.dataset.src=t;
      if(t!==before[i] || t!==t1 || line) render(b, t); });
    const st=cb.querySelector('.cist');
    if(st) st.textContent = line ? 'Creative Ideas line in '+n+' draft'+(n===1?'':'s')+(rep ? (isPosted(card) ? ' (replaces a sentence'+(rep<n ? ' in '+rep : '')+')' : ' (tag us line taken out'+(rep<n ? ' in '+rep : '')+')') : ', before the closing line')+'. Copy and Sent use this text.' : '';
  };
  // Posted invite cards (19 Nov): No line by default; the pick goes through the card's own render (opener, invite
  // line, personal line, code, dashboard link all stay), remembered per card
  document.querySelectorAll('article.card.pc .cibox').forEach(cb=>{
    const card=cb.closest('article.card'), sel=cb.querySelector('.cisel'), k='pciline:'+card.dataset.h;
    const go=()=>{ card._ci=LINES[(+sel.value||0)-1]||null;
      if(card.querySelector(':scope > .popts') && window.poRefresh) window.poRefresh(card); else if(window.pcRender) window.pcRender(card);
      const bx=boxes(card), n=card._ci ? bx.filter(b=>(b.querySelector('.copy').dataset.src||'').includes(card._ci)).length : 0;
      const st=cb.querySelector('.cist'); if(st) st.textContent = card._ci ? 'Creative Ideas line in '+n+' draft'+(n===1?'':'s')+'. Copy and Sent use this text.' : ''; };
    const sv=LS.get(k); if(['1','2','3'].includes(String(sv))){ sel.value=String(sv); go(); }
    sel.addEventListener('change',()=>{ LS.set(k, sel.value); go(); }); });
  // "She wrote" cards whose Saral stage is Posted (placed by the local app): Posted rules, No line by default, and the
  // Onboarded tick box is not used there
  window.ciPostedOn=card=>{ const cb=card.querySelector('.cibox'); if(!cb || card.classList.contains('pc')) return;
    card.dataset.ciPosted='1'; cb.hidden=false;
    const ib=card.querySelector('.idbox'); if(ib){ ib.hidden=true; const ic=ib.querySelector('.idchk'); if(ic) ic.checked=false; }
    if(card.dataset.ciDefault==='1' && card.dataset.ciSaved!=='1'){ cb.querySelector('.cisel').value='0'; delete card.dataset.ciDefault; }
    window.loveApply(card); };
  const cards=[...document.querySelectorAll('article.card .cibox')].map(c=>c.closest('article.card')).filter(c=>!c.classList.contains('pc'));
  cards.forEach(card=>{ const sel=card.querySelector('.cisel'), sv=LS.get('ciline:'+card.dataset.h);
    if(['0','1','2','3'].includes(String(sv))){ sel.value=String(sv); card.dataset.ciSaved='1'; if(sv!=='0' && sv!==0) window.loveApply(card); }
    sel.addEventListener('change',()=>{ LS.set('ciline:'+card.dataset.h, sel.value); card.dataset.ciSaved='1'; window.loveApply(card); }); });
  // Ready to ship (details complete): wording 1 by default, unless he already chose for this card
  window.__rqShipP=fetch('/api/ready_ship',{cache:'no-store'}).then(r=>r.ok ? r.json() : {}).catch(()=>({}));
  window.__rqShipP.then(ship=>{ cards.forEach(card=>{ if(card.dataset.ciSaved==='1' || card.dataset.ciPosted==='1' || card.querySelector('.cibox').hidden || !ship || !ship[card.id]) return;
    card.querySelector('.cisel').value='1'; card.dataset.ciDefault='1'; window.loveApply(card); }); });
})();
// VIP marker (the user 16 Nov): any draft whose text mentions VIP gets a red bar + "VIP" badge, the word is highlighted
// on screen, and the card header gets a red VIP chip. Display only: Copy / Sent text is never changed.
(function(){
  const RX=/\bVIP\b/;
  function markPre(pre){
    const w=document.createTreeWalker(pre, NodeFilter.SHOW_TEXT); const hits=[]; let n;
    while((n=w.nextNode())){ if(RX.test(n.nodeValue) && !(n.parentElement && n.parentElement.classList.contains('vipw'))) hits.push(n); }
    hits.forEach(t=>{ const parts=t.nodeValue.split(/(\bVIP\b)/); const f=document.createDocumentFragment();
      parts.forEach(x=>{ if(x==='VIP'){ const m=document.createElement('mark'); m.className='vipw'; m.textContent='VIP'; f.appendChild(m); } else if(x) f.appendChild(document.createTextNode(x)); });
      t.parentNode.replaceChild(f, t); });
  }
  function check(bx){
    const cp=bx.querySelector('.copy'), pre=bx.querySelector('pre'); if(!cp || !pre) return;
    const vip=RX.test(cp.dataset.src||'');
    bx.classList.toggle('is-vip', vip);
    const l=bx.querySelector('.vlbl'); let tag=l && l.querySelector('.vip-tag');
    if(vip && l && !tag){ tag=document.createElement('span'); tag.className='vip-tag'; tag.textContent='VIP'; l.prepend(tag); }
    if(!vip && tag) tag.remove();
    if(vip) markPre(pre);
    const card=bx.closest('article.card'); if(!card) return;
    const any=[...card.querySelectorAll('.draftwrap')].some(b=>b.classList.contains('is-vip'));
    const tags=card.querySelector('header .tags') || card.querySelector('header'); let chip=card.querySelector('header .vip-chip');
    if(any && tags && !chip){ chip=document.createElement('span'); chip.className='chip vip-chip'; chip.textContent='VIP'; chip.title='A draft on this card offers VIP'; tags.prepend(chip); }
    if(!any && chip) chip.remove();
  }
  const all=()=>document.querySelectorAll('article.card .draftwrap').forEach(check);
  all();
  let busy=false;
  new MutationObserver(ms=>{ if(busy) return; busy=true;
    const seen=new Set(); ms.forEach(m=>{ const bx=(m.target.nodeType===1?m.target:m.target.parentElement); const w=bx && bx.closest && bx.closest('.draftwrap'); if(w) seen.add(w); });
    seen.forEach(check); busy=false; })
    .observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['data-src']});
})();
// Ideas-site URL on screen (24 Nov): a draft with "...here: https://glootideas.pages.dev" shows "here" as the link (as Copy
// sends it). Display only; the draft text (Copy text/plain, Sent) is unchanged. Re-applied after any picker re-renders a draft.
(function(){
  if(!window.idUrlLink) return;
  const fix=pre=>{ const h=pre.innerHTML; if(!/glootideas\.pages\.dev/i.test(h)) return; const h2=window.idUrlLink(h,'idl'); if(h2!==h) pre.innerHTML=h2; };
  document.querySelectorAll('article.card .draftwrap pre').forEach(fix);
  const todo=new Set(); let q=false;
  new MutationObserver(ms=>{ ms.forEach(m=>{ const n=m.target.nodeType===1 ? m.target : m.target.parentElement;
      const p=n && n.closest && n.closest('.draftwrap pre'); if(p) todo.add(p);
      m.addedNodes && m.addedNodes.forEach(a=>{ if(a.nodeType===1 && a.querySelectorAll) a.querySelectorAll('.draftwrap pre').forEach(x=>todo.add(x)); }); });
    if(todo.size && !q){ q=true; setTimeout(()=>{ q=false; const l=[...todo]; todo.clear(); l.forEach(fix); }, 0); } })
    .observe(document.body,{subtree:true,childList:true,characterData:true});
})();
</script>"""


IDEAS_SCRIPT = ("Hi [Name],\n\n"
    "Thank you so much for your patience! Here are some Creative Ideas for you to get started, and I'll keep adding more as I come across them :)\n\n"
    "If you have any questions, let me know!\n\nBest,\nGigi")
IDEAS_VARIANTS = [
    ("If we promised ideas earlier (she said yes and has been waiting)", "Keep \"Thank you so much for your patience!\""),
    ("If she said yes just now (no wait)", "Start with \"Thank you so much!\" instead"),
    ("If she posted Gloot content since our last email", "Add one line after the first sentence, e.g. \"And thank you for sharing Gloot again, [what she showed] looked so good :)\""),
]
IDEAS_LBL = {"sent": "Sent", "card waiting": "Card waiting", "no": "Not sent"}
# Line pickers for the ambassador ideas email (15 Nov: several line options).
AMB_OPENERS = ["Thank you so much for your patience!", "Hope you are enjoying your weekend.", "Hope you're having a lovely week!", "Thank you so much!", "I'm so excited to work with you!",
               "We're so excited to have you on the team!", "So happy to have you as part of Gloot!",
               ]
AMB_IDEAS = ["Here are some Creative Ideas for you to get started, and I'll keep adding more as I come across them :)",
             "I've put together some Creative Ideas for you to explore and I'll keep adding more as I come across them :)"]
AMB_EXTRAS = ["", "And thank you for sharing Gloot again, it looked so good :)", "I can't wait to see everything you create :)",
              "I love how you've been sharing Gloot with your followers :)"]
AMB_CLOSERS = ["If you have any questions, let me know!",
               "So grateful to have you as part of Gloot now. If you have any questions please feel free to let me know.",
               "So grateful for our partnership. If you have any questions please feel free to let me know.", "Can't wait to see what you create!",
               "So grateful to have you as part of Gloot now."]
AMB_B = ("Hi [Name],\n\nHope you are enjoying your weekend.\n\n"
         "I've put together some Creative Ideas for you to explore and I'll keep adding more as I come across them :)\n\n"
         "So grateful to have you as part of Gloot now. If you have any questions please feel free to let me know.\n\nBest,\nGigi")
AMB_JS = """<script>
(function(){
  const w=document.getElementById('ambdw'); if(!w) return;
  const pre=w.querySelector('pre'), cp=w.querySelector('.copy'), q=id=>document.getElementById(id);
  const TOK='Creative Ideas', URL='https://glootideas.pages.dev/';
  const esc=s=>(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  function build(){
    const n=(q('ambname').value||'').trim()||'[Name]', o=q('ambop').value, x=q('ambex').value, c=q('ambcl').value, i=q('ambid').value;
    const t='Hi '+n+',\\n\\n'+o+(x?' '+x:'')+'\\n\\n'+i+'\\n\\n'+c+'\\n\\nBest,\\nGigi';
    const b2='Hi '+n+',\\n\\nHope you are enjoying your weekend.\\n\\nI\\'ve put together some Creative Ideas for you to explore and I\\'ll keep adding more as I come across them :)\\n\\nSo grateful to have you as part of Gloot now. If you have any questions please feel free to let me know.\\n\\nBest,\\nGigi';
    const w2=document.getElementById('ambdw2'); if(w2){ const p2=w2.querySelector('pre'), c2=w2.querySelector('.copy'); c2.dataset.src=b2;
      p2.innerHTML=esc(b2).split(TOK).join('<a class="idl" href="'+URL+'" target="_blank" rel="noopener">'+TOK+'</a>'); }
    cp.dataset.src=t; pre.innerHTML=esc(t).split(TOK).join('<a class="idl" href="'+URL+'" target="_blank" rel="noopener">'+TOK+'</a>');
  }
  ['ambname','ambop','ambex','ambid','ambcl'].forEach(id=>{ const el=q(id); el.addEventListener('input',build); el.addEventListener('change',build); });
  document.querySelectorAll('button.ambuse').forEach(b=>b.addEventListener('click',()=>{ q('ambname').value=b.dataset.n; build(); w.scrollIntoView({block:'center'}); }));
  build();
})();
</script>"""


def amb_section(ams):
    """Ambassadors tab (the user 15 Nov): everyone we sent a dashboard link, with a direct link to her Saral thread,
    plus the ideas email script at the top."""
    rows = []
    for a in ams:
        ig = f'https://www.instagram.com/{a["handle"]}/'
        th = (f'<a href="{e(a["thread"], quote=True)}" target="_blank" rel="noopener">Open thread</a>' if a["thread"] else "—")
        pr = (f' · <a href="{e(a["profile"], quote=True)}" target="_blank" rel="noopener">Profile</a>' if a.get("profile") else "")
        st = a["status"].replace("affiliate_", "")
        rows.append(f'<tr id="a-{re.sub(r"[^a-zA-Z0-9_-]", "_", a["handle"])}"><td>{e(a["name"])}</td><td><a href="{ig}" target="_blank" rel="noopener">@{e(a["handle"])}</a></td>'
                    f'<td>{e(a["invited"] or "?")}</td><td>{e(st)}</td><td class="id-{a["ideas"].replace(" ", "-")}">{IDEAS_LBL.get(a["ideas"], a["ideas"])}</td>'
                    f'<td>{th}{pr} · <button type="button" class="ambuse" data-n="{e(a["first"], quote=True)}">Use</button></td></tr>')
    sent = sum(a["ideas"] == "sent" for a in ams)
    wait = sum(a["ideas"] == "card waiting" for a in ams)
    def opt(xs):
        return "".join(f'<option value="{e(x, quote=True)}">{e(x) if x else "(none)"}</option>' for x in xs)
    return (f'<section id="amb" hidden><h2 class="sec">Ambassadors · dashboard link sent</h2>'
            f'<p class="vnote">{len(ams)} creators we invited with a dashboard link (creators.csv status affiliate_*). '
            f'Ideas link: {sent} sent, {wait} with a card waiting on the Onboarded tab, {len(ams) - sent - wait} not sent. '
            f'"Open thread" goes straight to her Saral thread. Nothing is sent from this page.</p>\n'
            f'<article class="card amb-script"><header><b>Ideas email for ambassadors</b></header>'
            f'<div class="ambpick">'
            f'<label>Name <input id="ambname" type="text" placeholder="e.g. Andrea"></label>'
            f'<label>Opening line <select id="ambop">{opt(AMB_OPENERS)}</select></label>'
            f'<label>Extra line <select id="ambex">{opt(AMB_EXTRAS)}</select></label>'
            f'<label>Ideas line <select id="ambid">{opt(AMB_IDEAS)}</select></label>'
            f'<label>Closing line <select id="ambcl">{opt(AMB_CLOSERS)}</select></label></div>'
            f'<div class="draftwrap" id="ambdw" data-box="A"><span class="vlbl">A · Build with the pickers</span>'
            f'<pre class="draft">{e(IDEAS_SCRIPT)}</pre>\n<button class="copy" type="button" data-src="{e(IDEAS_SCRIPT, quote=True)}">Copy</button></div>'
            f'<div class="draftwrap" id="ambdw2" data-box="B"><span class="vlbl">B · Your version (15 Nov)</span>'
            f'<pre class="draft">{e(AMB_B)}</pre>\n<button class="copy" type="button" data-src="{e(AMB_B, quote=True)}">Copy</button></div>'
            f'<p class="vnote">Tip: "Use" in a row below fills her name. If she has been waiting on ideas, keep "Thank you so much for your patience!"; '
            f'if she posted since our last email, pick the "sharing Gloot again" extra line.</p></article>\n'
            f'<div class="ambwrap"><table class="amb"><thead><tr><th>Name</th><th>Instagram</th><th>Invited</th><th>Status</th><th>Ideas link</th><th>Saral</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>\n{AMB_JS}</section>')

STAMP_NOTE = ("Each card is stamped with the conversation it was drafted from (times in IST). "
              "Refresh checks Saral's inbox for every card on this tab: unchanged cards are safe to send; "
              "cards with new activity drop to the bottom while Claude rewrites them.")


def stamp_bar(tab):
    return (f'<div class="stbar" data-tab="{tab}"><button type="button" class="stbtn" data-act="quick">Quick check · top of inbox</button>'
            f'<button type="button" class="stbtn" data-act="refresh">Refresh · check stamps</button>'
            f'<button type="button" class="stbtn" data-act="latest">Check latest replies</button>'
            f'<span class="stst" role="status"></span><p class="vnote">{e(STAMP_NOTE)} '
            f'"Quick check" reads only the top of the inbox (newest messages from creators, about 10 seconds): it catches creators who wrote again, not replies you sent from Saral. "Check latest replies" does the full check first, then also drafts creators who wrote and have no card yet.</p></div>\n')


def _nice(s):
    import stamp_check
    return stamp_check.nice(s)


def stamp_line(r):
    s, lv = r.get("stamp") or {}, r.get("live") or {}
    if not s:
        return '<div class="stamp none">No stamp yet · press Refresh to check this card</div>'
    base = "Drafted against: " + " · ".join(x for x in (
        f"her message {_nice(s.get('her_last'))}" if s.get("her_last") else "",
        f"our email {_nice(s.get('our_last'))}" if s.get("our_last") else "") if x)
    chk = (f'<button type="button" class="stone" data-h="{e(r.get("handle", ""), quote=True)}" '
           f'data-m="{e(r.get("email", ""), quote=True)}">Check this one</button>')
    ths = lv.get("all_threads") or []
    tl = ""
    if ths:
        parts = []
        for i, t in enumerate(ths):
            last = max(x for x in (t.get("her_last"), t.get("our_last"), "") if x is not None)
            lab = ("Latest thread" if i == 0 else f"Older thread {i}") + (f" · {_nice(last)}" if last else "") + (" · this draft" if t.get("this_card") else "")
            parts.append(f'<a href="{e(t["url"], quote=True)}" target="_blank" rel="noopener">{e(lab)}</a>')
        tl = '<div class="thl">' + ("Her threads: " if len(ths) > 1 else "Thread: ") + " | ".join(parts) + "</div>"
    if r.get("stamp_status") == "changed":
        sn = f' · latest: “{e((lv.get("snippet") or "")[:140])}”' if lv.get("snippet") else ""
        return (f'<div class="stamp chg"><b>New activity:</b> {e(r.get("stamp_why", ""))} · rewriting{sn}'
                f'<br><span>{e(base)}</span> {chk}</div>' + tl)
    when = _nice(lv.get("checked_at")) if lv.get("checked_at") else ""
    head = ("Still current · checked " + when) if when else "Stamped"
    return f'<div class="stamp ok"><b>{e(head)}</b> · {e(base)} {chk}</div>' + tl


def stamped(rs, fn, tab):
    def one(r):
        h = fn(r)
        i = h.find("</header>")
        return h[:i + 9] + stamp_line(r) + h[i + 9:] if i >= 0 else stamp_line(r) + h
    cur = [r for r in rs if r.get("stamp_status") != "changed"]
    chg = [r for r in rs if r.get("stamp_status") == "changed"]
    out = stamp_bar(tab) + "\n".join(one(r) for r in cur)
    if chg:
        out += (f'\n<h3 class="sec2" id="chg-{tab}">New activity · rewriting ({len(chg)})</h3>'
                f'<p class="vnote">Something happened in these threads after the draft was written. Don\'t send these drafts: '
                f'Claude is reading the threads and rewriting them (or archiving the ones you already answered).</p>\n'
                + "\n".join(one(r) for r in chg))
    return out


def legacy_emails(s):
    """Fill button (19 Nov): the old reply cards (id cNNN, from build_queue.py) carry no email, so the Fill extension
    could not check her thread. Add data-email from the thread ID in the card's "Open thread in Saral" link, looked up in
    live_stamps.json (Refresh) and tools/learning/output/threads/*.json (saved threads). Page HTML only; never by handle;
    cards that already have data-email are left alone (idempotent)."""
    by = {}
    try:
        d = json.loads((pathlib.Path(__file__).resolve().parent / "live_stamps.json").read_text(encoding="utf-8"))
        for tid, v in (d.get("threads") or {}).items():
            if (v.get("email") or "").strip():
                by[tid] = v["email"].strip().lower()
    except Exception:
        pass
    for f in (ROOT / "tools" / "learning" / "output" / "threads").glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            for t in d.get("threads") or []:
                if t.get("thread_id") and (d.get("email") or "").strip():
                    by.setdefault(t["thread_id"], d["email"].strip().lower())
        except Exception:
            pass
    def add(m):
        tag, body = m.group(1), m.group(2)
        if "data-email=" in tag:
            return m.group(0)
        t = re.search(r'href="https://app\.getsaral\.com/dashboard/inbox\?threadId=([A-Za-z0-9]+)"', body)
        em = by.get(t.group(1)) if t else None
        if not em:
            return m.group(0)
        return tag[:-1] + f' data-email="{e(em, quote=True)}">' + body
    return re.sub(r'(<article class="card(?: is-sent)?" id="c\d+"[^>]*>)(.*?</article>)', add, s, flags=re.S)


def main(src, dst):
    s = pathlib.Path(src).read_text(encoding="utf-8")
    for n in ("css", "tabs", "nav", "section", "js"):
        s = strip(s, n)
    s = legacy_emails(s)
    v2_import()
    recs = []
    for f in INV.glob("*.json"):
        try:
            rr = json.loads(f.read_text(encoding="utf-8"))
            if not rr.get("archived") and _v2_keep(f, rr):
                recs.append(rr)
        except Exception:
            pass
    recs.sort(key=lambda r: (r.get("order", 999), r.get("handle", "")))
    files = set()
    cards = stamped(recs, lambda r: card(r, files), "posted")
    nq = len(re.findall(r'<article class="card" id="c\d+"', s.split('id="archive"')[0]))
    fnav = ""
    fus = []
    for f in FU.glob("*.json") if FU.exists() else []:
        try:
            fr = json.loads(f.read_text(encoding="utf-8"))
            if not fr.get("archived") and _v2_keep(f, fr):          # sent / replied his own way -> off the page
                fus.append(fr)
        except Exception:
            pass
    fus.sort(key=lambda r: (-(r.get("days") or 0), r.get("handle", "")))
    rrs = []
    for f in RR.glob("*.json") if RR.exists() else []:
        try:
            fr = json.loads(f.read_text(encoding="utf-8"))
            if not fr.get("archived") and _v2_keep(f, fr):
                rrs.append(fr)
        except Exception:
            pass
    rrs.sort(key=lambda r: (-(r.get("days") or 0), r.get("handle", "")))
    crs = []
    for f in CR.glob("*.json") if CR.exists() else []:
        try:
            fr = json.loads(f.read_text(encoding="utf-8"))
            if not fr.get("archived") and _v2_keep(f, fr):
                crs.append(fr)
        except Exception:
            pass
    crs.sort(key=lambda r: (r.get("her_date") or "", r.get("handle", "")), reverse=True)
    trs = []
    for f in TR.glob("*.json") if TR.exists() else []:
        try:
            fr = json.loads(f.read_text(encoding="utf-8"))
            if not fr.get("archived") and _v2_keep(f, fr):
                trs.append(fr)
        except Exception:
            pass
    trs.sort(key=lambda r: (r.get("last_date") or r.get("her_date") or ""), reverse=True)
    tr_btn = (f'<button type="button" role="tab" data-t="review" aria-selected="false">To review ({len(trs)})</button>' if trs else "")
    cr_btn = (f'<button type="button" role="tab" data-t="conv" aria-selected="false">In conversation · reply owed ({len(crs)})</button>' if crs else "")
    fu_btn = (f'<button type="button" role="tab" data-t="followup" aria-selected="false">Delivered · 4+ days ({len(fus)})</button>' if fus else "")
    rr_btn = (f'<button type="button" role="tab" data-t="recent" aria-selected="false">Onboarded · she wrote, reply owed ({len(rrs)})</button>' if rrs else "")
    import ambassadors
    ams = ambassadors.build()
    am_btn = (f'<button type="button" role="tab" data-t="amb" aria-selected="false">Ambassadors ({len(ams)})</button>' if ams else "")
    asec = amb_section(ams) if ams else ""
    anav = ('<nav class="index tabnav" id="anav" aria-label="Ambassadors" hidden><a href="#amb">Ideas script</a>' + "".join(
        f'<a href="#a-{re.sub(r"[^a-zA-Z0-9_-]", "_", a["handle"])}">{e(a["first"])}</a>' for a in ams) + "</nav>") if ams else ""
    tabs = (f'<div class="ptabs" role="tablist" aria-label="Views"><button type="button" role="tab" data-t="queue" aria-selected="true">Reply queue ({nq})</button>'
            f'<button type="button" role="tab" data-t="posted" aria-selected="false">Posted creators ({len(recs)})</button>{fu_btn}{rr_btn}{cr_btn}{tr_btn}{am_btn}</div>')
    rsec = ""
    if rrs:
        rsec = (f'<section id="recent" hidden><h2 class="sec">Onboarded · she wrote to us · reply owed</h2>'
                f'<p class="vnote">Onboarded creators (delivered in the last few days, or still in transit) with no Gloot post yet, whose message is the last one in the thread. '
                f'A replies to / acknowledges what she said; B adds one personal line from her stories or posts of the last 3 days. Nothing is sent from this page.</p>\n'
                + stamped(rrs, lambda r: fu_card(r, kind="recent"), "recent") + "\n</section>")
        fnav += '<nav class="index tabnav" id="rnav" aria-label="Recently delivered" hidden>' + "".join(
            f'<a href="#r-{re.sub(r"[^a-zA-Z0-9_-]", "_", r["handle"])}">{e(r.get("first_name") or r["handle"])}</a>' for r in rrs) + "</nav>"
    vsec = ""
    if crs:
        vsec = (f'<section id="conv" hidden><h2 class="sec">In conversation / Reached out · she replied · reply owed</h2>'
                f'<p class="vnote">Creators who answered our outreach and are still waiting for our reply (read live from Saral). Newest first. '
                f'A answers what she said; B adds a personal touch where we have one. Nothing is sent from this page.</p>\n'
                + stamped(crs, lambda r: fu_card(r, kind="conv"), "conv") + "\n</section>")
        fnav += '<nav class="index tabnav" id="vnav" aria-label="In conversation" hidden>' + "".join(
            f'<a href="#v-{re.sub(r"[^a-zA-Z0-9_-]", "_", r["handle"])}">{e(r.get("first_name") or r["handle"])}</a>' for r in crs) + "</nav>"
    tsec = ""
    if trs:
        tsec = (f'<section id="review" hidden><h2 class="sec">To review · your decision first</h2>'
                f'<p class="vnote">Tagged "To review" in Saral. Where the last message is older than 5 days and no order has shipped, no reply is drafted yet: '
                f'pick "Draft a reply" or "No reply" and Claude will act on it. Nothing is sent from this page.</p>\n'
                + stamped(trs, review_card, "review") + "\n</section>")
        fnav += '<nav class="index tabnav" id="tnav" aria-label="To review" hidden>' + "".join(
            f'<a href="#t-{re.sub(r"[^a-zA-Z0-9_-]", "_", r["handle"])}">{e(r.get("first_name") or r["handle"])}</a>' for r in trs) + "</nav>"
    fsec = ""
    if fus:
        fsec = (f'<section id="followup" hidden><h2 class="sec">Onboarded · order delivered · no post yet</h2>'
                f'<p class="vnote">Delivered about 3+ days ago and no Gloot story or feed post yet. Each draft is a follow-up in her existing Saral thread, '
                f'written from her latest live message. A is a pure check-in; B adds one optional, no-pressure share line; C adds a personal touch from her recent posts. Nothing is sent from this page.</p>\n'
                + '<div class="chg"><label class="lbl" for="opall">Starting line for every card</label><div class="cmrow">'
                + '<select id="opall"><option value="orig">Original (as drafted)</option>'
                + "".join(f'<option value="{i}">{e(t)}</option>' for i, t in enumerate(OPENERS))
                + '</select><button type="button" id="opallbtn" class="papply">Apply to all</button></div><span id="opallst" class="ost" role="status"></span>'
                + '<p class="vnote">Or change it per card with the Starting line picker. It swaps only the opening "Hope you..." sentence (or adds the line at the start if there is none), so personal lines and tips stay.</p></div>\n'
                + stamped(fus, fu_card, "followup") + "\n</section>")
        fnav += '<nav class="index tabnav" id="fnav" aria-label="Delivered creators" hidden>' + "".join(
            f'<a href="#f-{re.sub(r"[^a-zA-Z0-9_-]", "_", r["handle"])}">{e(r.get("first_name") or r["handle"])}</a>' for r in fus) + "</nav>"
    section = (f'<section id="posted" hidden><h2 class="sec">Posted creators · ambassador invites</h2>'
               f'<p class="vnote">These creators posted about Gloot after delivery. Each draft is a reply in her existing Saral thread. '
               f'Paste her dashboard link in the box: "Dashboard Link" becomes the link (it expires in 48 hours) and Copy includes it. Nothing is sent from this page.</p>\n'
               + '<div class="chg"><label class="lbl" for="popall">Starting line for every card</label><div class="cmrow">'
               + f'<select id="popall"><option value="orig">Original: {e(INV_OPEN)}</option>'
               + "".join(f'<option value="{k}">{e(t)}</option>' for k, t in enumerate(INV_OPENERS))
               + '</select><button type="button" id="popallbtn" class="papply">Apply to all</button></div><span id="popallst" class="ost" role="status"></span>'
               + f'<p class="vnote">Swaps only "{e(INV_OPEN)}"; her personal line and the rest stay. Or change it per card.</p></div>\n'
               + f'{cards}\n</section>')
    pnav = fnav + anav + '<nav class="index tabnav" id="pnav" aria-label="Posted creators" hidden>' + "".join(
        f'<a href="#p-{re.sub(r"[^a-zA-Z0-9_-]", "_", r["handle"])}">{e(r.get("first_name") or r["handle"])}</a>' for r in recs) + "</nav>"
    s = s.replace("</style>", "</style>" + block("css", CSS), 1)
    s = re.sub(r"(</section>)(\s*<div class=\"refresh\")", lambda m: m.group(1) + block("tabs", tabs) + m.group(2), s, count=1)
    s = s.replace("<main>", block("nav", pnav) + "<main>", 1)
    s = s.replace("</main>", block("section", section + fsec + rsec + vsec + tsec + asec) + "</main>", 1)
    i = s.rfind("</script>")
    s = s[: i + 9] + block("js", JS.replace("__PROD_CAT__", json.dumps(PROD_CAT)).replace("__INV_SENT__", json.dumps(INV_SENT)).replace("__LOVE_LINE__", json.dumps(LOVE_LINE)).replace("__IDEAS_LINES__", json.dumps(IDEAS_LINES)).replace("__IDEAS_OLD__", json.dumps(IDEAS_OLD)).replace("__CI_LINES__", json.dumps(CI_LINES))) + s[i + 9:]
    pathlib.Path(dst).write_text(s, encoding="utf-8")
    print(json.dumps(sorted(files)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
