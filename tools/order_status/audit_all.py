"""Full audit: every counted story / repost / feed post (and pending) is
  1. recorded in the sheet (right tab, right row, no duplicates, nothing rejected in it)
  2. stored locally in reports/story_proof (screenshot + original)
  3. shown on the stories page and published on glootnu.pages.dev (HTTP 200)
Read-only. Run: python tools/order_status/audit_all.py"""
import json, os, re, sys, pathlib, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_orders as co, story_check as sc, post_check as pc

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
REPORTS = ROOT / "reports"
SITE = "https://glootnu.pages.dev/"
issues = []

seen = json.loads((sc.HERE / "story_seen.json").read_text(encoding="utf-8"))
pseen = json.loads((sc.HERE / "post_seen.json").read_text(encoding="utf-8"))
review = json.loads((sc.HERE / "story_review.json").read_text(encoding="utf-8"))
preview = json.loads((sc.HERE / "post_review.json").read_text(encoding="utf-8"))


def files(rec):
    o = rec.get("orig")
    return [f for f in [rec.get("shot")] + (o if isinstance(o, list) else [o]) if f]


# ---- 1. sheet vs records
main = co.GoogleSheet(json.loads(co.CONFIG.read_text()))
sh = main.ws.spreadsheet
st = sh.worksheet("Creator stories").get_all_values(value_render_option="FORMULA")
rp = sh.worksheet("Glootgirl reposts").get_all_values(value_render_option="FORMULA")
ps = sh.worksheet("Creator posts").get_all_values(value_render_option="FORMULA")


def ids(rows, first):
    out = {}
    for i, r in enumerate(rows[1:], start=2):
        for c in r[first - 1:]:
            m = re.search(r"\| (\d{15,22})", str(c))
            if m:
                out.setdefault(m.group(1), []).append(i)
    return out


S, R = ids(st, sc.STORY_FIRST), ids(rp, sc.REPOST_FIRST)
P = {}
for i, r in enumerate(ps[1:], start=2):
    for c in r[pc.POST_FIRST - 1:]:
        m = pc.POST_CELL_RE.search(co.label_from_cell(str(c)) or str(c))
        if m:
            P.setdefault(m.group(2), []).append(i)
for name, d in (("story", S), ("repost", R), ("post", P)):
    for k, v in d.items():
        if len(v) > 1:
            issues.append(f"sheet: duplicate {name} {k} rows {v}")
for k, x in seen.items():
    d = x.get("decision")
    if d == "gloot" and k not in S: issues.append(f"sheet: counted story missing @{x['handle']} {k}")
    if d == "repost" and k not in R: issues.append(f"sheet: repost missing @{x['handle']} {k}")
    if d == "not_gloot" and (k in S or k in R): issues.append(f"sheet: rejected story in sheet {k}")
for k in S:
    if seen.get(k, {}).get("decision") != "gloot": issues.append(f"sheet: story {k} not counted in records")
for k in R:
    if seen.get(k, {}).get("decision") != "repost": issues.append(f"sheet: repost {k} not a repost in records")
for k, x in pseen.items():
    if x.get("decision") == "gloot" and k not in P: issues.append(f"sheet: counted post missing {k}")
    if x.get("decision") == "not_gloot" and k in P: issues.append(f"sheet: rejected post in sheet {k}")
mh = {r["row"]: co.handle_from_ig(r["ig_url"]) for r in main.rows}
for name, rows in (("Creator stories", st), ("Glootgirl reposts", rp), ("Creator posts", ps)):
    bad = [i for i, r in enumerate(rows[1:], start=2) if len(r) > 1 and r[1] and mh.get(i) and ("@" + mh[i]) not in str(r[1])]
    if bad: issues.append(f"sheet: {name} rows not aligned {bad[:8]}")

# ---- 2. local storage (must live in reports/, not a temp folder)
keep = [("story", k, x) for k, x in seen.items() if x.get("decision") in ("gloot", "repost", "pending")] + \
       [("post", k, x) for k, x in pseen.items() if x.get("decision") in ("gloot", "pending")]
n_files = 0
for kind, k, x in keep:
    for f in files(x):
        n_files += 1
        p = pathlib.Path(f)
        if not p.exists(): issues.append(f"local: missing {kind} @{x['handle']} {p.name}")
        elif REPORTS not in p.resolve().parents: issues.append(f"local: outside reports/ {p}")

# ---- 3. page + live site
html = (REPORTS / "stories.html").read_text(encoding="utf-8")
refs = sorted(set(re.findall(r'(?:src|poster|href)="(story_proof/[^"]+)"', html)))
for kind, k, x in keep:
    shot = x.get("shot")
    if shot and pathlib.Path(shot).exists():
        rel = pathlib.Path(os.path.relpath(shot, REPORTS)).as_posix()
        if rel not in refs: issues.append(f"page: {kind} @{x['handle']} {k} ({x.get('decision')}) not on page")


def head(r):
    try:
        q = urllib.request.Request(SITE + urllib.parse.quote(r), method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        return r, urllib.request.urlopen(q, timeout=60).status
    except Exception as e:
        return r, str(e)[:50]


built = (ROOT / "stories-site/public/index.html").read_text(encoding="utf-8")
web = sorted(set(re.findall(r'<video src="(story_web/[^"]+)"', built)))     # 540p copies the page plays
if len(web) != len(set(re.findall(r'<video src="(story_proof/[^"]+)"', html))):
    issues.append("site: not every video has a web copy")
live = [x for x in ThreadPoolExecutor(8).map(head, refs + web) if x[1] != 200]
for r, c in live: issues.append(f"site: {r} -> {c}")
live_html = urllib.request.urlopen(urllib.request.Request(SITE, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read().decode("utf-8")
norm = lambda t: t.replace("\r\n", "\n").strip()          # Windows writes \r\n; compare content only
if norm(live_html) != norm((ROOT / "stories-site/public/index.html").read_text(encoding="utf-8")):
    issues.append("site: live page differs from the latest local build - redeploy needed")

# weekly numbers on page vs sheet
Sx = json.loads(re.search(r"const S=(\{.*?\});", html).group(1))
w = sh.worksheet("Weekly report").get_all_values()
for r in w[1:]:
    import datetime as dt
    s = dt.datetime.strptime(r[0].split(" - ")[0] + " " + r[0][-4:], "%d %b %Y").date().isoformat()
    p = Sx.get(s, {})
    a = [int(r[i]) for i in (1, 2, 4, 5, 6, 7)]
    b = [p.get(k) for k in ("live", "tagged", "creators", "reposts", "reshares", "posts")]
    if a != b: issues.append(f"numbers: week {r[0]} sheet {a} page {b}")

from collections import Counter
print("records stories:", dict(Counter(x.get("decision") for x in seen.values())))
print("records posts:  ", dict(Counter(x.get("decision") for x in pseen.values())))
print(f"kept items {len(keep)} ({n_files} files) | sheet stories {len(S)} reposts {len(R)} posts {len(P)} | "
      f"page files {len(refs)} + {len(web)} web copies live-checked | pending reviews {len(review)}+{len(preview)}")
print("ISSUES", len(issues))
for i in issues[:60]:
    print(" -", i)
