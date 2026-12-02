# Flat Tummy page content (executed by build_gummies.py). Order and facts from the user (14 Nov). Product not named by the user
# (facts point to Flat Tummy Fibre), so the page says "Flat Tummy" only. Sources: knowledge/reference/flat-tummy/*-patterns.md
f1 = VC('f1', 0, '95K', 'https://www.tiktok.com/@moandmarofficial/video/7625838246269914389')
f4 = VC('f4', 0, '295K', 'https://www.tiktok.com/@pilatesbodyraven/video/7674274866253663502')
f2 = VC('f2', 0, '2M', 'https://www.tiktok.com/@pamela_alvaradoo/video/7602513414736366879')
f5 = VC('f5', 0, '569K', 'https://www.tiktok.com/@coachisabella_/video/7389927435480861960')
f3 = VC('f3', 0, '1.8M', 'https://www.tiktok.com/@ashley_annel/video/7215365765510319403')

# Layout like Protein Water (the user, 14 Nov, reports/flat tummy fibre.pdf)
ideas = [
    icard(1, 'Make my debloat drink with me', "\"Making my bedtime debloat drink. It has digestive enzymes, so it's great for bloating and gut health.\"", [f1, f4],
          ['Gloot comes in as the solution.']),
    icard(2, 'Two weeks in: my honest update', "\"Two weeks of having this before bed, here's my honest update.\"", [f2, f5],
          ['The strongest ones share a 1 or 2 week journey: the exact benefits they saw, like weight loss, a flatter tummy or better digestion. Showing it on camera makes it even stronger.']),
    icard(3, 'Before &amp; after', None, [f3],
          ['Bloated vs not bloated. No talking needed, the caption tells the story.',
           'Side view and front view in both clips.']),
]

FT_BODY = """<header>
  <!-- eyebrow, "Bye bye bloat" title and intro removed (the user, 1 Dec) -->
  <div class="benefits"><div class="b"><b>Gloot Flat Tummy Fibre</b><div class="bl2">The facts 🎀</div><p class="bf">Digestive enzymes · Best taken before bed</p><div class="bl2">The benefits 💕</div><ul><li>Helps with bloating, for a happier tummy</li><li>Supports gut health and a flat tummy</li><li>An easy little bedtime ritual</li></ul></div></div>
</header>

<section class="common">
  <h2 class="sec-title">What works in the best ones</h2>
  <ul>
    <li><span class="dot">🧊</span><div><b>Clear glass, so we see the colour.</b><span class="t">The drink is the star, with the tub in shot and the label facing out.</span></div></li>
  </ul>
</section>

<section id="ideas"><h2 class="sec-title">3 video ideas</h2>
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
  <p class="bye">Post or don't, no stress. We just hope you love it. 💗</p>
</section>"""
