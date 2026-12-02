"""ONE-TIME (the user 30 Nov 2026): put each creator's phone number into her Saral address, so future orders carry it.
Source: reports/Gloot backdated orders (updated) (1).xlsx  (Order ID, Name, Phone = 9 digits, Email).

Steps per creator (recorded from the user doing it on Jada C114, tools/order_status/output/phone_record.jsonl):
  1. email -> her row in data/creators.csv -> saral_profile link (none / two rows -> SKIP)
  2. open the profile, click the pencil in the "🏠" address row ONLY (button.copy-btn next to the address)
  3. the "Add Address" window must open (else SKIP)
  4. read the current phone: same number -> SKIP "already set"; a DIFFERENT number -> SKIP "has other number" (never overwritten)
  5. flag -> South Africa (+27); clear the phone box; type 27 + the 9 digits; the box must show +27 <her 9 digits>
  6. DRY RUN (default): click Cancel, nothing saved.  --apply: click Save, wait for Saral's
     POST /dashboard/profile/address/update reply and check it returns status true + phone "27<9 digits>".
Never touches any other field, page or button. Log: tools/order_status/output/phone_add_log.jsonl

  python tools/order_status/saral_add_phones.py                 # dry run, all rows
  python tools/order_status/saral_add_phones.py --only a@b.com  # one creator
  python tools/order_status/saral_add_phones.py --apply         # real run (only on the user's word, after the dry run)
  add --show to watch it in a visible window
"""
import argparse, csv, json, re, time, pathlib
import openpyxl
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
SESSION = ROOT / "tools" / "order_status" / "saral_session.json"
XLSX = ROOT / "reports" / "Gloot backdated orders (updated) (1).xlsx"
LOG = ROOT / "tools" / "order_status" / "output" / "phone_add_log.jsonl"

ap = argparse.ArgumentParser()
ap.add_argument("--apply", action="store_true")
ap.add_argument("--only", nargs="*")
ap.add_argument("--show", action="store_true")
ap.add_argument("--overwrite", nargs="*", default=[], help="emails whose existing (wrong) number may be replaced (the user's word)")
ap.add_argument("--profile", nargs="*", default=[], help="email=profile_url overrides given by the user")
a = ap.parse_args()


def nine(ph):
    d = re.sub(r"\D", "", str(ph or ""))
    if d.startswith("27") and len(d) == 11: d = d[2:]
    if d.startswith("0") and len(d) == 10: d = d[1:]
    return d


def rows():
    cs = {}
    for r in csv.DictReader(open(ROOT / "data" / "creators.csv", encoding="utf-8")):
        cs.setdefault(r["email"].strip().lower(), []).append(r)
    ws = openpyxl.load_workbook(XLSX, data_only=True).active
    for row in ws.iter_rows(min_row=2, values_only=True):
        oid, name, ph, em = (list(row) + [None] * 4)[:4]
        if not em and not ph: continue
        em = str(em or "").strip().lower()
        m = cs.get(em, [])
        yield {"order": oid, "name": name, "email": em, "digits": nine(ph),
               "cid": m[0]["creator_id"] if len(m) == 1 else "", "profile": m[0]["saral_profile"] if len(m) == 1 else "",
               "rows": len(m)}


ADDRESS_PENCIL = r"""() => {
  const rows = [...document.querySelectorAll('div.email-div')].filter(d => (d.innerText || '').trim().startsWith('🏠'));
  if (rows.length !== 1) return 'address rows: ' + rows.length;
  const btns = [...rows[0].querySelectorAll('button.copy-btn')].filter(b => b.querySelector('svg[data-testid=EditIcon]') && b.offsetParent);
  if (btns.length !== 1) return 'address pencils: ' + btns.length;
  btns[0].setAttribute('data-gloot-addr', '1'); return 'ok';
}"""

log = LOG.open("a", encoding="utf-8")
def note(rec):
    rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "apply": a.apply, **rec}
    log.write(json.dumps(rec, ensure_ascii=False) + "\n"); log.flush()
    print(f"{rec['result']:<22} {rec.get('cid',''):<5} {rec.get('email','')}  {rec.get('detail','')}", flush=True)

