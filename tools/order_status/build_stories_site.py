"""Build the glootnu.pages.dev site (creator stories + feed posts) from reports/stories.html.

- stories-site/public/index.html      = reports/stories.html (+ robots noindex)
- stories-site/public/story_proof/...  = ORIGINAL files the page uses (copied only when new/changed)
  Cloudflare Pages max 25 MiB per file: a bigger video gets a high-quality re-encode instead.
- stories-site/functions/story_proof/[[path]].js serves .mp4 with HTTP Range (iPhone playback)
Files the page no longer uses are removed from public/ (originals stay in reports/ and Drive).

Deploy (from the project root):
  npx --yes wrangler@4 pages deploy stories-site/public --project-name glootnu --branch main --commit-dirty=true
(run from stories-site/ so the functions/ folder is picked up - see deploy_stories_site())
"""
import os, re, shutil, subprocess, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
REPORTS = ROOT / "reports"
SITE = ROOT / "stories-site"
PUB = SITE / "public"
LIMIT = 24 * 1024 * 1024          # stay under Cloudflare's 25 MiB per-file limit

NOINDEX_VAL = "noindex, nofollow, noarchive, nosnippet, noimageindex"
# The user 15 Nov: only people with the link should find it - no search engines, no crawlers (incl. AI bots).
ROBOTS_TXT = "User-agent: *\nDisallow: /\n"
HEADERS_FILE = f"/*\n  X-Robots-Tag: {NOINDEX_VAL}\n  Referrer-Policy: no-referrer\n"

FUNC = r"""// Serve story videos with HTTP Range support (needed for iPhone/Safari playback).
const NOINDEX = "__NOINDEX__";
export async function onRequestGet({ request, env }) {
  const url = new URL(request.url);
  const res = await env.ASSETS.fetch(new Request(url.toString()));
  if (!url.pathname.toLowerCase().endsWith(".mp4") || !res.ok) return res;
  const buf = await res.arrayBuffer();
  const size = buf.byteLength;
  const headers = new Headers({ "Content-Type": "video/mp4", "Accept-Ranges": "bytes",
                                "Cache-Control": "public, max-age=86400", "X-Robots-Tag": NOINDEX });
  const range = request.headers.get("Range");
  const m = range && /bytes=(\d*)-(\d*)/.exec(range);
  if (!m) { headers.set("Content-Length", String(size)); return new Response(buf, { status: 200, headers }); }
  let start = m[1] === "" ? size - Number(m[2]) : Number(m[1]);
  let end = m[1] !== "" && m[2] !== "" ? Number(m[2]) : size - 1;
  if (start < 0) start = 0;
  if (end >= size) end = size - 1;
  if (start > end || start >= size) {
    headers.set("Content-Range", `bytes */${size}`);
    return new Response(null, { status: 416, headers });
  }
  headers.set("Content-Range", `bytes ${start}-${end}/${size}`);
  headers.set("Content-Length", String(end - start + 1));
  return new Response(buf.slice(start, end + 1), { status: 206, headers });
}
"""


def build() -> dict:
    html = (REPORTS / "stories.html").read_text(encoding="utf-8")
    if 'name="robots"' not in html:
        html = html.replace("<head>", f'<head><meta name="robots" content="{NOINDEX_VAL}">'
                                      '<meta name="referrer" content="no-referrer">', 1)
    refs = sorted(set(re.findall(r'(?:src|poster|href)="(story_proof/[^"]+)"', html)))
    # The user 15 Nov: the page PLAYS a 540p web copy (IG originals are already 720p, so 720p saved only ~40%) (story_web/...); "Open original" links keep the
    # full-quality file (story_proof/...) as proof. Only <video src> is rewritten.
    vids = sorted(set(re.findall(r'<video src="(story_proof/[^"]+\.mp4)"', html)))
    html = re.sub(r'<video src="story_proof/', '<video src="story_web/', html)
    PUB.mkdir(parents=True, exist_ok=True)
    (PUB / "index.html").write_text(html, encoding="utf-8")
    (PUB / "robots.txt").write_text(ROBOTS_TXT, encoding="utf-8")
    (PUB / "_headers").write_text(HEADERS_FILE, encoding="utf-8")
    for d in ("story_proof", "story_web"):
        fdir = SITE / "functions" / d
        fdir.mkdir(parents=True, exist_ok=True)
        (fdir / "[[path]].js").write_text(FUNC.replace("__NOINDEX__", NOINDEX_VAL), encoding="utf-8")

    web_made = 0
    web_keep = set()
    for v in vids:
        src = REPORTS / v
        dst = PUB / ("story_web/" + v[len("story_proof/"):])
        web_keep.add(dst)
        if not src.exists() or (dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-threads", "2", "-y", "-i", str(src),
                        "-vf", "scale='min(540,iw)':-2", "-c:v", "libx264", "-crf", "30", "-preset", "medium",
                        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(dst)])
        if not dst.exists() or dst.stat().st_size >= src.stat().st_size:
            shutil.copy2(src, dst)            # already small: the original is the web copy
        web_made += 1

    copied = reencoded = 0
    missing = []
    for r in refs:
        src, dst = REPORTS / r, PUB / r
        if not src.exists():
            missing.append(r)
            continue
        if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.stat().st_size > LIMIT and src.suffix == ".mp4":
            # crf 28 first; if still over the limit (long, high-bitrate reels), step down until it fits.
            # Only the site copy changes - the local original and the Drive copy stay full quality.
            for crf, scale in ((28, None), (32, 1080), (34, 720), (36, 540)):
                vf = ["-vf", f"scale='min({scale},iw)':-2"] if scale else []
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src)] + vf +
                               ["-c:v", "libx264", "-crf", str(crf), "-preset", "medium", "-c:a", "aac",
                                "-b:a", "128k", "-movflags", "+faststart", str(dst)])
                if dst.exists() and dst.stat().st_size <= LIMIT:
                    break
            reencoded += 1
        else:
            shutil.copy2(src, dst)
            copied += 1
    keep = {PUB / r for r in refs} | web_keep | {PUB / "index.html", PUB / "robots.txt", PUB / "_headers"}
    removed = 0
    for f in PUB.rglob("*"):
        if f.is_file() and f not in keep:
            f.unlink()
            removed += 1
    big = [str(f) for f in PUB.rglob("*") if f.is_file() and f.stat().st_size > 25 * 1024 * 1024]
    total = sum(f.stat().st_size for f in PUB.rglob("*") if f.is_file())
    web_mb = sum(f.stat().st_size for f in web_keep if f.exists()) / 1e6
    orig_mb = sum((PUB / v).stat().st_size for v in vids if (PUB / v).exists()) / 1e6
    return {"files": len(refs), "copied": copied, "reencoded": reencoded, "removed": removed,
            "web_copies": len(web_keep), "web_made": web_made, "web_MB": round(web_mb, 1), "orig_video_MB": round(orig_mb, 1),
            "missing": missing, "too_big": big, "MB": round(total / 1e6, 1)}


def deploy_stories_site() -> str:
    r = subprocess.run("npx --yes wrangler@4 pages deploy public --project-name glootnu --branch main --commit-dirty=true",
                       cwd=SITE, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (r.stdout + r.stderr)[-1500:]


if __name__ == "__main__":
    print(build())
    if "--deploy" in sys.argv:
        print(deploy_stories_site())
