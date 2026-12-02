"""Build reports/stories.html - a local gallery of every counted Gloot story and glootgirl repost.

Reads story_seen.json (decision "gloot" = creator story, "repost" = glootgirl repost).
Same rules as the sheet: weeks run Fri-Thu IST, reshares are shown but not counted.
Read-only on data; only writes the HTML file. Run alone:  python tools/order_status/story_gallery.py
story_check.py calls build() after every run and every --approve/--reject.
"""
import datetime as dt
import html
import json
import os
import pathlib
from collections import defaultdict

HERE = pathlib.Path(__file__).resolve().parent
REPORTS = HERE.parent.parent / "reports"
OUT = REPORTS / "stories.html"
SEEN = HERE / "story_seen.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _ist(posted: str) -> dt.datetime:
    return dt.datetime.fromisoformat(posted).astimezone(IST)


def _week_start(d: dt.datetime) -> dt.date:
    day = d.date()
    return day - dt.timedelta(days=(day.weekday() - 4) % 7)   # Friday


def _week_label(s: dt.date) -> str:
    e = s + dt.timedelta(days=6)
    return f"{s.day} {s:%b} - {e.day} {e:%b %Y}"


def _fmt(d: dt.datetime) -> str:
    return d.strftime("%d %b %Y, ") + d.strftime("%I:%M%p").lstrip("0") + " IST"


def _rel(p: str) -> str:
    return pathlib.Path(os.path.relpath(p, REPORTS)).as_posix()


def _media(rec: dict) -> str:
    o = rec.get("orig") or ""
    if o.endswith(".mp4"):
        return (f'<video src="{_rel(o)}" controls playsinline preload="metadata" '
                f'poster="{_rel(rec["shot"])}"></video>')
    return f'<img src="{_rel(o or rec["shot"])}" loading="lazy">'


def _card(rec: dict, kind: str, wk: str) -> str:
    d = _ist(rec["posted"])
    if kind == "repost":
        badge = '<span class="b repost">glootgirl repost</span>'; st = "counted"
    elif rec.get("decision") == "gloot_not_counted":       # shown with the creator's stories, never counted (the user 15 Nov)
        badge = '<span class="b reshare">Not counted</span>'; st = "nc"
    elif rec.get("reshare"):
        badge = '<span class="b reshare">reshare · not counted</span>'; st = "reshare"
    elif rec.get("tagged"):
        badge = '<span class="b tagged">tagged @glootgirl</span>'; st = "counted"
    else:
        badge = '<span class="b untagged">not tagged</span>'; st = "counted"
    o = rec.get("orig") or ""
    kind_txt = "video" if o.endswith(".mp4") else "photo"
    return (f'<div class="card" data-week="{wk}" data-st="{st}">{_media(rec)}{badge}'
            f'<div class="meta">{_fmt(d)} · {kind_txt}</div>'
            f'<div class="links"><a href="{_rel(rec["shot"])}" target="_blank">Proof screenshot</a>'
            + (f' · <a href="{_rel(o)}" target="_blank">Open original</a>' if o else "")
            + f'</div><div class="id">{rec["id"]}</div></div>')


POST_SEEN = HERE / "post_seen.json"
REVIEW = HERE / "story_review.json"


def _review_card(sid: str, rec: dict, wk: str) -> str:
    """Pending story Claude was unsure about: The user picks Gloot / Not Gloot, then copies his decisions."""
    o = rec.get("orig") or ""
    kind_txt = "video" if o.endswith(".mp4") else "photo"
    note = rec.get("note") or ""
    return (f'<div class="card rev" data-week="{wk}" data-id="{sid}" data-h="{html.escape(rec["handle"])}" data-dec="">'
            f'{_media(rec)}<span class="b untagged">needs your review</span>'
            + ('<span class="b reshare" style="margin-left:4px">reshare</span>' if rec.get("reshare") else "")
            + f'<div class="meta">{_fmt(_ist(rec["posted"]))} · {kind_txt}</div>'
            + (f'<div class="note">{html.escape(note)}</div>' if note else "")
            + f'<div class="links"><a href="{_rel(rec["shot"])}" target="_blank">Proof screenshot</a>'
            + (f' · <a href="{_rel(o)}" target="_blank">Open original</a>' if o else "")
            + '</div><div class="dec"><button onclick="dec(this,&#39;gloot&#39;)">Gloot</button>'
            '<button onclick="dec(this,&#39;not&#39;)">Not Gloot</button></div>'
            f'<div class="id">{sid}</div></div>')


