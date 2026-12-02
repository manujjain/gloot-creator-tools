# Product links page (the user, 15 Nov). Plain Gloot links; creators paste them into Sathi to make their own link.
LINKS = [
    ('Protein Water', 'https://glootnu.com/products/protein-water-tropical-crush-new-site'),
    ('Snooze Gummies', 'https://glootnu.com/products/snooze-gummies-new-site'),
    ('Beauty Gummies', 'https://glootnu.com/products/beauty-gummies-new-site'),
    ('Flat Tummy Fibre', 'https://glootnu.com/products/flat-tummy-fibre-new-site'),
    ('Loaded Water (all, collection)', 'https://glootnu.com/collections/loaded-water'),
    ('Loaded Water Collagen', 'https://glootnu.com/products/loaded-water-collagen-new-site'),
    ('Loaded Water Hydrate', 'https://glootnu.com/products/loaded-water-hydrate-new-site'),
    ('Loaded Water Creatine', 'https://glootnu.com/products/loaded-water-creatine-new-site'),
]
rows = ''.join(
    f'<li class="lk"><div class="lk-t"><b>{n}</b><a href="{u}" target="_blank" rel="noopener">{u.replace("https://", "")}</a></div>'
    f'<button type="button" class="cp" data-url="{u}">Copy link</button></li>' for n, u in LINKS)
LINKS_CSS = """<style>
.lks{list-style:none;padding:0;margin:18px 0 0;display:grid;grid-template-columns:minmax(0,1fr);gap:10px}
.lk{min-width:0;display:flex;align-items:center;gap:12px;background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.lk-t{flex:1;min-width:0}
.lk-t b{display:block;font-family:var(--display);font-size:17px}
.lk-t a{display:block;font-size:13px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cp{flex:0 0 auto;min-height:40px;padding:0 16px;border-radius:999px;border:0;background:var(--pink);color:#fff;font:700 14px var(--body);cursor:pointer}
.cp.ok{background:var(--teal)}
.note{margin-top:18px;background:var(--pinktint);border-radius:14px;padding:12px 14px}
</style>"""
LINKS_JS = """<script>
document.querySelectorAll('.cp').forEach(function(b){b.addEventListener('click',function(){
  var u=b.getAttribute('data-url');
  function done(){b.textContent='Copied ✓';b.classList.add('ok');setTimeout(function(){b.textContent='Copy link';b.classList.remove('ok');},1800);}
  function fallback(){var t=document.createElement('textarea');t.value=u;t.setAttribute('readonly','');t.style.position='fixed';t.style.opacity='0';
    document.body.appendChild(t);t.select();t.setSelectionRange(0,u.length);try{document.execCommand('copy');done();}catch(e){prompt('Copy this link:',u);}document.body.removeChild(t);}
  if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(u).then(done,fallback);}else{fallback();}
});});
</script>"""
LINKS_BODY = LINKS_CSS + """<header style="padding-top:20px">
  <div class="eyebrow">Gloot · product links</div>
  <h1>Product <span class="pink">links.</span></h1>
  <p class="lede">These are Gloot's product links. Paste one into the Sathi dashboard to create a personal link, then that's the one that goes in the bio.</p>
</header>
<ul class="lks">""" + rows + """</ul>
<p class="note"><b>Product not here?</b> Its link can be copied straight from <a href="https://glootnu.com" target="_blank" rel="noopener">glootnu.com</a> and pasted into the Sathi dashboard to create a custom link. <a href="https://glootnu.mysathi.app/ambassador/login/" target="_blank" rel="noopener">Sathi ambassador login ↗</a></p>
""" + LINKS_JS
