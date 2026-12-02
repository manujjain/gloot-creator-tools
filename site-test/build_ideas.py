"""Regroup the ideas page: each idea card holds the videos that share its pattern
(Gloot creators first, then other brands). Run from site/: python build_ideas.py"""
src = open('public/index.html', encoding='utf-8').read()
style = src[src.index('<style>'):src.index('</style>') + 8]
extra = """.refs{display:flex;gap:14px;overflow-x:auto;padding:12px 2px 6px;scroll-snap-type:x mandatory}
.refs .ref{flex:0 0 min(60vw,220px);scroll-snap-align:start}
.badge{display:inline-block;font-size:11px;letter-spacing:.06em;text-transform:uppercase;font-weight:700;border-radius:6px;padding:2px 7px;margin-top:10px}
.badge.g{background:var(--pinktint);color:var(--pink)}
.badge.o{background:var(--tint);color:var(--teal)}
.why{margin-top:18px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;color:var(--muted)}
"""
if '.badge.g' not in style:
    style = style.replace('</style>', extra + '</style>')


def V(vid, poster, gloot, who, views, prod, note, url):
    badge = '<span class="badge g">Gloot creator</span>' if gloot else '<span class="badge o">Other brand</span>'
    p = f'<div class="prod">{prod}</div>' if prod else ''
    return (f'<figure class="ref"><video controls playsinline preload="none" poster="img/{poster}.jpg" src="videos/{vid}.mp4"></video>'
            f'{badge}<div class="who">{who} <span>{views} views</span></div>{p}<div class="note">{note}</div>'
            f'<a class="orig" href="{url}" target="_blank" rel="noopener">Original on TikTok ↗</a></figure>')


g1 = V('g1', 'g1', 1, '@irmssmith', '237K', 'Protein Water', 'Tub up on the first beat, mix, glass to camera, sip. 16 seconds.', 'https://www.tiktok.com/@irmssmith/video/7619694630468128021')
g2 = V('g2', 'g2', 1, '@carina_angel_frade', '68K', 'Made with Collagen Glow', '"Without ice it\'s okay, with ice it\'s amazing." Same cup every day.', 'https://www.tiktok.com/@carina_angel_frade/video/7550685377422691602')
def VC(vid, poster, gloot, views, prod, url):
    """Compact video caption (the user, 14 Nov): badge, 'Original on TikTok' link + views, product. No username, no note."""
    badge = '<span class="badge g">Gloot creator</span>' if gloot else '<span class="badge o">Other brand</span>'
    p = f'<div class="prod">{prod}</div>' if prod else ''
    return (f'<figure class="ref"><video controls playsinline preload="none" poster="img/{poster}.jpg" src="videos/{vid}.mp4"></video>'
            f'{badge}<div class="who"><a class="orig" style="margin:0" href="{url}" target="_blank" rel="noopener">Original on TikTok ↗</a> '
            f'<span>{views} views</span></div>{p}</figure>')


b3c = VC('v3', 'p3', 0, '5M', '', 'https://www.tiktok.com/@molly.on.the.mic/video/7689246895415250207')
b4c = VC('v4', 'p4', 0, '5.6M', '', 'https://www.tiktok.com/@molly.on.the.mic/video/7701437567811685662')
b5c = VC('v5', 'p5', 0, '4.3M', '', 'https://www.tiktok.com/@dr.heim/video/7702570544205483295')
b2c = VC('v2', 'p2', 0, '6M', '', 'https://www.tiktok.com/@therealjoyymaria/video/7577114516555582734')
b1c = VC('v1', 'p1', 0, '16M', '', 'https://www.tiktok.com/@mckenziewren/video/7614151263801888030')
b7c = VC('v7', 'p7', 0, '388K', '', 'https://www.tiktok.com/@erikacappa/video/7386703807406705966')
g3 = VC('g3', 'g3', 1, '38K', 'Protein Water + Beauty Water', 'https://www.tiktok.com/@raejuan.garach/video/7612952826360106258')
b1 = V('v1', 'p1', 0, '@mckenziewren', '16M', '', 'No face, 4 shots, 11 seconds: "tastes like juice".', 'https://www.tiktok.com/@mckenziewren/video/7614151263801888030')
b2 = V('v2', 'p2', 0, '@therealjoyymaria', '6M', '', 'Opens with "You hate a thick, creamy protein shake". Filmed in her car.', 'https://www.tiktok.com/@therealjoyymaria/video/7577114516555582734')
b3 = V('v3', 'p3', 0, '@molly.on.the.mic', '5M', '', '"This is how I get my protein in as a girl who…"', 'https://www.tiktok.com/@molly.on.the.mic/video/7689246895415250207')
b4 = V('v4', 'p4', 0, '@molly.on.the.mic', '5.6M', '', 'At 0:27 she holds up the milky shaker on the word "milky".', 'https://www.tiktok.com/@molly.on.the.mic/video/7701437567811685662')
b5 = V('v5', 'p5', 0, '@dr.heim', '4.3M', '', 'Opens on the pour over ice. At 0:43: "tastes like a caramel apple candy".', 'https://www.tiktok.com/@dr.heim/video/7702570544205483295')
b6 = V('v6', 'p6', 0, '@findsby.madi', '3.8M', '', 'Builds her drink step by step. The most-saved video here.', 'https://www.tiktok.com/@findsby.madi/video/7650691940123413791')