OVR = dict(x.split("=", 1) for x in a.profile)
OVW = [x.lower() for x in a.overwrite]
todo = [r for r in rows() if not a.only or r["email"] in [x.lower() for x in a.only]]
print(f"{'APPLY' if a.apply else 'DRY RUN'}: {len(todo)} creator(s)\n", flush=True)

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=not a.show)
    ctx = b.new_context(storage_state=str(SESSION), viewport={"width": 1400, "height": 900})
    page = ctx.new_page()
    for r in todo:
        base = {"cid": r["cid"], "email": r["email"], "order": r["order"], "phone": "27" + r["digits"]}
        if r["email"] in OVR:
            r["profile"], r["rows"] = OVR[r["email"]], 1; base["profile_override"] = r["profile"]
        if len(r["digits"]) != 9: note({**base, "result": "SKIP bad number", "detail": r["digits"]}); continue
        if r["rows"] != 1 or not r["profile"].startswith("https://app.getsaral.com/dashboard/profile/"):
            note({**base, "result": "SKIP no profile", "detail": f"rows={r['rows']}"}); continue
        try:
            page.goto(r["profile"], wait_until="domcontentloaded")
            page.wait_for_selector("div.email-div", timeout=30000); page.wait_for_timeout(2500)
            # Saral cuts long emails ("michelledevilliers1613@gmail.c..."): accept a cut prefix of 15+ chars too
            body = page.inner_text("body").lower()
            cut = [m.group(1) for m in re.finditer(r"([\w.+-]+@[\w.-]*)(?:\.\.\.|…)", body)]
            if r["email"] not in body and not any(len(c) >= 15 and r["email"].startswith(c) for c in cut):
                note({**base, "result": "SKIP email not on page"}); continue
            res = page.evaluate(ADDRESS_PENCIL)
            if res != "ok": note({**base, "result": "SKIP pencil", "detail": res}); continue
            page.click("[data-gloot-addr='1']")
            modal = page.locator("div.modal-container").filter(has_text="Add Address").last
            modal.wait_for(timeout=10000)
            box = modal.locator(".react-tel-input input.phone-input")
            if box.count() != 1: note({**base, "result": "SKIP no phone box", "detail": box.count()}); continue
            cur = re.sub(r"\D", "", box.input_value())
            if cur == "27" + r["digits"]:
                modal.get_by_role("button", name="Cancel").click(); note({**base, "result": "SKIP already set"}); continue
            if len(cur) > 3 and r["email"] not in OVW:   # something more than just a country code
                modal.get_by_role("button", name="Cancel").click(); note({**base, "result": "SKIP has other number", "detail": cur}); continue
            if len(cur) > 3: base["replaced"] = cur
            modal.locator(".react-tel-input .selected-flag").click()
            modal.locator("li.country", has=page.locator("span.country-name", has_text=re.compile(r"^South Africa$"))).first.click()
            box.click(); box.press("Control+A"); box.press("Backspace")
            box.type("27" + r["digits"], delay=40)
            page.wait_for_timeout(400)
            shown = re.sub(r"\D", "", box.input_value())
            if shown != "27" + r["digits"]:
                modal.get_by_role("button", name="Cancel").click(); note({**base, "result": "FAILED box shows", "detail": box.input_value()}); continue
            if not a.apply:
                modal.get_by_role("button", name="Cancel").click()
                note({**base, "result": "DRY would save", "detail": box.input_value() if False else "+" + shown}); continue
            with page.expect_response(lambda x: "/dashboard/profile/address/update" in x.url and x.request.method == "POST", timeout=20000) as rinfo:
                modal.get_by_role("button", name="Save").click()
            resp = rinfo.value; body = resp.json()
            got = ((body.get("data") or {}).get("addressDetail") or {}).get("phone")
            ok = resp.status == 200 and body.get("status") is True and got == "27" + r["digits"]
            note({**base, "result": "SAVED" if ok else "FAILED save", "detail": f"status={resp.status} phone={got}"})
            page.wait_for_timeout(1500)
        except Exception as e:
            note({**base, "result": "ERROR", "detail": str(e)[:200]})
    b.close()
print("\ndone. log:", LOG)