def _post_card(rec: dict, wk: str) -> str:
    files = [f for f in (rec.get("orig") or []) if f]
    vids = [f for f in files if f.endswith(".mp4")]
    if vids:
        media = f'<video src="{_rel(vids[0])}" controls playsinline preload="metadata" poster="{_rel(rec["shot"])}"></video>'
    else:
        media = f'<img src="{_rel(files[0] if files else rec["shot"])}" loading="lazy">'
    tag = '<span class="b tagged">tagged @glootgirl</span>' if rec.get("tagged") else '<span class="b untagged">not tagged</span>'
    ex = bool(rec.get("excluded"))
    tag += '<span class="b reshare nc">not counted</span>'
    extra = f" · {len(files)} slides" if len(files) > 1 else ""
    likes = f" · {rec['likes']:,} likes" if isinstance(rec.get("likes"), int) else ""
    return (f'<div class="card post{" excl" if ex else ""}" data-week="{wk}" data-code="{rec["code"]}" data-h="{html.escape(rec["handle"])}" '
            f'data-orig="{int(ex)}" data-st="{"nc" if ex else "counted"}">{media}<span class="b kind">{html.escape(rec.get("kind", "post"))}</span>{tag}'
            f'<div class="meta">{_fmt(_ist(rec["posted"]))}{extra}{likes}</div>'
            f'<div class="links"><a href="{html.escape(rec.get("url", ""))}" target="_blank">Open on Instagram</a>'
            f' · <a href="{_rel(rec["shot"])}" target="_blank">Screenshot</a></div>'
            f'<button class="cnt" onclick="tog(this)">{"Count again" if ex else "Don&#39;t count"}</button>'
            f'<div class="id">{rec["code"]}</div></div>')


INVITES = HERE / "invites"          # one JSON per posted creator: ambassador-invite draft (written by the communication agent)


def _invite_cards() -> tuple[str, int]:
    """'Posted creators' tab: invite draft + thread / story / feed-post links + a comment box (saved via the page db)."""
    if not INVITES.exists():
        return "", 0
    recs = []
    for f in INVITES.glob("*.json"):
        try:
            recs.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    recs.sort(key=lambda r: (r.get("order", 999), r.get("handle", "")))
    e = html.escape
    out = []
    for r in recs:
        h = r["handle"]
        links = []
        if r.get("thread_url"):
            links.append(f'<a href="{e(r["thread_url"])}" target="_blank" rel="noopener">Saral thread</a>')
        if r.get("ig"):
            links.append(f'<a href="{e(r["ig"])}" target="_blank" rel="noopener">Instagram</a>')
        for l in r.get("links", []):
            d = _fmt(_ist(l["posted"])) if l.get("posted") else ""
            if l["type"] == "story":
                lab = "Story" + ("" if l.get("tagged") else " (not tagged)")
                links.append(f'<a href="{e(l["path"])}" target="_blank">{lab} · {e(d)}</a>')
            else:
                links.append(f'<a href="{e(l["url"])}" target="_blank" rel="noopener">Feed post · {e(d)}</a>')
        checks = "".join(f"<li>{e(c)}</li>" for c in r.get("checks", []))
        sent = r.get("status") == "sent"
        out.append(
            f'<div class="inv{" sent" if sent else ""}" data-h="{e(h)}">'
            f'<div class="ih"><b>{e(r.get("first_name") or h)}</b> <span>@{e(h)}</span>'
            f'<span class="did">{e(r.get("draft_id", ""))}</span>{"<span class=b tagged>Sent</span>" if sent else ""}</div>'
            f'<div class="ilinks">{" · ".join(links)}</div>'
            + (f'<div class="isrc">Personal line from: {e(r["personal_source"])}</div>' if r.get("personal_source") else "")
            + f'<div class="dl"><label>Her dashboard link</label><div class="cmrow">'
            f'<input type="url" placeholder="Paste her dashboard link" value="{e(r.get("dashboard_url", ""))}">'
            f'<button onclick="saveLink(this)">Save link</button></div><span class="dlst"></span></div>'
            f'<pre class="body" data-raw="{e(r.get("body", ""), quote=True)}">{e(r.get("body", ""))}</pre>'
            f'<button class="cp" onclick="cpy(this)">Copy email</button>'
            + (f'<div class="chk"><b>Check before sending</b><ul>{checks}</ul></div>' if checks else "")
            + f'<div class="cm"><label>Your comment on this draft</label>'
            f'<textarea rows="2" placeholder="e.g. make the personal line shorter"></textarea>'
            f'<div class="cmrow"><button onclick="saveCm(this)">Save comment</button><span class="cmst"></span></div></div>'
            f'</div>')
    return "".join(out), len(recs)


