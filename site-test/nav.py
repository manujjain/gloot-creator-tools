"""Product tabs shown at the top of every page. Run after build_ideas.py / build_gummies.py:
python nav.py  (from site/). Adds or refreshes the tab bar on each page in public/."""
import re

# Black Friday Week Ideas page removed from the menu after the sale (the user, 1 Dec); /framework redirects to / (build_gummies.py)
PAGES = [('index.html', 'Protein Water'), ('gummies.html', 'Snooze Gummies'), ('loaded-water.html', 'Loaded Water'), ('flat-tummy.html', 'Flat Tummy Fibre'), ('unboxing.html', 'Unboxing')]
CSS = """/* tabs-css */
.tabs{position:sticky;top:0;z-index:5;background:var(--bg);display:flex;gap:8px;overflow-x:auto;padding:12px 0;border-bottom:1px solid var(--line)}
.tabs a{flex:0 0 auto;font-size:14px;font-weight:700;padding:8px 14px;border-radius:999px;text-decoration:none;color:var(--muted);background:var(--surface);border:1px solid var(--line)}
.topbar{display:flex;justify-content:space-between;align-items:center;gap:12px;padding-top:12px}
.topbar .logo{display:block;width:110px;height:38px;background:var(--pink);-webkit-mask:url(img/gloot-logo.png) left center/contain no-repeat;mask:url(img/gloot-logo.png) left center/contain no-repeat}
.topbar a.login{font-size:13px;font-weight:700;padding:7px 14px;border-radius:999px;text-decoration:none;background:var(--fg);color:var(--bg)}
.fwbar{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:12px;min-height:46px;padding:10px 16px;border-radius:14px;background:var(--pink);color:#fff;font-weight:700;font-size:15px;text-decoration:none}
.fwbar .go{font-size:18px;line-height:1}
.fwbar[aria-current=page]{background:var(--pinktint);color:var(--pink);border:1.5px solid var(--pink)}
.tabs a[aria-current=page]{background:var(--pink);border-color:var(--pink);color:#fff}
"""

IOS = """/* ios-fix */
html{-webkit-text-size-adjust:100%;text-size-adjust:100%}
body{-webkit-tap-highlight-color:transparent}
.tabs{padding-top:max(12px,env(safe-area-inset-top));scrollbar-width:none;-webkit-overflow-scrolling:touch}
.tabs::-webkit-scrollbar{display:none}
.tabs a{min-height:40px;display:inline-flex;align-items:center}
.topbar a.login{min-height:36px;display:inline-flex;align-items:center}
.refs{-webkit-overflow-scrolling:touch}
li.btn-li{list-style:none;margin-left:-20px;margin-top:6px}
.gbtn{display:inline-flex;align-items:center;min-height:44px;padding:0 20px;border-radius:999px;background:var(--pink);color:#fff;font-weight:700;text-decoration:none}
.gbtn:hover{filter:brightness(1.05)}
"""

FX_CSS = """/* fx */
@media (prefers-reduced-motion:no-preference){
.topbar .logo{animation:beat 1.4s ease .35s 1}
@keyframes beat{0%,100%{transform:scale(1)}25%{transform:scale(1.1)}45%{transform:scale(.97)}65%{transform:scale(1.05)}}
.refs.nudge{animation:nudge 1.2s ease .3s 1}
@keyframes nudge{0%,100%{transform:translateX(0)}45%{transform:translateX(-28px)}}
}
.fxheart{position:fixed;pointer-events:none;z-index:60;font-size:16px;animation:fxfloat .9s ease-out forwards}
@keyframes fxfloat{from{opacity:1;transform:translate(-50%,-50%) scale(.7)}to{opacity:0;transform:translate(calc(-50% + var(--dx)),-70px) scale(1.15)}}
"""
FX_JS = """<script id="fx">(function(){
if(!('IntersectionObserver' in window)||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
var rows=document.querySelectorAll('.refs');
var io=new IntersectionObserver(function(es){es.forEach(function(en){if(!en.isIntersecting)return;var r=en.target;io.unobserve(r);
 if(r.scrollWidth>r.clientWidth+20)r.classList.add('nudge');});},{threshold:.5});
rows.forEach(function(r){io.observe(r);});
document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('.cp,.gbtn');if(!b)return;
 for(var k=0;k<6;k++){var h=document.createElement('span');h.className='fxheart';h.textContent='💗';
  h.style.left=ev.clientX+'px';h.style.top=ev.clientY+'px';h.style.setProperty('--dx',(Math.random()*80-40)+'px');h.style.animationDelay=(k*40)+'ms';
  document.body.appendChild(h);setTimeout(function(x){x.remove();}.bind(null,h),1200);}});
})();</script>"""

