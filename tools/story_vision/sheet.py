import json, sys, cv2, numpy as np
c = json.load(open("refs/candidates.json"))
S = 150
def sheet(items, out, cols=8):
    rows = (len(items) + cols - 1) // cols
    img = np.full((rows * (S + 22), cols * S, 3), 255, np.uint8)
    for n, (i, x) in enumerate(items):
        im = cv2.imread("refs/candidates/" + x["file"])
        h, w = im.shape[:2]; k = S / max(h, w)
        im = cv2.resize(im, (max(1, int(w * k)), max(1, int(h * k))))
        r, q = divmod(n, cols); y0, x0 = r * (S + 22), q * S
        img[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im
        cv2.putText(img, f"{i} {x['product'][:6]} {x['score']:.2f}", (x0 + 2, y0 + S + 16), cv2.FONT_HERSHEY_SIMPLEX, .38, (0, 0, 0), 1)
    cv2.imwrite(out, img)
idx = list(enumerate(c))
for p in range(0, len(idx), 48):
    sheet(idx[p:p + 48], f"refs/sheet_{p // 48}.jpg")
print(len(idx))
