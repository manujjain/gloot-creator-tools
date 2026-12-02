"""Builds the offline Word doc of Delivered creators who posted a Gloot story (proof).
Reads <folder>/entries.json:
  [{"handle", "name", "products", "tagged", "note",
    "creator_image": "file.png" | null,  "brand_image": "file.png" | null}]
and optional <folder>/checked.json {handle: result} for the full checklist.
Run: python tools/order_status/build_story_doc.py reports/story_check_2026-11-05
"""
import sys, json, pathlib
from docx import Document
from docx.shared import Cm, Pt

folder = pathlib.Path(sys.argv[1])
entries = json.loads((folder / "entries.json").read_text(encoding="utf-8"))
checked = json.loads((folder / "checked.json").read_text(encoding="utf-8")) if (folder / "checked.json").exists() else {}

doc = Document()
doc.add_heading("Gloot story check - Delivered creators", 0)
doc.add_paragraph(f"Checked {folder.name.replace('story_check_', '')}. "
                  f"{len(entries)} of {len(checked) or '?'} Delivered creators posted a Gloot story. "
                  "Each shows the creator's own story and, where Gloot reposted it, the @glootgirl version.")

for e in entries:
    doc.add_heading(f"@{e['handle']} - {e['name']}", 1)
    doc.add_paragraph(f"Instagram: https://www.instagram.com/{e['handle']}/")
    doc.add_paragraph(f"Delivered products: {e['products']}")
    doc.add_paragraph(f"Tagged @glootgirl: {e['tagged']}")
    if e.get("note"):
        doc.add_paragraph(e["note"])
    t = doc.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text = "Creator's own story"
    t.rows[0].cells[1].text = "Reposted on @glootgirl"
    for col, key in ((0, "creator_image"), (1, "brand_image")):
        cell = t.rows[1].cells[col]
        if e.get(key):
            cell.paragraphs[0].add_run().add_picture(str(folder / e[key]), width=Cm(7.5))
        else:
            cell.text = "Not reposted by @glootgirl" if key == "brand_image" else "Not found"

if checked:
    doc.add_heading("All Delivered creators checked", 1)
    t = doc.add_table(rows=1, cols=2)
    t.style = "Table Grid"
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Creator", "Result"
    for h, r in checked.items():
        row = t.add_row().cells
        row[0].text, row[1].text = "@" + h, r

out = folder / (sys.argv[2] if len(sys.argv) > 2 else "Gloot story check.docx")
doc.save(out)
print(out)
