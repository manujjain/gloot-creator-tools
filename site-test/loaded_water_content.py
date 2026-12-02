# Loaded Water page content (executed by build_gummies.py). Order set by the user (14 Nov): kamama_sam on top, laurencodyhoffmann second.
# Sources: knowledge/reference/loaded-water/*-patterns.md. Product facts are the user's own (14 Nov).
l1 = VC('l1', 1, '197K', 'https://www.tiktok.com/@kamama_sam/video/7682682420537101576', 'Loaded Water Collagen + Energy')
l2 = VC('l2', 0, '2M', 'https://www.tiktok.com/@laurencodyhoffmann/video/7473348121624399135')
l3 = VC('l3', 0, '117K', 'https://www.instagram.com/reels/DTPujJlAHK0/', unit='likes')
l4 = VC('l4', 0, '18K', 'https://www.instagram.com/reels/DdodO4XhUb4/', unit='likes')

# Layout like Protein Water (the user, 14 Nov, reports/loadedwater.pdf). Order: kamama_sam top, laurencodyhoffmann second.
ideas = [
    icard(1, 'How I use my Loaded Water through the day', '"This is how I use my Loaded Water throughout the day."', [l1], []),
    icard(2, 'Make my Loaded Water with me', None, [l2],
          ['Facts that help people: Collagen is <b>zero sugar, light and refreshing, with collagen</b>, great for skin, hair &amp; nails. Hydrate has <b>electrolytes: sodium, magnesium, potassium</b>.']),
    icard(3, "Drinking more water doesn't give you better skin", "\"Drinking more water doesn't give you better skin. You're peeing it out because it never reaches your cells. To absorb it, you need electrolytes. So I'm making my drink with Gloot Loaded Water. It has electrolytes: sodium, magnesium and potassium.\"", [l3], []),
    icard(4, 'Skin hydration', 'On-screen text: "my daily collagen water 💧"', [l4], []),
]

LW_BODY = """<header>
  <div class="eyebrow">Gloot Loaded Water · video ideas</div>
  <h1>Normal water is boring. <span class="pink">Load it.</span></h1>
  <div class="benefits"><div class="b"><b>Gloot Loaded Water Hydrate</b><div class="bl2">The facts 🎀</div><p class="bf">Electrolytes: sodium, magnesium, potassium</p><div class="bl2">Why you'll love it 💕</div><ul><li>Hydration that actually tastes good</li><li>A little energy boost for your busiest days</li></ul></div><div class="b"><b>Gloot Loaded Water Collagen</b><div class="bl2">The facts 🎀</div><p class="bf">Collagen · Zero sugar</p><div class="bl2">Why you'll love it 💕</div><ul><li>Glow from within: your skin, hair and nails</li><li>Light, refreshing and zero sugar</li></ul></div></div>
</header>

<section id="ideas"><h2 class="sec-title">4 video ideas</h2>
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
  <p class="bye">Post or don't, no stress. Stay hydrated. 💧</p>
</section>"""