def build(seen: dict | None = None) -> pathlib.Path:
    if seen is None:
        seen = json.loads(SEEN.read_text()) if SEEN.exists() else {}
    pseen = json.loads(POST_SEEN.read_text(encoding="utf-8")) if POST_SEEN.exists() else {}
    all_posts = [r for r in pseen.values() if r.get("decision") == "gloot" and r.get("shot") and r.get("posted")]
    posts = [r for r in all_posts if not r.get("excluded")]           # counted ones (for the numbers)
    stories = [r for r in seen.values() if r.get("decision") == "gloot" and r.get("shot") and r.get("posted")]
    reposts = [r for r in seen.values() if r.get("decision") == "repost" and r.get("shot") and r.get("posted")]
    # "Gloot, not counted": shown in the creator's own stories with a "Not counted" tag, kept out of every number
    not_counted = [r for r in seen.values() if r.get("decision") == "gloot_not_counted" and r.get("shot") and r.get("posted")]
    review = json.loads(REVIEW.read_text(encoding="utf-8")) if REVIEW.exists() else {}
    pending = {k: v for k, v in review.items() if v.get("shot") and v.get("posted")}

    weeks = defaultdict(lambda: {"live": 0, "tagged": 0, "untagged": 0, "creators": set(), "reposts": 0, "reshares": 0,
                                 "posts": 0, "ptagged": 0})
    for r in posts:
        w = weeks[_week_start(_ist(r["posted"]))]
        w["posts"] += 1
        w["ptagged"] += bool(r.get("tagged"))
    for r in stories:
        w = weeks[_week_start(_ist(r["posted"]))]
        if r.get("reshare"):
            w["reshares"] += 1
            continue
        w["live"] += 1
        w["tagged" if r.get("tagged") else "untagged"] += 1
        w["creators"].add(r["handle"])
    for r in reposts:
        weeks[_week_start(_ist(r["posted"]))]["reposts"] += 1
    order = sorted(weeks, reverse=True)
    stats = {"all": {"live": sum(weeks[k]["live"] for k in order), "tagged": sum(weeks[k]["tagged"] for k in order),
                     "untagged": sum(weeks[k]["untagged"] for k in order),
                     "creators": len({r["handle"] for r in stories if not r.get("reshare")}),
                     "reposts": len(reposts), "reshares": sum(weeks[k]["reshares"] for k in order),
                     "posts": len(posts), "ptagged": sum(bool(r.get("tagged")) for r in posts)}}
    for k in order:
        stats[k.isoformat()] = {**weeks[k], "creators": len(weeks[k]["creators"])}

    by = defaultdict(lambda: {"s": [], "r": []})
    for r in stories + not_counted:
        by[r["handle"]]["s"].append(r)
    for r in reposts:
        by[r["handle"]]["r"].append(r)

    def latest(h):
        return max(_ist(x["posted"]) for x in by[h]["s"] + by[h]["r"])

    def wk(x):
        return _week_start(_ist(x["posted"])).isoformat()

    def link(h):
        return f'<a href="https://www.instagram.com/{html.escape(h)}/" target="_blank">@{html.escape(h)}</a>'

    creator_secs, repost_secs = [], []
    for h in sorted(by, key=latest, reverse=True):
        s = sorted(by[h]["s"], key=lambda x: x["posted"])
        rp = sorted(by[h]["r"], key=lambda x: x["posted"])
        if s:
            nc = sum(1 for x in s if x.get("decision") == "gloot_not_counted")
            counted = sum(1 for x in s if not x.get("reshare") and x.get("decision") != "gloot_not_counted")
            creator_secs.append(
                f'<section data-weeks="{" ".join(sorted({wk(x) for x in s}))}"><h2>{link(h)}'
                f'<span>{counted} counted · {len(s) - counted - nc} reshare{f" · {nc} not counted" if nc else ""}</span></h2>'
                f'<div class="grid">{"".join(_card(x, "story", wk(x)) for x in s)}</div></section>')
        if rp:
            repost_secs.append(
                f'<section data-weeks="{" ".join(sorted({wk(x) for x in rp}))}"><h2>Reposted from {link(h)}'
                f'<span>{len(rp)} repost{"s" if len(rp) != 1 else ""}</span></h2>'
                f'<div class="grid">{"".join(_card(x, "repost", wk(x)) for x in rp)}</div></section>')
    pby = defaultdict(list)
    for r in all_posts:                                                 # show every post, counted or not
        pby[r["handle"]].append(r)
    post_secs = []
    for h in sorted(pby, key=lambda h: max(x["posted"] for x in pby[h]), reverse=True):
        ps = sorted(pby[h], key=lambda x: x["posted"])
        cnt = [x for x in ps if not x.get("excluded")]
        t = sum(bool(x.get("tagged")) for x in cnt)
        nc = len(ps) - len(cnt)
        post_secs.append(
            f'<section data-weeks="{" ".join(sorted({wk(x) for x in ps}))}"><h2>{link(h)}'
            f'<span>{len(cnt)} counted · {t} tagged{f" · {nc} not counted" if nc else ""}</span></h2>'
            f'<div class="grid">{"".join(_post_card(x, wk(x)) for x in ps)}</div></section>')
    sections = [
        f'<div class="group" data-g="creator"><div class="gh">Creator stories</div>'
        f'{"".join(creator_secs) or "<p class=empty>No counted stories yet.</p>"}</div>',
        f'<div class="group" data-g="repost"><div class="gh">@glootgirl page · reposts of creator stories</div>'
        f'{"".join(repost_secs) or "<p class=empty>No reposts yet.</p>"}</div>',
        f'<div class="group" data-g="post"><div class="gh">Creator feed posts · reels, videos &amp; photos on the profile grid</div>'
        f'<div class="chg" id="chg"><span id="chgtxt">Use <b>Don&#39;t count</b> on a post (e.g. a blooper) to keep it here '
        f'but leave it out of the numbers.</span> <button onclick="copyChg()">Copy changes</button>'
        f'<textarea id="chgout" rows="2" readonly placeholder="Your changes appear here - paste them to Claude"></textarea></div>'
        f'{"".join(post_secs) or "<p class=empty>No Gloot posts yet.</p>"}</div>',
    ]
    if pending:
        rby = defaultdict(list)
        for k, v in pending.items():
            rby[v["handle"]].append((k, v))
        rev_secs = "".join(
            f'<section data-weeks="{" ".join(sorted({wk(v) for _, v in rby[h]}))}"><h2>{link(h)}<span>{len(rby[h])} to review</span></h2>'
            f'<div class="grid">{"".join(_review_card(k, v, wk(v)) for k, v in sorted(rby[h], key=lambda kv: kv[1]["posted"]))}</div></section>'
            for h in sorted(rby))
        sections.insert(0,
            f'<div class="group" data-g="review"><div class="gh">Needs your review · stories Claude was not sure about</div>'
            f'<div class="chg">Pick <b>Gloot</b> or <b>Not Gloot</b> on each story, then <button onclick="copyRev()">Copy decisions</button> '
            f'and paste them to Claude.<textarea id="revout" rows="2" readonly placeholder="Your decisions appear here"></textarea></div>'
            f'{rev_secs}</div>')
    rev_btn = f'<button data-v="review">Needs review ({len(pending)})</button>' if pending else ""
    # Invite drafts moved to the Gigi Reply Queue page (tools/learning/reply_queue/posted_tab.py) - the user, 12 Nov
    inv_html, n_inv = "", 0
    if n_inv:
        sections.append(
            f'<div class="group" data-g="invite"><div class="gh">Posted creators · ambassador invite drafts</div>'
            f'<div class="chg">Drafts only, nothing is sent. Reply in each creator&#39;s existing Saral thread. '
            f'Leave a comment under a draft and press <b>Save comment</b>; Claude reads them back when you ask.</div>'
            f'<div class="invs">{inv_html}</div></div>')
    inv_btn = f'<button data-v="invite">Posted creators ({n_inv})</button>' if n_inv else ""

    tabs = '<button data-w="all" class="on">All weeks</button>' + "".join(
        f'<button data-w="{k.isoformat()}">{_week_label(k)}</button>' for k in order)
    now = _fmt(dt.datetime.now(IST))
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Gloot Stories &amp; Feed Posts</title><style>
:root{{--bg:#f6f5f3;--card:#fff;--ink:#16161a;--mut:#6b6b73;--line:#e6e4e0;--acc:#7c3aed}}
@media (prefers-color-scheme:dark){{:root{{--bg:#141417;--card:#1e1e23;--ink:#f2f2f4;--mut:#9a9aa3;--line:#2c2c33;--acc:#a78bfa}}}}
*{{box-sizing:border-box}} body{{margin:0;font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}}
header{{position:sticky;top:0;z-index:9;background:var(--bg);border-bottom:1px solid var(--line);padding:14px 16px}}
h1{{font-size:20px;margin:0 0 2px}} .sub{{color:var(--mut);font-size:12px}}
.tabs{{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}} .tabs button{{border:1px solid var(--line);background:var(--card);color:var(--ink);
border-radius:99px;padding:6px 12px;cursor:pointer;font-size:13px}} .tabs button.on{{background:var(--acc);border-color:var(--acc);color:#fff}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px}}
.stat{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 10px}}
.stat b{{display:block;font-size:22px}} .stat span{{color:var(--mut);font-size:12px}}
main{{padding:0 16px 40px}} section{{margin-top:22px}} h2{{font-size:16px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}}
h2 a{{color:var(--ink);text-decoration:none}} h2 span{{color:var(--mut);font-weight:400;font-size:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px}}
.card img,.card video{{width:100%;border-radius:6px;display:block}}
.b{{display:inline-block;margin-top:6px;font-size:11px;font-weight:600;padding:2px 8px;border-radius:99px}}
.tagged{{background:#dcfce7;color:#166534}} .untagged{{background:#fef3c7;color:#92400e}}
.reshare{{background:#e5e7eb;color:#374151}} .repost{{background:#ede9fe;color:#5b21b6}}
.kind{{background:#dbeafe;color:#1e40af;margin-right:4px;text-transform:capitalize}}
.meta{{font-size:12px;margin:4px 0}} .id{{font-size:10px;color:var(--mut);font-family:monospace}}
.card video{{aspect-ratio:9/16;object-fit:cover;background:#000}}
.links{{font-size:12px}} .links a{{color:var(--acc)}}
.empty{{color:var(--mut);padding:30px 0}}
.seg{{display:inline-flex;border:1px solid var(--line);border-radius:10px;overflow:hidden;margin-bottom:10px}}
.seg button{{border:0;background:var(--card);color:var(--ink);padding:7px 14px;cursor:pointer;font-size:13px}}
.seg button+button{{border-left:1px solid var(--line)}} .seg button.on{{background:var(--ink);color:var(--bg)}}
.gh{{margin-top:26px;font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--mut);
border-bottom:1px solid var(--line);padding-bottom:6px}}
.stat.dim{{opacity:.35}}
.nc{{display:none;margin-left:4px}} .card.excl .nc{{display:inline-block}} .card.excl video,.card.excl img{{opacity:.45}}
.cnt{{margin-top:6px;width:100%;border:1px solid var(--line);background:var(--bg);color:var(--ink);border-radius:6px;padding:5px;cursor:pointer;font-size:12px}}
.card.changed{{outline:2px dashed var(--acc)}}
.chg{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px;margin:12px 0;font-size:13px}}
.chg textarea{{width:100%;margin-top:6px;font-size:12px}}
.note{{font-size:12px;color:var(--mut);margin:4px 0;font-style:italic}}
.dec{{display:flex;gap:6px;margin-top:6px}} .dec button{{flex:1;border:1px solid var(--line);background:var(--bg);color:var(--ink);border-radius:6px;padding:5px;cursor:pointer;font-size:12px}}
.card.rev[data-dec=gloot]{{outline:2px solid #16a34a}} .card.rev[data-dec=not]{{outline:2px solid #dc2626}}
.invs{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px;margin-top:12px}}
.inv{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;min-width:0}} .inv.sent{{opacity:.6}}
.ih{{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}} .ih b{{font-size:16px}} .ih span{{color:var(--mut);font-size:12px}}
.did{{font-family:monospace;font-size:10px!important}} .ilinks{{font-size:12px;margin:6px 0;line-height:1.7}} .ilinks a{{color:var(--acc)}}
.isrc{{font-size:12px;color:var(--mut);font-style:italic;margin-bottom:6px}}
.body{{white-space:pre-wrap;word-wrap:break-word;font-family:inherit;font-size:13px;line-height:1.5;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px;margin:0}}
.cp,.cmrow button{{margin-top:6px;border:1px solid var(--line);background:var(--bg);color:var(--ink);border-radius:6px;padding:5px 10px;cursor:pointer;font-size:12px}}
.chk{{font-size:12px;margin-top:8px;background:#fef3c7;color:#92400e;border-radius:8px;padding:6px 10px}} .chk ul{{margin:4px 0 0;padding-left:18px}}
.cm{{margin-top:10px}} .cm label{{font-size:12px;color:var(--mut)}} .cm textarea{{width:100%;font:inherit;font-size:13px;margin-top:4px;background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:6px}}
.cmrow{{display:flex;gap:8px;align-items:center}} .cmst,.dlst{{font-size:12px;color:var(--mut)}}
.dl{{margin:8px 0}} .dl label{{font-size:12px;color:var(--mut)}} .dl input{{flex:1;min-width:0;font:inherit;font-size:13px;margin-top:4px;background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:6px}}
.dl .cmrow button{{margin-top:4px}} .body a{{color:var(--acc);font-weight:600}} .body mark{{background:#fef3c7;color:#92400e;border-radius:4px;padding:0 3px}}
@media (max-width:420px){{.invs{{grid-template-columns:1fr}}}}
.card.rev[data-dec=gloot] .dec button:first-child{{background:#16a34a;color:#fff}} .card.rev[data-dec=not] .dec button:last-child{{background:#dc2626;color:#fff}}
</style></head><body>
<header><h1>Gloot creator stories &amp; feed posts</h1><div class="sub">Updated {now} · weeks run Fri-Thu (IST) · reshares are shown but not counted</div>
<div class="tabs">{tabs}</div>
<div class="seg" id="seg"><button data-v="creator">Creator stories</button><button data-v="repost">@glootgirl reposts</button><button data-v="post">Feed posts</button>{inv_btn}{rev_btn}</div>
<div class="seg" id="fil"><button data-f="all">All</button><button data-f="counted">Counted</button><button data-f="reshare">Reshares</button><button data-f="nc">Not counted</button></div>
<div class="stats" id="stats"></div></header>
<main>{"".join(sections) or '<p class="empty">No counted stories yet.</p>'}</main>
<script>
const S={json.dumps(stats)};
const L=[["live","Stories live"],["tagged","Tagged"],["untagged","Not tagged"],["creators","Creators posted"],["reposts","glootgirl reposts"],["reshares","Reshares (not counted)"],["posts","Feed posts"],["ptagged","Feed posts tagged"]];
const SHOW={{creator:["live","tagged","untagged","creators","reshares"],repost:["reposts"],post:["posts","ptagged"],review:[],invite:[]}};
let W='all',V='creator',F='all';
function render(){{document.querySelectorAll('.tabs button').forEach(b=>b.classList.toggle('on',b.dataset.w===W));
document.querySelectorAll('#seg button').forEach(b=>b.classList.toggle('on',b.dataset.v===V));
const s=S[W];document.getElementById('stats').innerHTML=L.map(([k,t])=>{{const dim=V!=='both'&&!SHOW[V].includes(k);
return `<div class="stat${{dim?' dim':''}}"><b>${{s[k]}}</b><span>${{t}}</span></div>`}}).join('');
document.querySelectorAll('.group').forEach(g=>g.style.display=(V==='both'||g.dataset.g===V)?'':'none');
document.querySelectorAll('#fil button').forEach(b=>b.classList.toggle('on',b.dataset.f===F));
document.querySelectorAll('.card').forEach(c=>c.style.display=((W==='all'||c.dataset.week===W)&&(F==='all'||!c.dataset.st||c.dataset.st===F))?'':'none');
document.querySelectorAll('section').forEach(x=>{{const cs=x.querySelectorAll('.card');const wk=(W==='all'||x.dataset.weeks.split(' ').includes(W));
x.style.display=(wk&&(!cs.length||[...cs].some(c=>c.style.display!=='none')))?'':'none'}});
try{{localStorage.setItem('wk',W);localStorage.setItem('view',V)}}catch(e){{}}}}
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{{W=b.dataset.w;render()}});
document.querySelectorAll('#seg button').forEach(b=>b.onclick=()=>{{V=b.dataset.v;render()}});
document.querySelectorAll('#fil button').forEach(b=>b.onclick=()=>{{F=b.dataset.f;render()}});
try{{const v=localStorage.getItem('view');if(['creator','repost','post'].includes(v)||(v==='invite'&&document.querySelector('[data-v=invite]'))||(v==='review'&&document.querySelector('[data-v=review]')))V=v}}catch(e){{}}
render();
function tog(b){{const c=b.closest('.card');c.classList.toggle('excl');const ex=c.classList.contains('excl');
b.textContent=ex?'Count again':"Don't count";c.dataset.st=ex?'nc':'counted';c.classList.toggle('changed',(ex?'1':'0')!==c.dataset.orig);}}
function copyChg(){{const ch=[...document.querySelectorAll('.card.post.changed')];
const ex=ch.filter(c=>c.classList.contains('excl')).map(c=>c.dataset.code+' @'+c.dataset.h);
const inc=ch.filter(c=>!c.classList.contains('excl')).map(c=>c.dataset.code+' @'+c.dataset.h);
let t=[];if(ex.length)t.push("Don't count: "+ex.join(', '));if(inc.length)t.push('Count again: '+inc.join(', '));
const o=document.getElementById('chgout');o.value=t.length?t.join(' | '):'No changes';o.select();
try{{navigator.clipboard.writeText(o.value)}}catch(e){{}}}}
function dec(b,v){{const c=b.closest('.card');c.dataset.dec=c.dataset.dec===v?'':v;}}
function copyRev(){{const cs=[...document.querySelectorAll('.card.rev')];
const g=cs.filter(c=>c.dataset.dec==='gloot').map(c=>c.dataset.id+' @'+c.dataset.h);
const n=cs.filter(c=>c.dataset.dec==='not').map(c=>c.dataset.id+' @'+c.dataset.h);
let t=[];if(g.length)t.push('Gloot: '+g.join(', '));if(n.length)t.push('Not Gloot: '+n.join(', '));
const o=document.getElementById('revout');o.value=t.length?t.join(' | '):'No decisions yet';o.select();
try{{navigator.clipboard.writeText(o.value)}}catch(e){{}}}}
const esc=s=>s.replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
const okUrl=u=>/^https?:\/\/\S+$/i.test(u||'');
// body with the dashboard link: "here: [DASHBOARD LINK]" -> hyperlinked "here"
function bodyHtml(raw,url){{let h=esc(raw);const P='[DASHBOARD LINK]';
if(!okUrl(url))return h.split(P).join('<mark>'+P+'</mark>');
const a=t=>'<a href="'+esc(url)+'" target="_blank" rel="noopener">'+t+'</a>';
h=h.replace(/ here:\s*\[DASHBOARD LINK\]/g,' '+a('here'));return h.split(P).join(a(esc(url)))}}
function bodyText(raw,url){{if(!okUrl(url))return raw;
return raw.replace(/ here:\s*\[DASHBOARD LINK\]/g,' here: '+url).split('[DASHBOARD LINK]').join(url)}}
function paint(card){{const pre=card.querySelector('.body'),u=card.querySelector('.dl input').value.trim();pre.innerHTML=bodyHtml(pre.dataset.raw,u)}}
document.querySelectorAll('.inv').forEach(paint);
async function cpy(b){{const card=b.closest('.inv'),pre=card.querySelector('.body'),u=card.querySelector('.dl input').value.trim();
const html='<div>'+bodyHtml(pre.dataset.raw,u).replace(/<mark>|<\/mark>/g,'').replace(/\\n/g,'<br>')+'</div>',txt=bodyText(pre.dataset.raw,u);
try{{await navigator.clipboard.write([new ClipboardItem({{'text/html':new Blob([html],{{type:'text/html'}}),'text/plain':new Blob([txt],{{type:'text/plain'}})}})])}}
catch(e){{try{{await navigator.clipboard.writeText(txt)}}catch(e2){{}}}}
b.textContent=okUrl(u)?'Copied with link':'Copied (no link yet)';setTimeout(()=>b.textContent='Copy email',1800)}}
const key=h=>h.replace(/[^a-zA-Z0-9_-]/g,'_');
async function saveLink(b){{const card=b.closest('.inv'),st=card.querySelector('.dlst'),inp=card.querySelector('.dl input'),u=inp.value.trim();
if(u&&!okUrl(u)){{st.textContent='That does not look like a link (should start with https://)';return}}
paint(card);if(!DB){{st.textContent='Shown here only - sign in on claude.ai to save it';return}}
b.disabled=true;st.textContent='Saving...';
try{{await DB.doc('dashboard_links/'+key(card.dataset.h)).set({{handle:card.dataset.h,url:u,at:new Date().toISOString()}});st.textContent=u?'Saved':'Removed'}}
catch(e){{st.textContent='Could not save (only editors can)'}}b.disabled=false}}
// comments on drafts: page db (collection draft_comments, one doc per handle)
let DB=null;
(async()=>{{try{{if(!window.claude||!claude.use)return;DB=await claude.use('db');}}catch(e){{DB=null}}
if(!DB){{document.querySelectorAll('.inv').forEach(card=>{{card.querySelector('.cmst').textContent='Comments need you signed in on claude.ai';
card.querySelector('.cm .cmrow button').disabled=true}});return}}
DB.collection('draft_comments').onSnapshot(q=>{{q.docs.forEach(s=>{{const d=s.data()||{{}};
const card=[...document.querySelectorAll('.inv')].find(c=>c.dataset.h===d.handle);if(!card)return;
const ta=card.querySelector('textarea');if(document.activeElement!==ta){{ta.value=d.text||'';card.querySelector('.cmst').textContent=d.text?'Saved':''}}}})}},()=>{{}});
DB.collection('dashboard_links').onSnapshot(q=>{{q.docs.forEach(s=>{{const d=s.data()||{{}};
const card=[...document.querySelectorAll('.inv')].find(c=>c.dataset.h===d.handle);if(!card)return;
const inp=card.querySelector('.dl input');if(document.activeElement!==inp){{inp.value=d.url||'';card.querySelector('.dlst').textContent=d.url?'Saved':'';paint(card)}}}})}},()=>{{}});}})();
async function saveCm(b){{const card=b.closest('.inv'),st=card.querySelector('.cmst'),ta=card.querySelector('textarea');
if(!DB){{st.textContent='Not available here';return}}b.disabled=true;st.textContent='Saving...';
try{{await DB.doc('draft_comments/'+card.dataset.h.replace(/[^a-zA-Z0-9_-]/g,'_')).set({{handle:card.dataset.h,text:ta.value.trim(),at:new Date().toISOString()}});st.textContent='Saved'}}
catch(e){{st.textContent='Could not save (only editors can comment)'}}b.disabled=false}}
</script></body></html>"""
    OUT.write_text(page, encoding="utf-8")
    return OUT


if __name__ == "__main__":
    print(build())
