# Shared framework pieces (the user, 23 Nov). Exec'd by framework_content.py and product content files.
FW_CSS = """<style>
.tpf{display:grid;gap:12px;margin-top:16px}
.tpf .st{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:14px 16px}
.tpf .st h3{margin:0;font-size:18px;display:flex;gap:10px;align-items:baseline}
.tpf .st h3 .n{flex:0 0 auto;width:26px;height:26px;border-radius:999px;background:var(--pink);color:#fff;font:700 14px var(--body);display:inline-flex;align-items:center;justify-content:center}
.tpf .st h3 small{font:600 12px var(--body);color:var(--muted)}
.tpf .ln{margin:10px 0 0;background:var(--pinktint);border-radius:12px;padding:10px 12px;font-weight:500}
.tpf .eg{margin:8px 0 0;padding-left:18px;color:var(--fg)}
.tpf .eg li{margin-top:2px}
.tpf .opt{margin:8px 0 0;font-size:14px}
.tpf .tag{display:inline-block;margin-top:8px;font-size:11px;letter-spacing:.06em;text-transform:uppercase;font-weight:700;border-radius:6px;padding:2px 7px;background:var(--tint);color:var(--teal)}
.fwnote{margin-top:16px;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:14px 16px}
.fwnote h3{margin:0 0 6px;font-size:18px}
.fwnote ul{margin:0;padding-left:18px}
</style>"""


def step(n, title, sub, line, eg=None, opt=None, same=False):
    e = ('<ul class="eg">' + ''.join(f'<li>{x}</li>' for x in eg) + '</ul>') if eg else ''
    o = f'<p class="opt"><b>Optional extra:</b> {opt}</p>' if opt else ''
    t = '<span class="tag">Same for every creator</span>' if same else ''
    s = f' <small>{sub}</small>' if sub else ''
    return (f'<div class="st"><h3><span class="n">{n}</span><span>{title}{s}</span></h3>'
            f'<p class="ln">{line}</p>{e}{o}{t}</div>')


DEAL = ("\"I got this from Gloot and they are running a huge 60% off Black Friday sale! "
        "Just click the link here to shop the sale. It's only for a limited time. And use code VIPBABE to access the website.\"")
# BF (the user, 23 Nov): discount codes don't apply during Black Friday, so no "my code / extra 10%" line. Restore after the sale only on his word.

# Story note (the user, 23 Nov): shown at the top of every framework.
STORY_NOTE = ('<div class="fwnote" style="margin:0 0 12px"><h3>For a story 🎥</h3><ul>'
              '<li>These versions are made for stories: 2 or 3 slides.</li>'
              '<li>The offer part (mentioned below) gets its own slide, as it includes a link sticker.</li>'
              '<li>Discount codes don\'t apply during the Black Friday sale, so there\'s no need to mention your code. '
              'Your sales are still tracked through your link.</li>'
              '<li>Keep it casual, in whatever your natural style is, just like you would to someone on FaceTime.</li>'
              '<li><b>Website Access code: VIPBABE</b>, which can go on the offer slide.</li>'
              '</ul></div>')

# Story note moved out of the product cards to the top of the Black Friday Week Ideas page, collapsible, open by default (the user, 24 Nov).
STORY_BOX = ('<style>details.story ul.storyl{margin:0;padding:0 0 14px 20px}details.story ul.storyl li{margin-top:6px}</style>'
             '<details class="fwk story" open><summary><h2 class="sec-title">For a story 🎥</h2><span class="chev" aria-hidden="true"></span></summary>'
             + STORY_NOTE.split('<ul>', 1)[1].replace('</ul></div>', '').join(['<ul class="storyl">', '</ul>']) + '</details>')



# Collapsible framework block for product tabs (the user, 23 Nov): sits right below Best practices (nav.py moves it there),
# opens/closes from the top (summary) and from the bottom (Close button). Collapsed by default.
FWK_CSS = """<style>
details.fwk{margin:12px 0 4px;border:1px solid var(--line);border-radius:16px;background:var(--surface);padding:0 14px}
details.fwk>summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 0;min-height:44px}
details.fwk>summary::-webkit-details-marker{display:none}
details.fwk>summary h2{font-size:20px;margin:0}
details.fwk .chev,details.fwk .fwk-close{flex:0 0 auto;font:700 12px var(--body);color:var(--pink);background:var(--pinktint);border:0;border-radius:999px;padding:5px 10px;cursor:pointer}
details.fwk>summary .chev::after{content:"Hide ▴"}
details.fwk:not([open])>summary .chev::after{content:"Show ▾"}
details.fwk .fwk-foot{display:flex;justify-content:center;padding:14px 0}
details.fwk .fwk-close{min-height:40px;padding:0 18px;font-size:13px}
details.fwk .tpf{margin-top:0}
</style>"""
FWK_JS = """<script>document.querySelectorAll('details.fwk .fwk-close').forEach(function(b){b.addEventListener('click',function(){
var d=b.closest('details.fwk');d.open=false;var r=d.getBoundingClientRect();if(r.top<0)window.scrollBy({top:r.top-70,behavior:'smooth'});});});</script>"""


def fwk(title, inner):
    return (f'<details class="fwk"><summary><h2 class="sec-title">{title}</h2><span class="chev" aria-hidden="true"></span></summary>'
            + inner + '<div class="fwk-foot"><button type="button" class="fwk-close">Close ▴</button></div></details><!--/fwk-->')
