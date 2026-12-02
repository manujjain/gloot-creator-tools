"""Fast scorer (TEST). One DINOv2 pass per key frame; tile scores come from pooled patch
features, so no per-tile model runs. Key frames = scene changes across the whole clip.
OCR runs on the same key frames. Local files only.

python score.py --set pilot [--limit N]   -> tools/story_vision/out/<set>.json
"""
import argparse, json, random, re, time
import cv2, numpy as np, torch
from PIL import Image
from common import HERE, MODELS, stories, frames

ap = argparse.ArgumentParser()
ap.add_argument("--set", default="pilot")
ap.add_argument("--limit", type=int)
ap.add_argument("--neg", type=int, default=200)
ap.add_argument("--models", default="small,base")
ap.add_argument("--no-ocr", action="store_true")
a = ap.parse_args()

W, H = 224, 392                       # 16 x 28 patches of 14 px (9:16 frame)
WIN = [(6, 6), (9, 9), (12, 12), (16, 16), (16, 28)]
OCR_RE = re.compile(r"gl[o0]{2}t|hips\W*bums|bums\W*tums|loaded\s*water|protein\s*water|flat\s*tummy|snooze|glootgirl", re.I)


def key_frames(path, max_n=12):
    fr = frames(path, every_s=1.0)
    keep, last = [], None
    for f in fr:
        t = cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), (48, 85)).astype(np.float32)
        if last is None or np.abs(t - last).mean() > 12:
            keep.append(f); last = t
    if len(keep) > max_n:
        keep = [keep[i] for i in np.linspace(0, len(keep) - 1, max_n).astype(int)]
    return keep, len(fr)


class Model:
    def __init__(self, size):
        from transformers import AutoModel, AutoImageProcessor
        self.p = AutoImageProcessor.from_pretrained(MODELS[size])
        self.m = AutoModel.from_pretrained(MODELS[size]).eval()

    @torch.inference_mode()
    def patches(self, arrs, size):
        x = self.p(images=[Image.fromarray(a) for a in arrs], return_tensors="pt", do_resize=True,
                   size={"height": size[1], "width": size[0]}, do_center_crop=False)
        t = self.m(**x).last_hidden_state[:, 1:]
        return torch.nn.functional.normalize(t, dim=-1).numpy()

    def ref(self, arrs):
        e = self.patches(arrs, (224, 224)).mean(1)
        return e / np.linalg.norm(e, axis=1, keepdims=True)

    def windows(self, arr):
        g = self.patches([arr], (W, H))[0].reshape(H // 14, W // 14, -1)
        ii = np.pad(g.cumsum(0).cumsum(1), ((1, 0), (1, 0), (0, 0)))
        out = []
        for wh, ww in WIN:
            for y in range(0, H // 14 - wh + 1, 3):
                for x in range(0, W // 14 - ww + 1, 3):
                    s = ii[y + wh, x + ww] - ii[y, x + ww] - ii[y + wh, x] + ii[y, x]
                    out.append(s)
        out = np.array(out)
        return out / np.linalg.norm(out, axis=1, keepdims=True)


S = stories()
pos = [(k, v) for k, v in S.items() if v.get("decision") == "gloot" and not v.get("tagged") and v.get("orig")]
neg = [(k, v) for k, v in S.items() if v.get("decision") == "not_gloot" and v.get("orig")]
from pathlib import Path
neg = [x for x in neg if Path(x[1]["orig"]).exists()]
random.Random(7).shuffle(neg)
todo = [(k, v, 1) for k, v in pos] + [(k, v, 0) for k, v in neg[:a.neg]]
random.Random(1).shuffle(todo)
if a.limit:
    todo = todo[:a.limit]

sel = json.load(open(HERE / "refs/selected.json"))
ref_imgs = [cv2.cvtColor(cv2.imread(str(HERE / "refs/candidates" / x["file"])), cv2.COLOR_BGR2RGB) for x in sel]
models = {m: Model(m) for m in a.models.split(",")}
refs = {m: md.ref(ref_imgs) for m, md in models.items()}
ocr = None
if not a.no_ocr:
    from rapidocr_onnxruntime import RapidOCR
    ocr = RapidOCR()

out_f = HERE / f"out/{a.set}.json"
out_f.parent.mkdir(exist_ok=True)
res = json.loads(out_f.read_text()) if out_f.exists() else {}
T = {"frames": 0, **{m: 0.0 for m in models}, "ocr": 0.0, "decode": 0.0}
t_all = time.time()
for n, (k, v, y) in enumerate(todo, 1):
    if k in res:
        continue
    t = time.time(); kf, nf = key_frames(v["orig"]); T["decode"] += time.time() - t
    r = {"label": y, "handle": v["handle"], "video": str(v["orig"]).lower().endswith(".mp4"), "frames": nf, "key": len(kf)}
    for m, md in models.items():
        t = time.time()
        best, bf, bref = -1, -1, -1
        for i, f in enumerate(kf):
            sim = md.windows(f) @ refs[m].T
            j = np.unravel_index(sim.argmax(), sim.shape)
            if sim[j] > best:
                best, bf, bref = float(sim[j]), i, int(j[1])
        r[m] = round(best, 4); r[m + "_ref"] = sel[bref]["label"] if bref >= 0 else ""
        T[m] += time.time() - t
    if ocr:
        t = time.time(); hits = set()
        for f in kf:
            small = cv2.resize(f, (540, int(540 * f.shape[0] / f.shape[1])))
            txt, _ = ocr(small)
            for _, s, conf in (txt or []):
                for mt in OCR_RE.findall(s):
                    hits.add(mt.lower())
        r["ocr"] = sorted(hits); T["ocr"] += time.time() - t
    T["frames"] += len(kf)
    res[k] = r
    if n % 10 == 0 or n == len(todo):
        out_f.write_text(json.dumps(res, indent=0))
        print(f"{n}/{len(todo)}  {time.time() - t_all:.0f}s  per story: " +
              ", ".join(f"{m} {T[m] / n:.1f}s" for m in ["decode", *models, "ocr"]) + f"  key frames/story {T['frames'] / n:.1f}", flush=True)
out_f.write_text(json.dumps(res, indent=0))
