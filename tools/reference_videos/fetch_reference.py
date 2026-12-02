"""Download TikTok reference videos one at a time (via tikwm mirror, since TikTok is
blocked on this machine), transcribe locally with Whisper, save a frame every N seconds
plus a contact-sheet grid, then delete the mp4 to save space.

Usage: python tools/reference_videos/fetch_reference.py <out_dir> <urls_file> [--every 2.5] [--model small]
"""
import argparse, json, os, re, subprocess, sys, tempfile, time, urllib.parse, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))


def download(url, path):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
        f.write(r.read())
    return os.path.getsize(path)


def slug_for(url):
    m = re.search(r"@([^/]+)/video/(\d+)", url)
    if m:
        return f"{m.group(1)}_{m.group(2)[-6:]}"
    m = re.search(r"instagram\.com/(?:reels?|p)/([\w-]+)", url)
    return f"ig_{m.group(1)}" if m else re.sub(r"\W+", "_", url)[-30:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("urls_file")
    ap.add_argument("--every", type=float, default=2.5)
    ap.add_argument("--model", default="small")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--keep-dir", default=None)
    a = ap.parse_args()

    import whisper
    model = whisper.load_model(a.model)
    urls = [u.strip() for u in open(a.urls_file, encoding="utf-8") if u.strip()]
    tmp = tempfile.mkdtemp(prefix="refvid_")
    index = []
    for i, url in enumerate(urls, a.start):
        slug = f"{i:02d}_{slug_for(url)}"
        vdir = os.path.join(a.out_dir, slug)
        fdir = os.path.join(vdir, "frames")
        os.makedirs(fdir, exist_ok=True)
        print(f"[{i}/{len(urls)}] {slug}", flush=True)
        mp4 = os.path.join(tmp, slug + ".mp4")
        ok = False
        if "tiktok.com" not in url:  # Instagram etc. via yt-dlp
            try:
                j = json.loads(subprocess.run([sys.executable, "-m", "yt_dlp", "-J", url], capture_output=True, text=True, encoding="utf-8").stdout)
                subprocess.run([sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "-o", mp4, url], check=True)
                ok = os.path.exists(mp4)
            except Exception as e:
                print("  yt-dlp failed:", e)
            if not ok:
                index.append({"url": url, "error": "yt-dlp failed"}); continue
            ts = j.get("timestamp") or 0
            d = {"author": {"unique_id": j.get("uploader_id") or j.get("channel") or j.get("uploader")}, "title": j.get("description") or j.get("title"),
                 "duration": round(j.get("duration") or 0), "play_count": j.get("view_count"), "digg_count": j.get("like_count"),
                 "comment_count": j.get("comment_count"), "share_count": None, "collect_count": None, "create_time": ts,
                 "music_info": {"title": j.get("track")}}
        else:
            api = "https://www.tikwm.com/api/?hd=1&url=" + urllib.parse.quote(url, safe="")
            meta = get_json(api)
            if meta.get("code") != 0:
                print("  tikwm error:", meta.get("msg")); index.append({"url": url, "error": meta.get("msg")}); continue
            d = meta["data"]
        for src in ([] if ok else [d.get("play"), d.get("hdplay"), f"https://www.tikwm.com/video/media/play/{d['id']}.mp4"]):
            if not src:
                continue
            if src.startswith("/"):
                src = "https://www.tikwm.com" + src
            try:
                if download(src, mp4) > 50_000:
                    ok = True; break
            except Exception as e:
                print("  download failed from", src[:60], e)
        if not ok:
            index.append({"url": url, "error": "download failed"}); continue

        res = model.transcribe(mp4, fp16=False)  # auto-detect language (Afrikaans creators exist)
        print("  language:", res.get("language"))
        segs = [{"start": round(s["start"], 1), "end": round(s["end"], 1), "text": s["text"].strip()} for s in res["segments"]]
        info = {
            "url": url, "author": d.get("author", {}).get("unique_id"), "caption": d.get("title"),
            "duration_s": d.get("duration"), "views": d.get("play_count"), "likes": d.get("digg_count"),
            "comments": d.get("comment_count"), "shares": d.get("share_count"), "saves": d.get("collect_count"),
            "created": time.strftime("%Y-%m-%d", time.gmtime(d.get("create_time", 0))),
            "music": (d.get("music_info") or {}).get("title"),
            "frame_every_s": a.every,
        }
        with open(os.path.join(vdir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        with open(os.path.join(vdir, "transcript.json"), "w", encoding="utf-8") as f:
            json.dump(segs, f, ensure_ascii=False, indent=1)
        with open(os.path.join(vdir, "transcript.txt"), "w", encoding="utf-8") as f:
            f.write(f"{url}\n@{info['author']} | {info['views']} views | {info['duration_s']}s\nCaption: {info['caption']}\n\n")
            for s in segs:
                f.write(f"[{s['start']:>5}-{s['end']:>5}] {s['text']}\n")

        # frames every N seconds (480px wide), named by timestamp
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mp4, "-vf", f"fps=1/{a.every},scale=480:-2",
                        "-q:v", "4", os.path.join(fdir, "f_%03d.jpg")], check=True)
        frames = sorted(os.listdir(fdir))
        for k, fn in enumerate(frames):
            t = k * a.every
            os.replace(os.path.join(fdir, fn), os.path.join(fdir, f"t{t:05.1f}s.jpg"))
        # one contact-sheet grid per video (5 cols)
        rows = max(1, -(-len(frames) // 5))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mp4, "-vf",
                        f"fps=1/{a.every},scale=240:-2,drawtext=text='%{{pts\\:hms}}':x=6:y=6:fontsize=16:fontcolor=yellow:box=1:boxcolor=black@0.6,tile=5x{rows}",
                        "-frames:v", "1", "-q:v", "4", os.path.join(vdir, "grid.jpg")], check=False)
        if a.keep_dir:  # compressed web copy + poster for the creator site
            os.makedirs(a.keep_dir, exist_ok=True)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mp4, "-vf", "scale=540:-2", "-c:v", "libx264",
                            "-crf", "28", "-preset", "veryfast", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
                            os.path.join(a.keep_dir, slug + ".mp4")], check=True)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "0.8", "-i", mp4, "-frames:v", "1",
                            "-vf", "scale=360:-2", "-q:v", "5", os.path.join(a.keep_dir, slug + ".jpg")], check=True)
        os.remove(mp4)
        index.append({"slug": slug, **info, "n_frames": len(frames), "words": sum(len(s["text"].split()) for s in segs)})
        print(f"  ok: {info['views']} views, {len(segs)} segments, {len(frames)} frames", flush=True)
        time.sleep(2)  # be gentle with the mirror
    with open(os.path.join(a.out_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    print("done")


if __name__ == "__main__":
    sys.exit(main())
