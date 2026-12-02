"""Build public/gummies.html (Snooze Gummies ideas) and public/loaded-water.html (coming soon),
reusing the styles of public/index.html with a lilac palette. Run from site/: python build_gummies.py && python nav.py"""


src = open('public/index.html', encoding='utf-8').read()
style = src[src.index('<style>'):src.index('</style>') + 8]
head = src[:src.index('<title>')]
fonts = src[src.index('</title>') + 8:src.index('<style>')]
LILAC = """:root{--bg:#f8f6fc;--teal:#7a52b3;--tint:#efe8fa;--line:#e2d9f0;--fg:#241a33;--muted:#665a78}
@media (prefers-color-scheme:dark){:root{--bg:#141020;--surface:#1d1730;--fg:#ece6f7;--muted:#a99cc0;--teal:#b597ec;--tint:#2a2140;--line:#33294a}}
"""
import re


def V(vid, gloot, who, views, note, url, prod='', unit='views'):
    badge = '<span class="badge g">Gloot creator</span>' if gloot else '<span class="badge o">Other brand</span>'
    p = f'<div class="prod">{prod}</div>' if prod else ''
    return (f'<figure class="ref"><video controls playsinline preload="none" poster="img/{vid}.jpg" src="videos/{vid}.mp4"></video>'
            f'{badge}<div class="who">{who} <span>{views} {unit}</span></div>{p}<div class="note">{note}</div>'
            f'<a class="orig" href="{url}" target="_blank" rel="noopener">Original on {"Instagram" if "instagram" in url else "TikTok"} ↗</a></figure>')


def card(n, title, sub, chips, steps, keys, vids, say=None):
    s = ''.join(f'<div class="step"><span class="k">{k}</span><span>{v}</span></div>' for k, v in steps)
    k = ''.join(('<li class="no">' + x[1:] if x.startswith('!') else '<li>' + x) + '</li>' for x in keys)
    c = ''.join(f'<span class="chip{" p" if i % 2 else ""}">{x}</span>' for i, x in enumerate(chips))
    sy = f'<div class="say"><span class="k">Line idea</span><p>{say}</p></div>' if say else ''
    sub_h = f'<p class="sub">{sub}</p>' if sub else ''
    chips_h = f'<div class="meta">{c}</div>' if chips else ''
    steps_h = f'<div class="steps">{s}</div>' if steps else ''
    keys_h = f'<div class="why">What these videos have in common</div><ul class="keys">{k}</ul>' if keys else ''
    return (f'<div class="idea"><div class="idea-head"><span class="num">Idea {n}</span><h3>{title}</h3></div>'
            f'{sub_h}{chips_h}{steps_h}{sy}{keys_h}'
            f'<div class="refs">{"".join(vids)}</div></div>\n')


def VC(vid, gloot, views, url, prod='', unit='views'):
    """Compact caption (same as Protein Water): badge, 'Original on TikTok' + views, product. No username, no note."""
    badge = '<span class="badge g">Gloot creator</span>' if gloot else '<span class="badge o">Other brand</span>'
    p = f'<div class="prod">{prod}</div>' if prod else ''
    site = 'Instagram' if 'instagram' in url else 'TikTok'
    return (f'<figure class="ref"><video controls playsinline preload="none" poster="img/{vid}.jpg" src="videos/{vid}.mp4"></video>'
            f'{badge}<div class="who"><a class="orig" style="margin:0" href="{url}" target="_blank" rel="noopener">Original on {site} ↗</a> '
            f'<span>{views} {unit}</span></div>{p}</figure>')


