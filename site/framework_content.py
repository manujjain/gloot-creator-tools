# Top Performers Framework page (the user, 23 Nov). Executed by build_gummies.py; defines FW_BODY.
# Built from the top Protein Water videos (molly.on.the.mic x2, dr.heim, erikacappa). Wording approved in chat 23 Nov.
exec(open('fw_common.py', encoding='utf-8').read())  # FW_CSS, step(), DEAL, fwk()

steps = [
    step(1, 'Who I am', '(hook, first 3 seconds)', '"This is how I [get my protein in] as a girl who [___]."',
         ['"…as a girl who can\'t stand milky shakes"', '"…as a low appetite girly who fills up so easily"',
          '"…as a busy mom with zero time"']),
    step(2, 'My results', '', '"I\'ve been using this protein water for [X weeks] and I\'m [X benefit you noticed]. '
         'It has 16g protein, zero sugar, low in calories, and it even has collagen."',
         ['"…finally hitting my protein goals every day"', '"…not feeling heavy after my workouts anymore"',
          '"…actually looking forward to my protein"']),
    step(3, 'Why it\'s easy', '', '"One scoop in water, done. It\'s not chalky or chunky like the other ones I\'ve tried."'),
    step(4, 'My life with it', '', '"After [your moment], a thick milky shake is the last thing I want."',
         ['after a sweaty workout', 'on a hot day', 'between school runs'],
         '"I\'ve been [your real thing, e.g. a gym girl for 5 years], and I can only handle so many heavy shakes."'),
    step(5, 'How it tastes', '', '"[Flavour] tastes like [___]."',
         ['"Lychee tastes like the lychee juice I loved as a kid"', '"Tropical Crush tastes like a holiday by the pool"'],
         '"I replaced this (shaker) with this", holding up both.'),
    step(6, 'The deal', '(separate frame, with link sticker)', DEAL, same=True),
]

# Loaded Water Collagen video framework (the user, 23 Nov): water alone isn't the glow solution, collagen is.
# Never present plain water as the answer. Lives on the Top Performers tab (the user, 23 Nov).
_coll = [
    step(1, 'The hook', '(first 3 seconds)', '"Girls, water alone isn\'t enough for the glow. Your skin needs collagen."',
         ['Or your own version: "This is how I get my glow in as a girl who [___]."',
          '"…drinks 2 litres a day and still wasn\'t glowing"',
          '"…is obsessed with her skincare but forgot about the inside"',
          '"…wants her skin to glow without a 10-step routine"']),
    step(2, 'My results', '', '"I\'ve been adding this collagen to my water for [X weeks] and [X you noticed]. It has collagen and zero sugar."',
         ['"…my skin feels so much more hydrated"', '"…my glow is actually coming from the inside now"',
          '"…it\'s become my favourite part of my morning routine"']),
    step(3, 'Why it\'s easy', '', '"One sachet in my water bottle, shake, done."'),
    step(4, 'My life with it', '', '"I was drinking all my water and doing all my skincare, but [the missing piece]."',
         ['"…my skin still looked dull"', '"…I was only taking care of the outside"'],
         '"I replaced my plain water with this."'),
    step(5, 'How it tastes', '', '"[Flavour] tastes like [___]."'),
    step(6, 'The deal', '(separate frame, with link sticker)', DEAL, same=True),
]
COLL_INNER = ('<div class="tpf">' + ''.join(_coll) + '</div>')

PW_INNER = ('<div class="tpf">' + ''.join(steps) + '</div>')

# Snooze Gummies video framework + 2 scripts (the user, 23 Nov). No ingredient names (the user). Brand language only:
# wind down / nightly ritual / wake up feeling refreshed. No "knocks you out", no daytime use, no melatonin/sugar claims.
_sn = [
    step(1, 'The hook', '(first 3 seconds)', '"Gloot, I need to ask you something. What did you put in these?"',
         ['Or your own version: "This is how I wind down at night as a girl who [___]."',
          '"…can never switch off her brain at night"', '"…scrolls till 1am every night"',
          '"…has a toddler who wakes her up"']),
    step(2, 'My results', '', '"I\'ve been having these before bed for [X weeks] and [X you noticed]."',
         ['"…I actually look forward to bedtime now"', '"…I wake up feeling so refreshed"',
          '"…my brain finally switches off at night"']),
    step(3, 'Why it\'s easy', '', '"Two gummies, 30 minutes before bed. No teas, no powders, no complicated routine."'),
    step(4, 'My life with it', '', '"[Your real night], but now [what changed]."',
         ['"My two-year-old still wakes me up, but I settle back down so easily"',
          '"I used to lie there overthinking, now it\'s my little wind-down ritual"'],
         'a "Me 1 hour before my gummy… me 30 minutes after" clip.'),
    step(5, 'How it tastes', '', '"They taste like [___]. Honestly my favourite part of the night."'),
    step(6, 'The deal', '(separate frame, with link sticker)', DEAL, same=True),
]


