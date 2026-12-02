import json, html, itertools, pathlib
R = pathlib.Path(__file__).resolve().parents[2]
sel = json.load(open(R / "tools/story_vision/refs/selected.json"))
groups = []
for label, items in itertools.groupby(sel, key=lambda x: x["label"]):
    cards = "".join(
        f'<figure><img src="../tools/story_vision/refs/candidates/{x["file"]}" loading="lazy" alt="{html.escape(label)}">'
        f'<figcaption><b>#{x["idx"]}</b> @{html.escape(x["handle"])}</figcaption></figure>' for x in items)
    items = list(items) if False else None
    groups.append(f'<h2>{html.escape(label)}</h2><div class="g">{cards}</div>')
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gloot reference crops</title><style>
:root{{--bg:#faf7f8;--fg:#231a1f;--muted:#6f6168;--line:#eadfe4;--card:#fff}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151214;--fg:#f1eaee;--muted:#b3a5ac;--line:#352c31;--card:#1e1a1c}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif}}main{{max-width:1100px;margin:0 auto;padding:20px 16px}}
h1{{font-size:22px;margin:0 0 4px}}h2{{font-size:16px;margin:22px 0 8px}}p{{color:var(--muted);margin:0}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:10px}}
figure{{margin:0;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}}
img{{width:100%;aspect-ratio:1;object-fit:contain;background:#000;display:block}}figcaption{{padding:5px 8px;font-size:12px;color:var(--muted);overflow-wrap:anywhere}}
figcaption b{{color:var(--fg)}}</style></head><body><main>
<h1>Gloot reference crops ({len(sel)})</h1><p>Taken from tagged Gloot stories only. Tell me any numbers to remove, or products that are missing.</p>
{''.join(groups)}</main></body></html>"""
(R / "reports/story_vision_refs.html").write_text(page, encoding="utf-8")
print("ok")