def card(n, title, sub, chips, steps, keys, vids, say=None):
    s = ''.join(f'<div class="step"><span class="k">{k}</span><span>{v}</span></div>' for k, v in steps)
    k = ''.join(('<li class="no">' + x[1:] if x.startswith('!') else '<li>' + x) + '</li>' for x in keys)
    c = ''.join(f'<span class="chip{" p" if i % 2 else ""}">{x}</span>' for i, x in enumerate(chips))
    sy = f'<div class="say"><span class="k">Line idea</span><p>{say}</p></div>' if say else ''
    return (f'<div class="idea"><div class="idea-head"><span class="num">Idea {n}</span><h3>{title}</h3></div>'
            f'<p class="sub">{sub}</p><div class="meta">{c}</div><div class="steps">{s}</div>{sy}'
            f'<div class="why">What these videos have in common</div><ul class="keys">{k}</ul>'
            f'<div class="refs">{"".join(vids)}</div></div>\n')


def icard(n, title, open_line, vids, insights):
    """Compact card (the user, 14 Nov): idea title -> open line -> video -> insights. Share insights, don't script the video."""
    ins = ''.join(f'<li>{x}</li>' for x in insights)
    return (f'<div class="idea"><h3 class="ih"><span class="num">Idea {n}</span> · {title}</h3>'
            + (f'<div class="say"><span class="k">Open line</span><p>{open_line}</p></div>' if open_line else '') +
            f'<div class="refs">{"".join(vids)}</div>'
            + (f'<div class="why">Insights</div><ul class="keys">{ins}</ul>' if insights else '') + '</div>\n')


g1c = VC('g1', 'g1', 1, '237K', 'Protein Water', 'https://www.tiktok.com/@irmssmith/video/7619694630468128021')
g2c = VC('g2', 'g2', 1, '68K', 'Made with Collagen Glow', 'https://www.tiktok.com/@carina_angel_frade/video/7550685377422691602')
b6c = VC('v6', 'p6', 0, '3.8M', '', 'https://www.tiktok.com/@findsby.madi/video/7650691940123413791')

# Fixed order (the user, 14 Nov, reports/gloot.pdf): honest review on top, ___ girl second, quick mix & sip last.
ideas = [
    icard(0, 'My honest review', '"This is my honest opinion on Gloot Protein Water."', [g3],
          ['Facts over hype: taste, flavour, how it mixes. Kept light, never deep.',
           'Videos without "thank you Gloot for sending this" feel less like an ad.']),
    icard(0, 'How I get my protein in as a ___ girl', "\"This is how I get 100 grams of protein in with Gloot Lychee juice, as a girl with gut issues who can't handle the milky shakes.\"", [b3c, b4c, b5c],
          ['The hook says who she is ("a girl with gut issues", "a low appetite girly who fills up easily"), so viewers see themselves in it.',
           'She turns each product fact into a benefit for her: "digestive enzymes for your gut", "collagen for your hair, skin and nails".',
           'The milky shake shows up as the contrast: "I replaced this with this."']),
    icard(0, 'Make my drink with me', None, [g2c, b6c], ['Ice is the moment it gets good.']),
    icard(0, 'My protein goals hack', "\"If you're on your weight loss journey but struggling to hit your protein goals…\"", [b7c],
          ['Highlighted at the top: "Delicious protein water with 22g protein!"']),
    icard(0, 'If you hate milky shakes', "\"If you hate thick creamy protein shakes, you don't like milk, you need to watch this.\"", [b2c], []),
    icard(0, 'ASMR: preparing my Gloot drink', '"Hot girl summer, but you hate protein powder?"', [b1c], []),
    icard(0, 'Quick mix &amp; sip', None, [g1c], []),
]
import re
ideas = [re.sub(r'<span class="num">Idea \d+</span>', f'<span class="num">Idea {i}</span>', c) for i, c in enumerate(ideas, 1)]

head = src[:src.index('<style>')]
body = src[src.index('<div class="wrap">'):]
start = body.index('<section id="ideas">')
end = body.index('<section class="good">') if '<section class="good">' in body else body.index('<section class="endnote">')
newideas = (f'<section id="ideas"><h2 class="sec-title">{len(ideas)} video ideas</h2>\n' + ''.join(ideas) + '</section>\n\n')
body = body[:start] + newideas + body[end:]
jump_start = body.find('<div class="jump" style="margin-top:14px">')
if jump_start != -1:
    body = body[:jump_start] + body[body.index('</div>', jump_start) + 6:]
body = body.replace("These are a few ideas we've seen work really well.", "These are a few ideas we've seen work really well, each with real videos to show you how.")
open('public/index.html', 'w', encoding='utf-8').write(head + style + '</head><body>\n' + body)
print('videos', body.count('<video'), 'cards', body.count('class="idea"'), 'old sections', body.count('gloot-videos'))
