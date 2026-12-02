import json, glob, re, html, sys, os
OUT = sys.argv[1]
BASE = r"C:/projects/Glootnu agent/gloot-influence-os/tools/learning/output/"

doc = open(BASE + "drafts_doc.html", encoding="utf-8").read()
links = {}
for m in re.finditer(r'<h2>#(\d+) ([^<]+)</h2>\s*<p>(.*?)</p>', doc, re.S):
    urls = re.findall(r'href="([^"]+)"', m.group(3))
    links[int(m.group(1))] = urls

SB3 = {}
for _fn in ("stage_batch_3.json", "stage_batch_4.json", "stage_batch_5.json"):
    if os.path.exists(BASE + _fn):
        SB3.update({t["position"]: t for t in json.load(open(BASE + _fn, encoding="utf-8"))["threads"]})
REPLACED = set()
cards = []
for f in sorted(glob.glob(BASE + "drafts/*.json")):
    d = json.load(open(f, encoding="utf-8"))
    p = d["position"]
    if "draft_a" in d:
        t3 = SB3.get(p, {})
        if not t3 and links.get(p):
            u0 = links[p]; t3 = {"thread_url": u0[0], "instagram": (u0[1].rstrip("/").split("/")[-1] if len(u0) > 1 else None)}
        cards.append(dict(id=f"c{p}", num=f"#{p}", name=d["name"], last=d.get("her_last"),
                          draft=d.get("draft_a"), draft_b=d.get("draft_b"), personal=d.get("personal") or [], draft_c=d.get("draft_c"), personal_c=d.get("personal_c"), c_note=d.get("c_note"),
                          checks=d.get("checks") or [], saral=t3.get("thread_url", ""),
                          ig=f'https://www.instagram.com/{t3["instagram"]}/' if t3.get("instagram") else "",
                          group="latest" if p >= 84 else ("new" if p >= 45 else "queue")))
        if d.get("replaces"): REPLACED.add(d["replaces"])
        continue
    u = links.get(p, [])
    pers = [{"line": d.get("personal_detail", ""), "source_link": d["personal_link"], "context": ""}] if d.get("personal_link") else []
    cards.append(dict(id=f"c{p}", num=f"#{p}", name=d["name"], last=d.get("her_last"),
                      draft=d.get("draft"), checks=d.get("checks") or [], personal=pers, draft_c=d.get("draft_c"), personal_c=d.get("personal_c"), c_note=d.get("c_note"),
                      saral=u[0] if u else "", ig=u[1] if len(u) > 1 else "", group="queue"))

# newer drafts from today's session (open-drafts.md)
t = next(c for c in cards if c["num"] == "#28")
t.update(num="#28", draft="""Hi Tshego,

Thank you so much, and I really appreciate you being so open about what fits your page!

Your first order is already placed, so that one will go out as it is. But yes, we'd love for you to try our weight-management products too. I'll send them with your second order, which should be coming your way very soon.

Can't wait to hear what you think of everything!

Best,
Gigi""", checks=["You're promising a second order \"very soon\" with no date. Make sure you're comfortable with that.",
                 "She thinks the first order has already gone out (\"thank you for sending\"). The draft gently says it \"will go out as it is\".",
                 "Decide which weight-management products go in the second order. Keep them sugar-free if possible (her bio says \"I don't eat sugar\").",
                 "Address has no town (9707 suggests Clarens, Free State) and is a staff house inside Golden Gate Highlands National Park. Check the courier delivers there."],
         last="9 Nov 16:41: thanks for the products, but they're wellness/energy focused. Asks to also try our weight-management products, which fit her content better. (Your 16:31 order-placed email is logged as sent.)",
         group="today", did="D-20261109-08")