def icard(n, title, open_line, vids, insights, steps=None):
    """Compact card (same as Protein Water): Idea N · title, open line, videos, insights."""
    ins = ''.join(f'<li>{x}</li>' for x in insights)
    return (f'<div class="idea"><h3 class="ih"><span class="num">Idea {n}</span> · {title}</h3>'
            + (f'<div class="say"><span class="k">Open line</span><p>{open_line}</p></div>' if open_line else '')
            + (('<div class="steps">' + ''.join(f'<div class="step"><span class="k">{k}</span><span>{v}</span></div>' for k, v in steps) + '</div>') if steps else '')
            + f'<div class="refs">{"".join(vids)}</div>'
            + (f'<div class="why">Insights</div><ul class="keys">{ins}</ul>' if insights else '') + '</div>\n')


AQUA = """:root{--bg:#f4fafd;--teal:#1f7fae;--tint:#e2f1f9;--line:#d2e6f1;--fg:#132a36;--muted:#53707f}
@media (prefers-color-scheme:dark){:root{--bg:#0b1820;--surface:#11242f;--fg:#e4f2f8;--muted:#9bb6c3;--teal:#5fc0ec;--tint:#16303d;--line:#203d4b}}
"""


BEN_CSS = """.benefits .bl2{margin-top:10px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;color:var(--pink)}
.benefits .bf{margin:4px 0 0;font-weight:500}
.benefits{display:grid;gap:12px;margin-top:18px}
.benefits .b{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.benefits .b b{font-family:var(--display);font-size:17px;color:var(--teal)}
.benefits ul{margin:6px 0 0;padding-left:18px}
"""


def page(title, body, pal=LILAC):
    return (head + f'<title>{title}</title>' + fonts + style.replace('</style>', BEN_CSS + pal + '</style>') +
            '</head><body>\n<div class="wrap">\n' + body + '\n</div>\n</body></html>')


exec(open('gummies_content.py', encoding='utf-8').read())  # defines GUMMIES_BODY

open('public/gummies.html', 'w', encoding='utf-8').write(page('Snooze Gummies Video Ideas', GUMMIES_BODY))
exec(open('loaded_water_content.py', encoding='utf-8').read())  # defines LW_BODY
open('public/loaded-water.html', 'w', encoding='utf-8').write(page('Loaded Water Video Ideas', LW_BODY, AQUA))
PEACH = """:root{--bg:#f6fbf8;--teal:#2b8a63;--tint:#e3f3ea;--line:#d3e8dc;--fg:#16302a;--muted:#55716a}
@media (prefers-color-scheme:dark){:root{--bg:#0c1915;--surface:#12251f;--fg:#e4f3ec;--muted:#9bb8ad;--teal:#5fcf9d;--tint:#163328;--line:#203f34}}
"""
exec(open('flat_tummy_content.py', encoding='utf-8').read())  # defines FT_BODY
open('public/flat-tummy.html', 'w', encoding='utf-8').write(page('Flat Tummy Fibre Video Ideas', FT_BODY, PEACH))
exec(open('unboxing_content.py', encoding='utf-8').read())  # defines UB_BODY
open('public/unboxing.html', 'w', encoding='utf-8').write(page('Unboxing Video Ideas', UB_BODY))
# Black Friday Week Ideas page switched off after the sale (the user, 1 Dec): old /framework links go to Protein Water.
# Content kept in framework_content.py / fw_common.py; to bring it back, restore the two lines below (needs a new offer line from the user).
# exec(open('framework_content.py', encoding='utf-8').read())  # defines FW_BODY (the user, 23 Nov)
# open('public/framework.html', 'w', encoding='utf-8').write(page('Black Friday Week Ideas', FW_BODY, ''))
open('public/framework.html', 'w', encoding='utf-8').write(
    '<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><title>Gloot video ideas</title>'
    '<meta http-equiv="refresh" content="0; url=/"><script>location.replace("/")</script><a href="/">Gloot video ideas</a>\n')
exec(open('links_content.py', encoding='utf-8').read())  # defines LINKS_BODY
open('public/links.html', 'w', encoding='utf-8').write(page('Gloot Product Links', LINKS_BODY, ''))
print('built gummies.html', GUMMIES_BODY.count('<video'), 'videos;', 'loaded-water.html')
