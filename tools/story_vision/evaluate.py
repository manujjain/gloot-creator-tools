"""How well does the score rank the known Gloot stories? python evaluate.py --set pilot [--model small]"""
import argparse, json
from common import HERE

ap = argparse.ArgumentParser()
ap.add_argument("--set", default="pilot")
ap.add_argument("--model", default="small")
a = ap.parse_args()
res = json.loads((HERE / f"out/{a.set}.json").read_text())
rows = sorted(res.values(), key=lambda r: -r[a.model])
P = sum(r["label"] for r in rows); N = len(rows) - P
print(f"{len(rows)} stories: {P} Gloot, {N} not Gloot  (model {a.model})")
for frac in (0.05, 0.10, 0.15, 0.20, 0.30):
    k = round(len(rows) * frac)
    print(f"  review top {frac:.0%} ({k:3d} stories): catches {sum(r['label'] for r in rows[:k])}/{P}")
for need in (0.8, 0.9, 1.0):
    hit = 0
    for i, r in enumerate(rows, 1):
        hit += r["label"]
        if hit >= need * P:
            print(f"  to catch {need:.0%} of Gloot: review {i} ({i / len(rows):.0%} of stories)"); break
pos = [r[a.model] for r in rows if r["label"]]; neg = [r[a.model] for r in rows if not r["label"]]
auc = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))
print(f"  AUC {auc:.3f}  (1.0 = perfect ranking, 0.5 = random)")
print("  lowest-scored Gloot stories:", [(r["handle"], round(r[a.model], 3)) for r in rows if r["label"]][-6:])
print("  highest-scored NOT Gloot:", [(r["handle"], round(r[a.model], 3), r[a.model + "_ref"]) for r in rows if not r["label"]][:6])