today = [
    dict(id="nelie", num="C007", did="D-20261109-06", name="Nelie", group="today",
         saral="https://app.getsaral.com/dashboard/inbox?threadId=1a1aab46281e5477", ig="",
         last="Declined gifting / commission-only after promoting Gloot through 2025 with her own purchases; asks for a paid collaboration.",
         draft="""Hi Nelie,

Thank you for sharing this so openly, and for the reels. I loved the content, and it means a lot that you've been sharing Gloot with your own money all through 2025. So glad the protein water is still a favourite!

I completely understand where you're coming from. Paid collaborations are handled by a separate team on our side, so that isn't something I can offer from here. [CHECK: do you want to pass her request to that team? If so, add a line, but no promise of payment or timeline.]

What I can do is bring you on as an affiliate with 15% commission from day one, no need to wait for a first post. I'll also share viral content ideas with you, and send you products like our gummies, which have real potential to go viral. Then after your first 2 posts, I'll move you straight up to 25% commission.

If that sounds good, just send me your full name, delivery address (with postal code) and a cell number for the courier, and I'll get everything set up. Either way, thank you for all the love you've shown Gloot 💛

Best,
Gigi""",
         checks=["Pass her paid-collab request to the other team? If not, delete the bracket.",
                 "Add Protein Water (her favourite) to the package alongside the gummies?",
                 "\"No need to wait for a first post\" is the agent's wording, not yours."]),
    dict(id="mihlali", num="C008", did="D-20261109-09", name="Mihlali", group="today", saral="https://app.getsaral.com/dashboard/inbox?threadId=1a1bf4dac5ab8463", ig="",
         last="9 Nov 16:00: so excited to be part of the VIP ambassador program, can't wait for the package and the viral gummies. (Your 15:52 VIP email is logged as sent.)",
         draft="""Hi Mihlali,

Yay, so happy to have you on board! I can't wait for you to try everything, especially the gummies ✨

Best,
Gigi""",
         checks=["Status set to address_received, tier premium (VIP 25%). Her Sathi code isn't issued yet."]),
]
cards = today + [t] + [c for c in cards if c is not t]

import os
VP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "variants.json")
VAR = json.load(open(VP, encoding="utf-8")) if os.path.exists(VP) else {}
DET = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "details.json"), encoding="utf-8"))

RP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rejected.json")
REJ = {k.lower(): v for k, v in (json.load(open(RP, encoding="utf-8")) if os.path.exists(RP) else {}).items()}
TINFO = {}
for _f in glob.glob(BASE + "stage_batch*.json"):
    for _t in json.load(open(_f, encoding="utf-8"))["threads"]:
        _last = max([m.get("date", "") for m in _t.get("messages", []) if not m.get("ours")] or [""])
        TINFO[f'c{_t["position"]}'] = ((_t.get("email") or "").lower(), _last)
REJECTED, REJ_NEW = set(), set()
for _c in cards:
    _em, _last = TINFO.get(_c["id"], ("", ""))
    if _em and _em in REJ:
        if _last and _last[:19] > REJ[_em].get("at", "")[:19]:
            REJ_NEW.add(_c["id"])
        else:
            REJECTED.add(_c["id"])
SPLITS = {}
SP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sent.json")
SENT = set(json.load(open(SP, encoding="utf-8"))) if os.path.exists(SP) else set()

def details(cid):
    d = DET.get(cid)
    if not d: return "", "", 0
    f = [("name","Full name"),("address","Address"),("code","Postal code"),("phone","Phone")]
    miss = [lab for k, lab in f if not d.get(k)]
    if len(miss) == 4:
        tag = '<span class="chip none">No details yet</span>'
    elif miss:
        tag = '<span class="chip miss">Missing: ' + ", ".join(m.lower() for m in miss) + '</span>'
    else:
        tag = '<span class="chip ok">Details complete</span>'
    rows = "".join(f'<dt>{lab}</dt><dd class="{"" if d.get(k) else "gap"}">{html.escape(d.get(k) or "missing")}</dd>' for k, lab in f)
    note = f'<p class="dnote">{html.escape(d["note"])}</p>' if d.get("note") else ""
    block = f'<div class="deliv"><span class="lbl">Delivery details</span>{"" if len(miss)==4 else f"<dl>{rows}</dl>"}{note}</div>'
    return tag, block, (1 if miss else 0)


