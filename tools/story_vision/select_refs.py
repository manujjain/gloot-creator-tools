import json, collections
c = json.load(open("refs/candidates.json"))
PICK = {
 "Protein Water": [0, 12, 20, 25, 36, 89, 109, 122],
 "Snooze Gummies": [13, 44, 72, 78, 90, 98],
 "Mood Gummies": [56, 102, 110],
 "Beauty Gummies": [61, 63, 144],
 "Burn Gummies + Toner": [82, 115],
 "Flat Tummy Fibre": [15, 46, 52, 62, 171],
 "Flat Tummy Shake": [48, 97],
 "Greens Superfood": [57, 66],
 "Flat Tummy Tea": [152, 179],
 "Loaded Water box": [108, 125, 135, 141, 148, 151, 159, 168, 184, 190],
 "Loaded Water sachet": [220, 231, 262],
 "Energy drink can": [85, 94, 101, 104, 117, 129, 138],
 "Gloot shaker / bottle": [128, 147, 242],
}
sel = []
for prod, ids in PICK.items():
    for i in ids:
        sel.append(dict(c[i], idx=i, label=prod))
json.dump(sel, open("refs/selected.json", "w"), indent=1)
h = collections.Counter(x["handle"] for x in sel)
print(len(sel), "crops from", len(h), "creators; most from one:", h.most_common(4))
