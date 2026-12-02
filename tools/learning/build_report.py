"""Build the learning report: report_main.html + per-creator appendix -> local HTML + Google Doc in the user's Drive.
Re-running updates the same Google Doc (id stored in output/report_doc_id.txt)."""
import html, json, pathlib, sys
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "order_status"))
import story_check as sc
from googleapiclient.http import MediaFileUpload

OUT = HERE / "output"
REPORT_DIR = HERE.parent.parent / "reports" / "learning"
REPORT_DIR.mkdir(parents=True, exist_ok=True)
TITLE = "Gigi email review - 7 Nov 2026"

main = (HERE / "report_main.html").read_text(encoding="utf-8")
rows = []
for i in range(1, 5):
    for a in json.load(open(OUT / "analysis" / f"batch_{i}.json", encoding="utf-8")):
        t = json.load(open(OUT / "threads" / f"{a['email'].lower()}.json", encoding="utf-8"))
        rows.append((t.get("name") or a.get("creator_name") or a["email"], a.get("stage_reached", ""), a.get("top_lesson", ""), t["thread_url"]))
rows.sort(key=lambda r: r[0].lower())
appendix = ["<h2>Appendix: one lesson per conversation</h2>",
            '<table border="1" cellpadding="4" cellspacing="0"><tr><th>Creator</th><th>Stage</th><th>Main lesson</th><th>Thread</th></tr>']
for name, stage, lesson, url in rows:
    appendix.append(f"<tr><td>{html.escape(name)}</td><td>{html.escape(stage)}</td><td>{html.escape(lesson)}</td>"
                    f'<td><a href="{url}">open</a></td></tr>')
appendix.append("</table>")
doc = ('<!doctype html><html><head><meta charset="utf-8"><title>' + TITLE + '</title></head>'
       '<body style="font-family:Arial;font-size:11pt">' + main + "\n".join(appendix) + "</body></html>")
local = REPORT_DIR / "gigi_email_review_2026-11-07.html"
local.write_text(doc, encoding="utf-8")

drive = sc.Drive()
id_file = OUT / "report_doc_id.txt"
media = MediaFileUpload(str(local), mimetype="text/html", resumable=False)
if id_file.exists():
    fid = id_file.read_text().strip()
    drive.svc.files().update(fileId=fid, media_body=media).execute()
else:
    fid = drive.svc.files().create(body={"name": TITLE, "mimeType": "application/vnd.google-apps.document"},
                                   media_body=media, fields="id").execute()["id"]
    id_file.write_text(fid)
link = drive.svc.files().get(fileId=fid, fields="webViewLink").execute()["webViewLink"]
print("rows:", len(rows)); print("local:", local); print("doc:", link)
