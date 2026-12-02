# Real-time test of the 3 animations on the prepared LIVE build (local files), iPhone viewport.
import sys
from playwright.sync_api import sync_playwright
BASE = 'file:///c:/projects/Glootnu%20agent/gloot-influence-os/site/public/'
pages = ['index.html', 'gummies.html', 'loaded-water.html', 'flat-tummy.html', 'unboxing.html', 'links.html']
with sync_playwright() as p:
    try:
        b = p.chromium.launch(channel='chrome')
    except Exception:
        b = p.chromium.launch()
    ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    for name in pages:
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(BASE + name); pg.wait_for_timeout(400)
        logo = pg.evaluate("getComputedStyle(document.querySelector('.topbar .logo')).animationName")
        rows = pg.query_selector_all('.refs'); over = nud = 0
        for r in rows:
            r.scroll_into_view_if_needed(); pg.wait_for_timeout(500)
            o = pg.evaluate("r => r.scrollWidth > r.clientWidth + 20", r)
            n = pg.evaluate("r => r.classList.contains('nudge')", r)
            over += o; nud += (n and o)
        btn = pg.query_selector('.gbtn') or pg.query_selector('.cp')
        hearts = gone = '-'
        if btn:
            pg.evaluate("b => b.addEventListener('click', e => e.preventDefault(), true)", btn)
            btn.scroll_into_view_if_needed(); btn.click(); pg.wait_for_timeout(100)
            hearts = pg.evaluate("document.querySelectorAll('.fxheart').length"); pg.wait_for_timeout(1500)
            gone = pg.evaluate("document.querySelectorAll('.fxheart').length")
        copied = pg.evaluate("(document.querySelector('.cp')||{}).textContent||'-'") if name == 'links.html' else '-'
        print(f'{name:18} logo={logo} rows={len(rows)} overflowing={over} nudged={nud} hearts={hearts}->{gone} copyBtn={copied} errors={errs or "none"}')
        pg.close()
    b.close()