DESIGN_CSS = """/* design */
.good ul.sub,details.gtk ul.sub{margin:6px 0 2px;gap:4px;list-style:disc;color:var(--fg)}
"""  # design refresh undone 15 Nov; only sub-list spacing

GTK_CSS = """/* gtk */
details.gtk{margin:14px 0 4px;border:1px solid var(--line);border-radius:16px;background:var(--surface);padding:0 14px}
details.gtk>summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 0;min-height:44px}
details.gtk>summary::-webkit-details-marker{display:none}
details.gtk>summary h2{font-size:20px;margin:0}
details.gtk>summary .chev{flex:0 0 auto;font-size:12px;font-weight:700;color:var(--pink);background:var(--pinktint);border-radius:999px;padding:5px 10px}
details.gtk>summary .chev::after{content:"Hide ▴"}
details.gtk:not([open])>summary .chev::after{content:"Show ▾"}
details.gtk .gtk-body{padding-bottom:14px}
details.gtk .gtk-body ul{margin-top:0}
"""
GTK_JS = ''  # no remembered open state: Best practices always starts collapsed (the user, 23 Nov)


# Mobile design refresh (the user, 26 Nov; ideas from the Huron competitor-ideas site): slimmer header, idea cards,
# 2-column video grid, "jump to an idea" chips, floating back-to-ideas button. CSS/JS only: no wording changes.
DESIGN2_CSS = """/* design2: full revamp (the user, 26 Nov) */
:root{--bg:#fcfbfc;--surface:#fff;--soft:#f6f3f7;--fg:#1c1726;--muted:#6a6475;--line:#ebe6ee;--pink:#e0457b;--pinktint:#fdeef3;--wide:1080px;--read:760px}
@media (prefers-color-scheme:dark){:root{--bg:#121016;--surface:#1b1820;--soft:#18151d;--fg:#efeaf3;--muted:#a59fb0;--line:#2c2733;--pink:#ff6f9f;--pinktint:#3a1a28}}
html,body{overflow-x:clip}
body{background:var(--bg);color:var(--fg)}
.wrap{max-width:var(--wide)}
h1,h2,h3{letter-spacing:-.015em}
.fwbar{margin:0 calc(50% - 50vw);border-radius:0;min-height:40px;padding:8px max(16px,calc(50vw - var(--wide)/2));justify-content:center;gap:10px;font-size:14px;box-shadow:none;background:var(--pink);color:#fff;border:0}
.fwbar .go{font-size:15px}
.fwbar[aria-current=page]{background:var(--pinktint);color:var(--pink);border:0;border-bottom:1px solid var(--line)}
.sitehead{position:sticky;top:-52px;z-index:10;margin:0 calc(50% - 50vw);padding:0 max(16px,calc(50vw - var(--wide)/2));background:color-mix(in srgb,var(--bg) 90%,transparent);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.sitehead .topbar{height:52px;padding:0}
.topbar .logo{width:84px;height:28px}
.topbar a.login{font-size:12.5px;padding:0 14px;min-height:34px;background:transparent;color:var(--fg);border:1px solid var(--line)}
.tabs{position:static;border:0;background:none;-webkit-backdrop-filter:none;backdrop-filter:none;padding:4px 0 10px;gap:6px}
.tabs a{font-size:13.5px;font-weight:600;min-height:36px;padding:0 14px;border-radius:999px;border:1px solid transparent;background:var(--soft);color:var(--muted)}
.tabs a:hover{color:var(--fg)}
.tabs a[aria-current=page]{background:var(--fg);border-color:var(--fg);color:var(--bg)}
@media (min-width:900px){
 .sitehead{top:0;display:flex;align-items:center;gap:24px;height:64px}
 .sitehead .topbar{display:contents}
 .topbar .logo{order:1;flex:0 0 auto}
 .tabs{order:2;flex:1;justify-content:center;padding:0;overflow:visible}
 .topbar a.login{order:3;flex:0 0 auto}
}
header{padding-block:36px 8px;max-width:var(--read)}
.eyebrow{display:inline-block;font-size:11.5px;letter-spacing:.1em;color:var(--pink);background:var(--pinktint);padding:5px 10px;border-radius:999px}
h1{font-size:clamp(34px,7vw,56px);font-weight:800;line-height:1.05;margin-top:14px}
.lede{font-size:17px;margin-top:14px}
.hero-cta{display:flex;flex-wrap:wrap;align-items:center;gap:10px 18px;margin-top:22px}
.hero-cta .btn{display:inline-flex;align-items:center;min-height:46px;padding:0 22px;border-radius:12px;background:var(--pink);color:#fff;font-weight:700;font-size:15px;text-decoration:none}
.hero-cta .btn:hover{filter:brightness(1.06)}
.hero-cta .stat{font-size:14px;color:var(--muted)}
.hero-cta .stat b{color:var(--fg);font-family:var(--display);font-size:18px;margin-right:4px}
.benefits{margin-top:22px}
.benefits .b{background:var(--soft);border:0;border-radius:18px;padding:18px 18px 16px}
.benefits .b b{font-size:19px;color:var(--fg)}
.benefits .bl2{color:var(--muted);letter-spacing:.09em}
.prep{display:grid;gap:10px;margin:26px 0 6px}
details.gtk{margin:0;border:1px solid var(--line);border-radius:16px;background:var(--surface);padding:0 18px}
details.gtk>summary{min-height:56px}
details.gtk>summary h2{font-size:18px}
details.gtk .gtk-body>*{max-width:var(--read)}
details.gtk>summary .chev,details.fwk .chev,details.scr .chev{background:var(--soft);color:var(--fg)}
section{border-top:0;padding-block:28px}
.sec-title{font-size:clamp(24px,4vw,32px)}
.ideanav{display:flex;flex-wrap:wrap;gap:6px;margin:14px 0 6px}
.ideanav a{display:inline-flex;align-items:center;gap:7px;min-height:34px;padding:4px 13px;border-radius:999px;background:var(--surface);border:1px solid var(--line);color:var(--fg);font-size:13px;font-weight:600;text-decoration:none}
.ideanav a:hover{border-color:var(--pink)}
.ideanav a b{color:var(--pink);font-family:var(--display)}
.idea,.idea:first-of-type{background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:18px;margin-top:14px;scroll-margin-top:72px;box-shadow:0 1px 2px rgba(20,10,30,.04),0 8px 24px -18px rgba(20,10,30,.18)}
.idea h3{font-size:21px;line-height:1.2}
.idea h3 .num{display:inline-block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--pink);background:var(--pinktint);padding:3px 9px;border-radius:999px;vertical-align:3px;margin-right:4px}
.say{background:transparent;border-left:3px solid var(--pink);border-radius:0;padding:2px 0 2px 14px;margin-top:14px}
.say p{font-size:16.5px}
.refs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;overflow:visible;padding:14px 0 2px;scroll-snap-type:none}
.refs .ref{flex:none;position:relative}
.refs .ref video{border-radius:14px;background:var(--soft)}
.refs .ref .badge{position:absolute;top:8px;left:8px;margin:0;font-size:10px;padding:3px 7px;border-radius:999px;background:rgba(255,255,255,.94);box-shadow:0 1px 4px rgba(0,0,0,.18)}
.refs .ref .badge.g{color:var(--pink)}
.refs .ref .badge.o{color:#3d3747}
.refs .ref .who{font-size:12.5px;margin-top:7px;line-height:1.4}
.refs .ref .who span{display:block;color:var(--muted)}
.refs .ref .orig{color:var(--fg)}
.refs .ref .prod,.refs .ref .note{font-size:12px;line-height:1.35;color:var(--muted)}
.why{margin-top:16px;color:var(--muted)}
.keys{margin-top:8px}
.keys li::before{background:var(--pink)}
.endnote{text-align:center;padding-block:36px 8px}
.bye{font-size:22px}
@media (min-width:900px){
 #ideas{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}
 #ideas>.sec-title,#ideas>.ideanav{grid-column:1/-1}
 #ideas>.ideanav{margin:0}
 #ideas .idea{margin:0}
 .idea{padding:22px}
}
.wrap details.fwk{max-width:var(--read);margin-left:auto;margin-right:auto;border-radius:18px;padding:0 18px}
.wrap details.fwk.story{margin-top:22px}
.toideas{position:fixed;right:max(14px,env(safe-area-inset-right));bottom:max(16px,env(safe-area-inset-bottom));z-index:20;min-height:44px;padding:0 16px;border-radius:999px;border:0;background:var(--fg);color:var(--bg);font:700 13px var(--body);box-shadow:0 6px 18px -6px rgba(0,0,0,.35);opacity:0;transform:translateY(12px);pointer-events:none;transition:opacity .2s,transform .2s}
.toideas.on{opacity:1;transform:none;pointer-events:auto}
@media (max-width:560px){.hero-cta .btn{width:100%;justify-content:center}.hero-cta{gap:12px 18px}}
"""
DESIGN2_JS = """<script id="d2">(function(){
document.querySelectorAll('.idea h3 .num').forEach(function(n){var t=n.nextSibling;if(t&&t.nodeType===3)t.nodeValue=t.nodeValue.replace(/^\s*·\s*/,' ');});
var sec=document.getElementById('ideas');if(!sec)return;var ideas=sec.querySelectorAll('.idea');if(ideas.length<2)return;
var nav=document.createElement('nav');nav.className='ideanav';nav.setAttribute('aria-label','Jump to an idea');
ideas.forEach(function(d,i){d.id=d.id||('idea-'+(i+1));var h=d.querySelector('h3');var t=h?h.textContent.replace(/^\s*Idea\s*\d+\s*[·:-]?\s*/,''):'';
 var a=document.createElement('a');a.href='#'+d.id;a.innerHTML='<b>'+(i+1)+'</b>';a.appendChild(document.createTextNode(t));nav.appendChild(a);});
var t=sec.querySelector('.sec-title');(t||sec.firstChild).insertAdjacentElement(t?'afterend':'beforebegin',nav);
var b=document.createElement('button');b.type='button';b.className='toideas';b.textContent='Ideas \u2191';document.body.appendChild(b);
b.addEventListener('click',function(){sec.scrollIntoView({behavior:'smooth'});});
function f(){var r=nav.getBoundingClientRect();b.classList.toggle('on',r.bottom<0);}
addEventListener('scroll',f,{passive:true});f();
})();</script>"""