CATALOG = [
 ("Protein Water+ Burn",""),("Protein Water",""),
 ("Snooze Gummies","for your nightly wind-down"),("Beauty Gummies",""),
 ("Loaded Water Hydrate","sachets"),("Loaded Water Creatine","sachets"),("Loaded Water Collagen","sachets"),
 ("Sparkling Energy",""),("Flat Tummy Tea",""),("Flat Tummy Toner",""),("Flat Tummy Fibre",""),("30 Day Flat Tummy Transformation","")]
PNAMES=[n for n,_ in CATALOG]
def split_products(text):
    if not text: return None
    paras = text.split("\n\n")
    for pi, para in enumerate(paras):
        sents = re.split(r'(?<=[.!?])\s+(?=[A-Z\[])', para)
        for si, snt in enumerate(sents):
            found = [n for n in PNAMES if n in snt and not any(n!=m and n in m and m in snt for m in PNAMES)]
            if not found: continue
            m = re.search(r"\bI(?:'m| am| will|'ll)\b", snt)
            if not m or not re.search(r"put(?:ting)? together|send|includ|pack|mix", snt): continue
            lead = snt[:m.start()]
            fut = bool(re.match(r"I(?:'ll| will)", snt[m.start():]))
            before = "\n\n".join(paras[:pi] + ([" ".join(sents[:si])] if si else []))
            sep_b = ("\n\n" if not si else " ") if before else ""
            if si and pi: before = "\n\n".join(paras[:pi]) + "\n\n" + " ".join(sents[:si])
            elif si: before = " ".join(sents[:si])
            else: before = "\n\n".join(paras[:pi])
            rest_s = " ".join(sents[si+1:])
            after = (" " + rest_s if rest_s else "") + ("\n\n" + "\n\n".join(paras[pi+1:]) if pi+1 < len(paras) else "")
            if si: pre = before + " "
            elif before: pre = before + "\n\n"
            else: pre = ""
            order = sorted(found, key=lambda n: snt.find(n))
            if pre + snt + after != text: continue
            return {"pre": pre, "lead": lead, "fut": fut, "post": after, "init": order, "orig": snt}
    return None

def mark(s):
    s = html.escape(s)
    return re.sub(r'\[CHECK[^\]]*\]', lambda m: f'<mark>{m.group(0)}</mark>', s)

