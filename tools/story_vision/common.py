"""Shared helpers for the untagged-story finder TEST (Batch 0+). Local files only.

Reads media from reports/story_proof (already on disk). Never touches Saral, the
online sheet, the story check or any site.
"""
import json, pathlib
import cv2, numpy as np, torch
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
HERE = pathlib.Path(__file__).resolve().parent
SEEN = ROOT / "tools/order_status/story_seen.json"
PRODUCT_IMAGES = ROOT / "knowledge/research/product_images"
MODELS = {"small": "facebook/dinov2-small", "base": "facebook/dinov2-base"}
torch.set_num_threads(6)


def stories():
    return json.loads(SEEN.read_text(encoding="utf-8"))


def frames(path, every_s=1.0, max_frames=None, picks=None):
    """RGB numpy frames. Photos -> [image]. Videos -> one frame per `every_s` seconds
    over the whole clip, or only at fractions `picks` (e.g. [.25,.5,.75])."""
    p = str(path)
    if not p.lower().endswith(".mp4"):
        im = cv2.imread(p)
        return [] if im is None else [cv2.cvtColor(im, cv2.COLOR_BGR2RGB)]
    cap = cv2.VideoCapture(p)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    if picks:
        idx = [int(n * f) for f in picks]
    else:
        step = max(1, int(round(fps * every_s)))
        idx = list(range(0, max(n, 1), step))
    if max_frames:
        idx = idx[:max_frames]
    out = []
    for i in idx:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, fr = cap.read()
        if ok:
            out.append(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
    cap.release()
    return out


def tiles(img, height=640):
    """Whole frame + overlapping square windows at two sizes. Returns (boxes, crops)
    with boxes in ORIGINAL pixel coordinates."""
    h, w = img.shape[:2]
    sc = height / h
    small = cv2.resize(img, (max(1, int(w * sc)), height))
    H, W = small.shape[:2]
    boxes = [(0, 0, W, H)]
    for size in (int(W * 0.75), int(W * 0.5)):
        st = size // 2
        for y in range(0, max(1, H - size + 1), st):
            for x in range(0, max(1, W - size + 1), st):
                boxes.append((x, y, x + size, y + size))
    crops = [small[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes]
    orig = [tuple(int(v / sc) for v in b) for b in boxes]
    return orig, crops


class Embedder:
    def __init__(self, size="small"):
        from transformers import AutoModel, AutoImageProcessor
        self.proc = AutoImageProcessor.from_pretrained(MODELS[size])
        self.model = AutoModel.from_pretrained(MODELS[size]).eval()

    @torch.inference_mode()
    def __call__(self, arrays, bs=32):
        out = []
        for i in range(0, len(arrays), bs):
            ims = [Image.fromarray(a) for a in arrays[i:i + bs]]
            x = self.proc(images=ims, return_tensors="pt")
            o = self.model(**x)
            e = torch.cat([o.last_hidden_state[:, 0], o.last_hidden_state[:, 1:].mean(1)], 1)
            out.append(torch.nn.functional.normalize(e, dim=1).numpy())
        return np.concatenate(out) if out else np.zeros((0, 1))
