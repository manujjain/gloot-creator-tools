"""Where story/post media goes (the user, 15 Nov 2026).

Three outcomes for every story / post the trackers check:
  1. COUNTED (Gloot, counts)            -> creator folder + Google Drive (proof)            [unchanged]
     @glootgirl reposts                 -> creator folder + Drive "_glootgirl reposts"       [unchanged]
  2. GLOOT, NOT COUNTED                 -> story_proof/_gloot_not_counted/<handle>/ + Drive "_gloot not counted"
     (Gloot is visible but our rules don't count it: e.g. Gloot she bought herself, an own post shared
      to her story when counted elsewhere)
  3. REJECTED (no Gloot at all)         -> story_proof/_rejected/<handle>/, LOCAL ONLY (never uploaded anywhere).
     Deleted only when the user asks AND confirms twice: the video / full image goes, one small JPG
     thumbnail (~50 KB) stays as lightweight proof. Full rules: knowledge/rules/story-media-rules.md
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROOF = HERE.parents[1] / "reports" / "story_proof"
REJ = PROOF / "_rejected"
GNC = PROOF / "_gloot_not_counted"
GNC_DRIVE = "_gloot not counted"


def _move(src: pathlib.Path, base: pathlib.Path) -> pathlib.Path:
    dest = base / src.parent.name / src.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.replace(dest)
    return dest


def move_rejected(paths):
    """Rejected = no Gloot. Local only, never uploaded. Returns new paths."""
    out = []
    for p in paths:
        src = pathlib.Path(p) if p else None
        if src and src.exists() and REJ not in src.parents:
            out.append(str(_move(src, REJ)))
        elif src:
            out.append(str(src))
    return out


def move_not_counted(paths, drive=None):
    """Gloot visible but not counted: kept locally AND copied to Drive."""
    out = []
    for p in paths:
        src = pathlib.Path(p) if p else None
        if not (src and src.exists()):
            continue
        dest = _move(src, GNC) if GNC not in src.parents else src
        out.append(str(dest))
        if drive:
            try:
                drive.upload(dest, GNC_DRIVE)
            except Exception as e:
                print(f"  ! Drive copy failed for {dest.name}: {e}")
    return out


def _thumb(src: pathlib.Path, dest: pathlib.Path) -> bool:
    """Small JPG (max 480 px, ~50 KB) from an image, or from the middle frame of a video."""
    from PIL import Image
    try:
        if src.suffix.lower() == ".mp4":
            import subprocess
            tmp = dest.with_suffix(".tmp.png")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", str(src), "-frames:v", "1", str(tmp)], check=True)
            src = tmp
        im = Image.open(src).convert("RGB")
        im.thumbnail((480, 480))
        im.save(dest, "JPEG", quality=70, optimize=True)
        if src.name.endswith(".tmp.png"):
            src.unlink(missing_ok=True)
        return True
    except Exception as e:
        print(f"  ! thumbnail failed for {src.name}: {e}")
        return False


def delete_rejected(yes=False, confirm=None):
    """Replace every rejected file with one small thumbnail per story/post.
    DOUBLE CONFIRMATION (the user 15 Nov): runs only with --yes AND --confirm DELETE-<n> where <n> is the exact number
    of rejected items shown by the dry run, and only after the user said yes twice in chat."""
    groups = {}
    for f in REJ.rglob("*"):
        if f.is_file() and not f.name.endswith("_thumb.jpg"):
            key = f.parent / f.stem.split(".")[0]
            groups.setdefault(key, []).append(f)
    total = sum(f.stat().st_size for fs in groups.values() for f in fs)
    print(f"{len(groups)} rejected stories/posts, {sum(len(v) for v in groups.values())} files, {total / 1e9:.2f} GB")
    need = f"DELETE-{len(groups)}"
    if not yes or confirm != need:
        print(f"Dry run. To delete (keeps one small thumbnail each), the user must confirm twice in chat, then run:")
        print(f"  python media_rules.py delete-rejected --yes --confirm {need}")
        return
    freed = 0
    for key, fs in groups.items():
        src = next((f for f in fs if f.suffix.lower() in (".png", ".jpg")), fs[0])
        thumb = key.parent / (key.name + "_thumb.jpg")
        if not thumb.exists() and not _thumb(src, thumb):
            continue                     # keep the originals if no thumbnail could be made
        for f in fs:
            freed += f.stat().st_size
            f.unlink()
    print(f"Deleted. Freed {freed / 1e9:.2f} GB; thumbnails kept in {REJ}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["delete-rejected"]:
        conf = sys.argv[sys.argv.index("--confirm") + 1] if "--confirm" in sys.argv else None
        delete_rejected(yes="--yes" in sys.argv, confirm=conf)
    else:
        print(__doc__)
