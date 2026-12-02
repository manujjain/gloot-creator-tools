"""Batch 0: propose reference crops of the Gloot pack from TAGGED Gloot stories only.

For each tagged story: 3 frames (videos) or the photo -> tiles -> the tile most like
an official product render. Writes candidate crops + a review sheet. The 44 untagged
stories are never used here (they are the test set).
"""
import collections, html, json, os
import cv2, numpy as np
from common import ROOT, HERE, PRODUCT_IMAGES, stories, frames, tiles, Embedder

OUT = HERE / "refs/candidates"
OUT.mkdir(parents=True, exist_ok=True)
emb = Embedder("small")

seed_imgs, seed_prod = [], []
for f in sorted(PRODUCT_IMAGES.rglob("*")):
    if f.suffix.lower() in (".png", ".jpg") and f.parent.name != "other-confusables":
        im = cv2.imread(str(f))
        if im is not None:
            seed_imgs.append(cv2.cvtColor(im, cv2.COLOR_BGR2RGB)); seed_prod.append(f.parent.name)
S = emb(seed_imgs)
print("seeds:", collections.Counter(seed_prod))

cands = []
tagged = [(k, v) for k, v in stories().items() if v.get("decision") == "gloot" and v.get("tagged") and v.get("orig")]
for n, (k, v) in enumerate(tagged, 1):
    best = None
    for fr in frames(v["orig"], picks=[.25, .5, .75]):
        boxes, crops = tiles(fr)
        sim = emb(crops) @ S.T
        i, j = np.unravel_index(sim.argmax(), sim.shape)
        if best is None or sim[i, j] > best[0]:
            x0, y0, x1, y1 = boxes[i]
            best = (float(sim[i, j]), seed_prod[j], fr[y0:y1, x0:x1], i == 0)
    if best:
        name = f"{k}.jpg"
        cv2.imwrite(str(OUT / name), cv2.cvtColor(best[2], cv2.COLOR_RGB2BGR))
        cands.append({"key": k, "handle": v["handle"], "score": round(best[0], 3), "product": best[1],
                      "whole_frame": bool(best[3]), "file": name})
    if n % 25 == 0:
        print(n, "/", len(tagged), flush=True)

cands.sort(key=lambda c: -c["score"])
(HERE / "refs/candidates.json").write_text(json.dumps(cands, indent=1), encoding="utf-8")
print("done", len(cands), collections.Counter(c["product"] for c in cands))