exec(open('design3.py', encoding='utf-8').read())  # D3_CSS, D3_JS: Option A cards + panel + brand filter (the user, 1 Dec)
PAGE_KEY = {'index.html': 'pw', 'gummies.html': 'sn', 'loaded-water.html': 'lw', 'flat-tummy.html': 'ft', 'unboxing.html': 'ub', 'links.html': 'links'}


def move_good(s):
    """Good to know -> collapsible block right under the tabs (open by default; hide is remembered). Closing line stays at the bottom."""
    import re as _re
    if '<details class="gtk"' in s:
        return s
    m = _re.search(r'<section class="good">\s*<h2 class="sec-title">(?:Good to know|Best practices)</h2>(.*?)</section>', s, flags=_re.S)
    if not m:
        return s
    inner = m.group(1)
    bye = _re.search(r'<p class="bye">.*?</p>', inner, flags=_re.S)
    body = inner.replace(bye.group(0), '') if bye else inner
    s = s[:m.start()] + (f'<section class="endnote">{bye.group(0)}</section>' if bye else '') + s[m.end():]
    block = f'<details class="gtk"><summary><h2 class="sec-title">Best practices</h2><span class="chev" aria-hidden="true"></span></summary><div class="gtk-body">{body}</div></details>'
    return s.replace('<div class="wrap">', '<div class="wrap">' + block, 1)


