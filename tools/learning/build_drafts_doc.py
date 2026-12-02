"""Build / refresh the Google Doc of reply drafts from output/stage_batch.json + output/drafts/*.json.
Re-running updates the same doc (id in output/drafts_doc_id.txt). Safe to run any time (shows 'drafting...' for missing drafts)."""
import html, json, pathlib, sys, time
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "order_status"))
import story_check as sc
from googleapiclient.http import MediaFileUpload

OUT = HERE / "output"
DRAFTS = OUT / "drafts"; DRAFTS.mkdir(exist_ok=True)
TITLE = "Gigi reply drafts - In Conversation & Reached Out"
batches = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(OUT.glob("stage_batch*.json"))]
batch = {"taken": ", ".join(b.get("taken", "") for b in batches), "skip": 5,
         "threads": sorted([t for b in batches for t in b["threads"]], key=lambda t: t["position"])}
e = html.escape

def para(t):
    return "<br>".join(e(x) for x in (t or "").split("\n"))

parts = [f"<h1>{TITLE}</h1>",
         f"<p><i>Snapshot of the inbox taken {batch.get('taken','')} (In Conversation + Reached Out, newest first). "
         f"Drafts #{batch['threads'][0]['position'] if batch['threads'] else ''}-#{batch['threads'][-1]['position'] if batch['threads'] else ''}. Updated {time.strftime('%d %b %H:%M')}.</i></p>",
         "<p>Open the thread link, paste the draft, adjust anything marked [CHECK]. Nothing was sent or saved in Saral.</p>"]
done = waiting = 0
for t in batch["threads"]:
    f = DRAFTS / f"{t['position']:03d}.json"
    d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    name = (d or {}).get("name") or t.get("display_name") or t["email"]
    parts.append(f"<h2>#{t['position']} {e(name)}</h2>")
    parts.append(f'<p><b>Thread:</b> <a href="{t["thread_url"]}">open in Saral</a> &nbsp;|&nbsp; <b>Stage:</b> {e(t["stage"])}'
                 + (f' &nbsp;|&nbsp; <b>Instagram:</b> <a href="https://www.instagram.com/{t["instagram"]}/">@{e(t["instagram"])}</a>' if t.get("instagram") else "")
                 + "</p>")
    if not d:
        parts.append("<p><i>Drafting...</i></p>"); continue
    if d.get("status") == "no_reply_needed":
        waiting += 1
        parts.append(f"<p><b>No reply needed:</b> {e(d.get('reason',''))}</p>"); continue
    done += 1
    parts.append(f"<p><b>Her last message:</b> {e(d.get('her_last',''))}</p>")
    parts.append(f"<p><b>Job of this reply:</b> {e(d.get('job',''))}</p>")
    if d.get("personal_detail"):
        parts.append(f"<p><b>Personal detail used:</b> {e(d['personal_detail'])}"
                     + (f' (<a href="{d["personal_link"]}">post</a>)' if d.get("personal_link") else "") + "</p>")
    parts.append(f'<p><b>Draft:</b></p><div style="border-left:3px solid #e75480;padding-left:10px">{para(d.get("draft",""))}</div>')
    if d.get("checks"):
        parts.append("<p><b>Check before sending:</b></p><ul>" + "".join(f"<li>{e(c)}</li>" for c in d["checks"]) + "</ul>")
parts.insert(3, f"<p><b>Progress:</b> {done} drafted, {waiting} need no reply, {len(batch['threads']) - done - waiting} in progress.</p>")
doc = '<!doctype html><html><head><meta charset="utf-8"></head><body style="font-family:Arial;font-size:11pt">' + "\n".join(parts) + "</body></html>"
local = OUT / "drafts_doc.html"; local.write_text(doc, encoding="utf-8")
drive = sc.Drive()
idf = OUT / "drafts_doc_id.txt"
media = MediaFileUpload(str(local), mimetype="text/html", resumable=False)
if idf.exists():
    fid = idf.read_text().strip(); drive.svc.files().update(fileId=fid, media_body=media).execute()
else:
    fid = drive.svc.files().create(body={"name": TITLE, "mimeType": "application/vnd.google-apps.document"},
                                   media_body=media, fields="id").execute()["id"]
    idf.write_text(fid)
print(f"{done} drafted, {waiting} no reply needed | ", drive.svc.files().get(fileId=fid, fields="webViewLink").execute()["webViewLink"])