def card(c):
    if not c.get("draft"):
        return f'''<article class="card quiet" id="{c["id"]}"><header><span class="num">{c["num"]}</span><h3>{html.escape(c["name"])}</h3><span class="chip ok">No reply needed</span></header></article>'''
    n_open = len(re.findall(r'\[CHECK', c["draft"])) + sum(1 for x in c["checks"] if "CHECK" in x)
    chip = f'<span class="chip warn">{n_open} to decide</span>' if n_open else '<span class="chip ok">Ready</span>'
    did = f'<span class="did">{c["did"]}</span>' if c.get("did") else ""
    lk = []
    if c["saral"]: lk.append(f'<a href="{c["saral"]}" target="_blank" rel="noopener">Open thread in Saral ↗</a>')
    if c["ig"]: lk.append(f'<a href="{c["ig"]}" target="_blank" rel="noopener">Instagram ↗</a>')
    checks = "".join(f"<li>{mark(x)}</li>" for x in c["checks"])
    v = VAR.get(c["id"]) or {}
    b = v.get("b")
    pers = c.get("personal") or []
    pblock = ""
    if pers:
        items = "".join(f'<li><span class="popt">{"Option " + str(i+1) if c.get("draft_b") else "Used"}</span> {html.escape(x.get("context") or x.get("line") or "")}' + (f' <a href="{html.escape(x["source_link"])}" target="_blank" rel="noopener">View post ↗</a>' if x.get("source_link") else "") + '</li>' for i, x in enumerate(pers))
        pblock = f'<div class="pers"><span class="lbl">Personal line from</span><ul>{items}</ul></div>'
    if c.get("draft_b"):
        b = c["draft_b"]
    def box(txt, label):
        return f'''<div class="draftwrap" data-box="{label[0] if label[:1] in "ABC" else "A"}"><span class="vlbl">{label}</span><pre class="draft">{mark(txt)}</pre>
<button class="copy" type="button" data-src="{html.escape(txt, quote=True)}">Copy</button></div>'''
    dc = c.get("draft_c")
    cbox = box(dc, "C · Wellness angle") if dc else ""
    if b:
        la, lb = ("A · Personal option 1", "B · Personal option 2") if c.get("draft_b") else ("A · As written", "B · With “show you some love”")
        drafts = f'<div class="variants">{box(c["draft"], la)}{box(b, lb)}{cbox}</div>'
    elif dc:
        drafts = f'<div class="variants">{box(c["draft"], "A · As written")}{cbox}</div>'
    else:
        note = f'<p class="vnote">Only one version: {html.escape(v.get("note",""))}</p>' if v else ""
        drafts = box(c["draft"], "Draft") + note
    if not dc and c.get("c_note"):
        drafts += f'<p class="vnote">No version C: {html.escape(c["c_note"])}</p>'
    pc = c.get("personal_c")
    if pc:
        itc = f'<li><span class="popt">Option C</span> {html.escape(pc.get("context") or pc.get("line") or "")}' + (f' <a href="{html.escape(pc["source_link"])}" target="_blank" rel="noopener">View post ↗</a>' if pc.get("source_link") else "") + '</li>'
        pblock = (pblock.replace("</ul></div>", itc + "</ul></div>") if pblock else f'<div class="pers"><span class="lbl">Personal line from</span><ul>{itc}</ul></div>')
    spa = split_products(c["draft"]); spb = split_products(b) if b else None; spc = split_products(dc) if dc else None
    picker = ""
    if spa and (not b or spb) and (not dc or spc):
        SPLITS[c["id"]] = {"a": spa, "b": spb, "parts": [x for x in (spa, spb if b else None, spc if dc else None) if x]}
        chips = "".join(f'<label class="pchip"><input type="checkbox" value="{html.escape(n)}"{" checked" if n in spa["init"] else ""}> {html.escape(n)}</label>' for n in PNAMES)
        picker = f'''<details class="picker" data-card="{c["id"]}"><summary>Change products</summary>
<div class="pchips">{chips}</div>
<div class="pmode"><label><input type="radio" name="m-{c["id"]}" value="all" checked> Name every product</label>
<label><input type="radio" name="m-{c["id"]}" value="main"> Main product + extra goodies</label>
<label class="pmain">Main: <select></select></label></div>
<div class="poffer"><label><input type="checkbox" class="offer"> Offer Flat Tummy choice instead (14 Day KickStart / #1 Weight Loss Bundle / her own pick)</label>
<label><input type="checkbox" class="offerlinks" checked> Add links</label></div>
<div class="prow"><button type="button" class="papply">Rewrite email</button><button type="button" class="preset">Undo</button><span class="pstat" role="status"></span></div></details>'''
    dtag, dblock, dmiss = details(c["id"])
    if c["id"] in REJECTED:
        dtag = '<span class="chip sent">Rejected</span>' + dtag
    elif c["id"] in SENT:
        dtag = '<span class="chip sent">Replied</span>' + dtag
    if c["id"] in REJ_NEW:
        dtag = '<span class="chip miss">Rejected earlier · new follow-up</span>' + dtag
    return f'''<article class="card{' is-sent' if c["id"] in SENT else ''}" id="{c["id"]}" data-open="{1 if n_open else 0}" data-miss="{dmiss}" data-sent="{1 if c["id"] in SENT else 0}">
<header><span class="num">{c["num"]}</span><h3>{html.escape(c["name"])}</h3>{did}<span class="tags">{dtag}{chip}</span></header>
<p class="last"><span class="lbl">Her last message</span>{html.escape(c["last"] or "")}</p>
{dblock}
<div class="links">{" · ".join(lk)}</div>
{pblock}
{drafts}
{picker}
<details class="addons" data-card="{c["id"]}"><summary>Add lines</summary>
<input type="checkbox" class="ad-flat" hidden>
<label><input type="checkbox" class="ad-vip"> VIP offer (25% from day one)</label>
<label><input type="checkbox" class="ad-sorry"> "Sorry, I should have asked for this earlier"</label>
<label><input type="checkbox" class="ad-love"> "Show you some love" line (final email only)</label>
<label><input type="checkbox" class="ad-hear"> "Can't wait to hear back from you." close (when waiting on her)</label>
<div class="prow"><button type="button" class="ad-apply">Add to email</button><button type="button" class="ad-undo">Undo</button><span class="pstat" role="status"></span></div></details>
<form class="fb" data-who="{html.escape(c["name"])} {c["num"]}">
<div class="picks">{('<button type="button" class="pick done" data-t="Sent A as is">Sent A</button>' + ('<button type="button" class="pick done" data-t="Sent B as is">Sent B</button>' if b else '') + ('<button type="button" class="pick done" data-t="Sent C as is">Sent C</button>' if dc else '')) if (b or dc) else '<button type="button" class="pick done" data-t="Sent as is">Sent as is</button>'}<button type="button" class="pick sentbtn done" data-t="Already replied (sent text unknown; do not assume the draft was used)">Replied my own way</button></div>
<div class="rejrow"><button type="button" class="reject" data-t="Rejected: we won't reply">Reject (no reply)</button><span class="rejnote">Archives her and keeps her out of the queue unless she follows up.</span></div>
<label class="lbl" for="t-{c["id"]}">Changes for Claude</label>
<textarea id="t-{c["id"]}" rows="2" maxlength="3500" placeholder="e.g. shorter opener, add protein water"></textarea>
<div class="fbrow"><button type="submit" class="send">Send to Claude</button><span class="status" role="status"></span></div>
</form>
{f'<div class="checks"><span class="lbl">Check before sending</span><ul>{checks}</ul></div>' if checks else ''}
</article>'''