def tabs(current):
    links = ''.join(f'<a href="{"/" if f == "index.html" else "/" + f[:-5]}"{" aria-current=page" if f == current else ""}>{n}</a>'
                    for f, n in PAGES if f != 'framework.html')
    # Black Friday Ideas (renamed from Top Performers Framework, the user 24 Nov) = its own full-width pink bar above the product tabs (the user, 23 Nov)
    here = current == 'framework.html'
    fwbar = ''  # pink Black Friday bar removed after the sale (the user, 1 Dec)
    login = '<a class="login" href="https://glootnu.mysathi.app/ambassador/login/" target="_blank" rel="noopener">My profile</a>'  # Sathi ambassador login (the user, 1 Dec)
    js = ('<script>(function(){var n=document.querySelector(".tabs"),a=n&&n.querySelector("[aria-current]");'
          'if(a)n.scrollLeft=a.offsetLeft-n.offsetLeft-16;})();</script>')
    logo = '<a class="logo" href="/" aria-label="Gloot"></a>'
    banner = '<div style="background:#ffd54a;color:#222;font:700 12px var(--body);text-align:center;padding:6px;border-radius:0 0 10px 10px">TEST SITE: changes here are not live for creators</div>'
    return f'{banner}{fwbar}<div class="sitehead"><div class="topbar">{logo}{login}</div><nav class="tabs" aria-label="Products">{links}</nav></div><!--/sitehead-->{js}'