def script(title, url, slides):
    """Collapsible script card (the user, 23 Nov): closed by default, title opens it, link to the original video inside."""
    rows = ''.join(f'<li><b>{k}</b> {v}</li>' for k, v in slides)
    return (f'<details class="scr"><summary><span>{title}</span><span class="chev" aria-hidden="true"></span></summary>'
            f'<p class="scr-src"><a href="{url}" target="_blank" rel="noopener">Original video ↗</a></p>'
            f'<ul class="slides">{rows}</ul></details>')


SCR_CSS = """<style>
details.scr{margin-top:12px;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:0 16px}
details.scr>summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 0;min-height:44px;font:700 17px var(--display)}
details.scr>summary::-webkit-details-marker{display:none}
details.scr .chev{flex:0 0 auto;font:700 12px var(--body);color:var(--pink);background:var(--pinktint);border-radius:999px;padding:5px 10px}
details.scr>summary .chev::after{content:"Hide ▴"}
details.scr:not([open])>summary .chev::after{content:"Show ▾"}
details.scr .scr-src{margin:0 0 6px;font-size:14px}
details.scr .scr-src a{color:var(--pink)}
details.scr ul.slides{margin:0;padding:0 0 14px 18px}
details.scr ul.slides li{margin-top:6px}
</style>"""


_sn_s1 = script('Script 1: based on @chade_cloete, "Gloot, what did you put in these?"', 'https://www.tiktok.com/@chade_cloete/video/7652430162784423189', [
    ('Slide 1:', '"Gloot, can you please come to the front? Because I need to ask you something. What did you put in these?" '
     '"I\'ve been having my Snooze Gummies every night for (X weeks) and I genuinely can\'t go to bed without them now." '
     '"I have a little two-year-old, so I still wake up a few times a night. But I settle back down so easily, and I wake up feeling refreshed."'),
    ('Slide 2:', '"Two gummies, 30 minutes before bed. That\'s it. My whole wind-down routine." "So Gloot… what\'s the secret?"'),
    ('Slide 3 (offer + link sticker):', DEAL),
])
_sn_s2 = script('Script 2: based on @maxwellsmind, before vs after', 'https://www.tiktok.com/@maxwellsmind/video/7450202970387434798', [
    ('Slide 1:', '<i>(On the couch, wide awake, phone in hand.)</i> "This is me 1 hour before my Snooze Gummies. Can never switch off at night."'),
    ('Slide 2:', '<i>(In bed, cosy, lights low.)</i> "Thirty minutes after… I\'m so relaxed right now. Two gummies, that\'s my whole routine. Good night."'),
    ('Slide 3 (offer + link sticker):', DEAL),
])
SN_INNER = ('<div class="tpf">' + ''.join(_sn) + '</div>' + _sn_s1 + _sn_s2)

# Protein Water scripts (the user, 23 Nov): Molly (Shirley Temple) + dr.heim, as story slides; Gloot named only on the offer slide.
_pw_s1 = script('Script 1: based on @molly.on.the.mic, "as a girl who can\'t stand milky shakes"',
                'https://www.tiktok.com/@molly.on.the.mic/video/7701437567811685662', [
    ('Slide 1:', '"This is how I get my protein in, drinking protein juice, as a girl who can\'t stand milky shakes." '
     '"I\'ve been using this protein water for (X weeks) and I actually enjoy my protein now. It has 16g protein, zero sugar, low in calories, and it even has collagen."'),
    ('Slide 2:', '"It\'s super light and refreshing. After a sweaty workout or on a hot day, a thick milky shake is the last thing I want." '
     '"One scoop in water, done. It\'s not chalky or chunky like the other ones I\'ve tried." '
     '"The Lychee one tastes like (your own memory, e.g. the lychee juice I loved as a kid)." '
     '"I replaced this <i>(shaker)</i> with this."'),
    ('Slide 3 (offer + link sticker):', DEAL),
])
_pw_s2 = script('Script 2: based on @dr.heim, "as a low appetite girly"',
                'https://www.tiktok.com/@dr.heim/video/7702570544205483295', [
    ('Slide 1:', '"This is how I hit my protein goals as a low appetite girly who fills up so easily." '
     '"I\'ve been using this protein water for (X weeks) and I\'m finally hitting my protein goals. It has 16g protein, zero sugar, low in calories, and it even has collagen."'),
    ('Slide 2:', '"All you do is mix one scoop with water, and it doesn\'t clump up like other ones I\'ve tried." '
     '"I\'ve been (your real thing, e.g. a gym girl for 5 years), and I can only handle so many heavy shakes a day." '
     '"I\'ve got Lychee and Tropical Crush, and honestly I can\'t pick a favourite. Tropical Crush literally tastes like (your vivid comparison, e.g. a holiday by the pool)."'),
    ('Slide 3 (offer + link sticker):', DEAL),
])
PW_INNER = PW_INNER + _pw_s1 + _pw_s2

# Page header (eyebrow, big title, lede) removed: took unnecessary space (the user, 23 Nov).
FW_BODY = FW_CSS + FWK_CSS + SCR_CSS + '<div style="height:16px"></div>' + STORY_BOX + fwk('Protein Water video framework', PW_INNER) + fwk('Loaded Water Collagen video framework', COLL_INNER) + fwk('Snooze Gummies video framework', SN_INNER) + FWK_JS + chr(10)
