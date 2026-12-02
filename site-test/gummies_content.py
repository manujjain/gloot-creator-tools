# Snooze Gummies page content (executed by build_gummies.py). Sources: knowledge/reference/snooze-gummies/*-patterns.md
s1 = VC('s1', 1, '643K', 'https://www.tiktok.com/@chade_cloete/video/7652430162784423189', 'Snooze Gummies')
s3 = VC('s3', 0, '25.5M', 'https://www.tiktok.com/@shopwithsmitty/video/7586915802914229559')
s4 = VC('s4', 0, '17.6M', 'https://www.tiktok.com/@maxwellsmind/video/7450202970387434798')

ideas = [
    icard(1, 'Gloot, what did you put in these?', '"Okay Gloot, I need to ask you something… why do these taste so good?"', [s1], [],
          [('Open', '"Gloot, I need to ask you something…", bottle next to her face.'),
           ('Then', 'How they fit her night and her real life (a toddler who wakes her), how she feels in the morning. Ends on the same question.')]),
    icard(2, 'Me before vs 30 minutes after', '"This is me 30 minutes before my Snooze gummies."', [s3, s4],
          ['The "before / X minutes later" text is the hook, said out loud too.',
           'They show the feeling (lying back, cosy, relaxed) rather than explaining the product.'],
          [('Open', 'Gummy in hand, text: "Me 30 minutes before bed".'),
           ('Then', 'Cut to lying back, lights down, blanket up. Text: "30 minutes later…", then a soft "good night".')]),
]
ideas.sort(key=lambda c: 'badge g' not in c)
ideas = [re.sub(r'<span class="num">Idea \d+</span>', f'<span class="num">Idea {i}</span>', c) for i, c in enumerate(ideas, 1)]

GUMMIES_BODY = """<header>
  <div class="eyebrow">Gloot Snooze Gummies · video ideas</div>
  <h1>Your nightly wind-down, <span class="pink">made delicious.</span></h1>
</header>

<section class="common">
  <h2 class="sec-title">What works in the best ones</h2>
  <ul>
    <li><span class="dot">🛋️</span><div><b>Relaxed, on the couch or in bed.</b><span class="t">Lying back on pillows or curled up under a blanket. Casual and natural.</span></div></li>
    <li><span class="dot">📱</span><div><b>Talking naturally and casually.</b><span class="t">Like talking to a friend. Stumbles and laughs make it feel real.</span></div></li>
  </ul>
</section>

<section id="ideas"><h2 class="sec-title">2 video ideas</h2>
""" + ''.join(ideas) + """</section>

<section class="good">
  <h2 class="sec-title">Best practices</h2>
  <ul>
    <li>"Thank you for the PR" moments tend to make a video feel like an ad. The ones that shine sound like a girl sharing her favourite find with her audience, in her own words, with a simple @glootgirl tag, keeping it natural.</li>
    <li><b>Where the sales come from</b><ul class="sub"><li><b>Stories:</b> the quickest sales. Viewers tap the link sticker and buy straight away.</li><li><b>Instagram feed posts:</b> the link in bio, plus an auto DM on top, where viewers comment a word and the link lands in their DMs.</li><li><b>TikTok:</b> sales come through the link in bio.</li></ul></li>
    <li><b>Stories that sell</b><ul class="sub"><li>Talking-to-camera videos work really well as stories.</li><li>The feed video itself can go up as a story too, uploaded as a video story rather than as a tagged feed post.</li><li>The best ones run over 2 or 3 frames, with the link sticker on the second or third frame, not the first.</li></ul></li>
    <li><b>How the top earners do it:</b> sales count when shoppers buy through the creator's own link or use their discount code. So they send viewers to their own link.</li>
    <li><b>Where the link goes:</b> in their bio.</li>
    <li><b>How they tell viewers about it:</b> inside the video itself, usually at the end. They say "link's in my bio" out loud and add it as a text overlay too. In stories, a link sticker does the job.</li>
    <li><b>Important:</b> a "link in bio" line in the post caption tends not to work, so it's better to say it in the video itself.</li>
    <li><b>Single product in a video works best:</b> a link that goes straight to the product shown in the video gets the most sales, so one product per video works best. The exception is Loaded Water, where the collection link works well.</li>
    <li><b>Getting the links:</b> product and collection links can be created in the Sathi dashboard. <a href="https://glootnu.mysathi.app/ambassador/login/" target="_blank" rel="noopener">Sathi ambassador login ↗</a></li>
    <li class="btn-li"><a class="gbtn" href="/links">Copy your product link from here →</a></li>
  </ul>
  <p class="bye">Post or don't, no stress. Sweet dreams. 💜</p>
</section>"""