for f, _ in PAGES + [('links.html', None)]:
    p = 'public/' + f
    try:
        s = open(p, encoding='utf-8').read()
    except FileNotFoundError:
        continue
    s = re.sub(r'(<div style="background:#ffd54a.*?</div>)?(<a class="fwbar".*?</a>)?(<div class="sitehead">)?(<div class="topbar">.*?</div>)?(<a class="fwbar".*?</a>)?<nav class="tabs".*?</nav>(</div><!--/sitehead-->)?(<script>\(function\(\)\{var n=document.*?</script>)?', '', s, flags=re.S)
    # drop old nav + iPhone CSS (both always sit at the end of the first <style>), then add fresh copies
    s = re.sub(r'/\* (tabs-css|ios-fix) \*/.*?(?=</style>)', '', s, count=1, flags=re.S)
    s = re.sub(r'\.tabs\{position:sticky.*?\.tabs a\[aria-current=page\]\{[^}]*\}\n', '', s, flags=re.S)
    s = s.replace('</style>', CSS + IOS + FX_CSS + DESIGN_CSS + GTK_CSS + DESIGN2_CSS + D3_CSS + '</style>', 1)
    s = re.sub(r'<body[^>]*>', f'<body data-p="{PAGE_KEY.get(f, "x")}">', s, count=1)
    s = move_good(s)
    s = re.sub(r'<details class="gtk"( open)?>', '<details class="gtk">', s)  # collapsed by default (the user, 23 Nov; was open 20 Nov)
    # "What works in the best ones" -> same collapsible style, collapsed by default (the user, 23 Nov)
    s = re.sub(r'<section class="common">\s*<h2 class="sec-title">What works in the best ones</h2>(.*?)</section>',
               lambda m: '<details class="gtk wwk"><summary><h2 class="sec-title">What works in the best ones</h2>'
                         '<span class="chev" aria-hidden="true"></span></summary><div class="gtk-body">' + m.group(1) + '</div></details>',
               s, flags=re.S)
    # revamp (the user, 26 Nov): Best practices + What works sit together under the page intro, in div.prep
    s = re.sub(r'<div class="prep">(.*?)</div><!--/prep-->', r'\1', s, flags=re.S)
    blocks = []
    for pat in (r'<details class="gtk">.*?</details>', r'<details class="gtk wwk">.*?</details>'):
        m = re.search(pat, s, flags=re.S)
        if m:
            blocks.append(m.group(0)); s = s[:m.start()] + s[m.end():]
    if blocks and '<section id="ideas">' in s:
        s = s.replace('<section id="ideas">', '<div class="prep">' + ''.join(blocks) + '</div><!--/prep--><section id="ideas">', 1)
    elif blocks:
        s = s.replace('<div class="wrap">', '<div class="wrap">' + ''.join(blocks), 1)
    # hero call-to-action + counts, right after the title/lede (product pages only)
    s = re.sub(r'<div class="hero-cta">.*?</div><!--/hero-cta-->', '', s, flags=re.S)
    n_ideas = s.count('<div class="idea">'); n_vids = s.count('<video ')
    hm = re.search(r'<header[^>]*>.*?</header>', s, flags=re.S)
    if False:  # hero button + counts dropped in design 3 (counts now come from D3_JS) (the user, 1 Dec)
        h = hm.group(0)
        cta = ('<div class="hero-cta"><a class="btn" href="#ideas">See the ideas ↓</a>'
               f'<span class="stat"><b>{n_ideas}</b>video idea{"s" if n_ideas != 1 else ""}</span>'
               f'<span class="stat"><b>{n_vids}</b>example video{"s" if n_vids != 1 else ""}</span></div><!--/hero-cta-->')
        if 'class="lede"' in h:
            k = h.find('</p>', h.find('class="lede"')) + 4
        elif '</h1>' in h:
            k = h.find('</h1>') + 5
        else:
            k = len(h) - len('</header>')  # no title (Protein Water): button goes under the product card
        s = s[:hm.start()] + h[:k] + cta + h[k:] + s[hm.end():]
    # product framework block sits right below Best practices (the user, 23 Nov)
    fm = re.search(r'<style>\s*details\.fwk\{.*?<!--/fwk--><script>.*?</script>', s, flags=re.S)
    if fm and '<details class="gtk"' in s:
        blk = fm.group(0); s = s[:fm.start()] + s[fm.end():]
        g = s.index('<details class="gtk"'); ge = s.index('</details>', g) + len('</details>')
        s = s[:ge] + blk + s[ge:]
    s = re.sub(r'<script id="gtk">.*?</script>', '', s, flags=re.S)
    s = s.replace('</body>', GTK_JS + '</body>', 1)
    s = re.sub(r'<script id="fx">.*?</script>', '', s, flags=re.S)
    s = re.sub(r'<script id="d2">.*?</script>', '', s, flags=re.S)
    s = re.sub(r'<script id="d3">.*?</script>', '', s, flags=re.S)
    s = s.replace('</body>', D3_JS + '</body>', 1)  # replaces DESIGN2_JS (jump chips + Ideas button) (the user, 1 Dec)
    s = s.replace('</body>', FX_JS + '</body>', 1)
    s = s.replace('<video controls playsinline preload', '<video controls playsinline webkit-playsinline preload')
    s = s.replace('<div class="wrap">', '<div class="wrap">' + tabs(f), 1)
    open(p, 'w', encoding='utf-8').write(s)
    print('tabs ->', f)