SENT = (SENT | REJECTED) - REJ_NEW
live = [c for c in cards if c["id"] not in SENT and c["id"] not in REPLACED]
arch = [c for c in cards if c["id"] in SENT or c["id"] in REPLACED]
latest_html = "".join(card(c) for c in sorted([c for c in live if c["group"] == "latest"], key=lambda c: -int(c["id"][1:])))
today_html = "".join(card(c) for c in live if c["group"] == "today")
queue_html = "".join(card(c) for c in live if c["group"] == "queue")
new_html = "".join(card(c) for c in live if c["group"] == "new")
arch_html = "".join(card(c) for c in arch)
idx = "".join(f'<a href="#{c["id"]}">{html.escape(c["name"])}</a>' for c in live)
total = sum(1 for c in live if c.get("draft"))

page = open(sys.argv[2], encoding="utf-8").read()
page = page.replace("{{SPLITS}}", json.dumps(SPLITS, ensure_ascii=False).replace("</", "<\/")).replace("{{CATALOG}}", json.dumps(dict(CATALOG), ensure_ascii=False))
page = page.replace("{{TODAY}}", today_html).replace("{{QUEUE}}", queue_html).replace("{{LATEST}}", latest_html or '<p class="vnote">No new replies yet.</p>').replace("{{NEW}}", new_html or '<p class="vnote">Batch 1 is being written.</p>').replace("{{INDEX}}", idx).replace("{{TOTAL}}", str(total)).replace("{{ARCHIVE}}", arch_html).replace("{{ARCHN}}", str(len(arch)))
open(OUT, "w", encoding="utf-8").write(page)
print("ok", total)
