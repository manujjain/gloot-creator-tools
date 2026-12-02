// Floating "Codes" panel on Saral and on the local Reply Queue app (127.0.0.1:8765).
// Saral: forwards what saral_hook.js caught to the extension's memory store. App: Copy buttons + "Fill card".
(function () {
  const onSaral = location.hostname === 'app.getsaral.com';
  const send = m => new Promise(r => { try { chrome.runtime.sendMessage(m, x => r(x || {})); } catch (e) { r({}); } });

  const aff = {};          // Saral profile id -> her existing code ('' = none) as Saral's page loaded it
  if (onSaral) {
    window.addEventListener('message', ev => {
      const d = ev.data;
      if (ev.source !== window || !d || !d.__glootHelper) return;
      if (d.kind === 'aff') { aff[d.pid] = d.existingCode || ''; draw(); return; }
      send({ type: 'capture', kind: d.kind, pid: d.pid, code: d.code, link: d.link, name: d.name, existing: !!d.existing }).then(draw);
      if (d.kind !== 'name') { flash(); $('#pan').classList.add('open'); }   // open the bubble so Copy is right there
    });
    window.postMessage({ __glootPanelReady: true }, location.origin);   // ask the page hook to replay what Saral already loaded
  }

  const host = document.createElement('div');
  host.style.cssText = 'position:fixed;right:22px;bottom:' + (onSaral ? '100px' : '24px') + ';z-index:2147483646';   // above Saral's own chat icon
  const root = host.attachShadow({ mode: 'open' });
  root.innerHTML = `<style>
    *{box-sizing:border-box;font-family:Arial,sans-serif}
    .bub{position:relative;width:58px;height:58px;border-radius:50%;background:#1f1a1c;color:#fff;border:0;font-size:26px;line-height:58px;text-align:center;cursor:pointer;box-shadow:0 6px 18px rgba(0,0,0,.3);transition:transform .15s}
    .bub:hover{transform:scale(1.08)}
    .bub.hot{background:#c2410c;animation:pulse 1s ease-in-out 3}
    @keyframes pulse{50%{transform:scale(1.15)}}
    .cnt{position:absolute;top:-4px;right:-4px;min-width:22px;height:22px;border-radius:11px;background:#c2410c;color:#fff;font-size:12px;font-weight:700;line-height:22px;padding:0 6px;display:none}
    .bub.hot .cnt{background:#1f1a1c}
    .lbl{display:block;text-align:center;font-size:11px;font-weight:700;color:#1f1a1c;background:#fff;border-radius:6px;padding:1px 4px;margin-top:4px;box-shadow:0 1px 4px rgba(0,0,0,.2)}
    .pan{display:none;width:360px;max-height:60vh;overflow:auto;background:#fff;color:#1f1a1c;border:1px solid #ddd;border-radius:12px;
         box-shadow:0 8px 28px rgba(0,0,0,.25);padding:10px 12px;margin-bottom:8px;font-size:13px}
    .pan.open{display:block}
    .hd{display:flex;justify-content:space-between;align-items:center;font-weight:700;margin-bottom:6px}
    .it{border-top:1px solid #eee;padding:8px 0}
    .nm{font-weight:700}
    .row{display:flex;gap:6px;align-items:center;margin-top:4px;flex-wrap:wrap}
    .val{font-family:monospace;background:#f5f2f3;padding:2px 6px;border-radius:6px;max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    button.b{font-size:12px;padding:3px 9px;border-radius:999px;border:1px solid #ccc;background:#fff;cursor:pointer}
    button.fill{background:#1f1a1c;color:#fff;border-color:#1f1a1c}
    .st{color:#555;font-size:12px;margin-top:3px}
    .muted{color:#777}
  </style>
  <div class="pan" id="pan"><div class="hd"><span>Codes &amp; magic links</span><button class="b" id="clr">Clear all</button></div>
  <div id="genbox" style="display:none;border-top:1px solid #eee;padding:8px 0"><button class="b fill" id="gen">Open Generate Discount Code</button><div class="st" id="genst"></div></div>
  <div id="list"></div>
  <div class="st muted">Kept in Chrome's memory only (gone when Chrome closes). Links expire after 48 hours.</div></div>
  <div style="display:flex;flex-direction:column;align-items:flex-end"><button class="bub" id="bub" title="Gloot codes &amp; magic links">🏷️<span class="cnt" id="cnt"></span></button><span class="lbl">Codes</span></div>`;
  document.documentElement.appendChild(host);
  const $ = s => root.querySelector(s);
  $('#bub').onclick = () => { $('#pan').classList.toggle('open'); draw(); };
  $('#clr').onclick = async () => { await send({ type: 'clear' }); draw(); };

  // ---- Generate (the user 16 Nov): does the same clicks he does, only when he presses the button ----
  const pagePid = () => (location.pathname.match(/\/dashboard\/profile\/[a-f0-9]{24}\/([a-f0-9]{24})/) || [])[1] || '';
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  async function waitFor(fn, ms = 6000) { const t = Date.now(); while (Date.now() - t < ms) { const x = fn(); if (x) return x; await sleep(150); } return null; }
  const byText = (sel, re) => [...document.querySelectorAll(sel)].find(e => re.test((e.textContent || '').trim()));
  // the user 16 Nov: the button OPENS Saral's Generate Discount Code popup (template + Make Primary set) and points at
  // Generate; HE clicks Generate. The code and magic link then show up here to copy.
  async function generate() {
    const pid = pagePid(), st = $('#genst'), btn = $('#gen');
    if (!pid) return;
    btn.disabled = true; st.textContent = 'Opening the popup…';
    try {
      const head = byText('.tags-head', /Generate Discount Code/);
      const plus = head && head.querySelector('button');
      if (!plus) throw 'could not find "Generate Discount Code" on this page';
      head.scrollIntoView({ behavior: 'smooth', block: 'center' });
      plus.click();
      const sel = await waitFor(() => byText('span', /^Select Template$/));
      if (sel) {
        sel.parentElement.click();
        const opt = await waitFor(() => byText('[role=menuitem]', /^Default Discount Template$/));
        if (opt) { opt.click(); await sleep(400); }
      }
      const sw = await waitFor(() => [...document.querySelectorAll('input.MuiSwitch-input')].find(i => {
        let e = i; for (let k = 0; k < 6 && e.parentElement; k++) e = e.parentElement; return /Make Primary/.test(e.textContent); }), 3000);
      if (sw && !sw.checked) sw.click();
      const go = await waitFor(() => [...document.querySelectorAll('button')].find(b => (b.textContent || '').trim() === 'Generate'), 3000);
      if (go) { go.scrollIntoView({ block: 'center' }); go.style.outline = '3px solid #c2410c'; go.style.outlineOffset = '2px'; go.focus(); }
      const had = aff[pid] ? ' Note: she already has ' + aff[pid] + ' - a new code replaces it.' : '';
      st.textContent = (go ? 'Popup ready: click Generate (outlined in orange).' : 'Popup open: choose the template and click Generate.') + had + ' The code and link appear here.';
    } catch (e) { st.textContent = 'Could not open it: ' + e + '. Click the + next to "Generate Discount Code" yourself; the code still shows up here.'; }
    btn.disabled = false;
  }
  $('#gen').onclick = generate;

  function flash() { const b = $('#bub'); b.classList.add('hot'); setTimeout(() => { b.classList.remove('hot'); }, 6000); }

  function cardFor(pid) {
    if (onSaral) return null;
    return document.querySelector(`article.card[data-spid="${pid}"] .codein`) ? document.querySelector(`article.card[data-spid="${pid}"]`) :
      [...document.querySelectorAll('article.card')].find(c => c.querySelector('.codein') && c.querySelector(`.links a[href*="${pid}"]`)) || null;
  }
  function setVal(inp, v) { inp.value = v; inp.dispatchEvent(new Event('input', { bubbles: true })); inp.dispatchEvent(new Event('change', { bubbles: true })); }
  async function copy(t, btn) { try { await navigator.clipboard.writeText(t); } catch (e) {
      const ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); }
    const o = btn.textContent; btn.textContent = 'Copied'; setTimeout(() => btn.textContent = o, 1400); }

  async function draw() {
    const { items = [] } = await send({ type: 'list' });
    const n = items.length;
    const cn = $('#cnt'); cn.textContent = n; cn.style.display = n ? 'block' : 'none';
    if (!$('#pan').classList.contains('open')) return;
    const gp = onSaral ? pagePid() : '';
    $('#genbox').style.display = gp ? 'block' : 'none';
    if (gp && !$('#gen').disabled && !/Popup|Could not|Opening/.test($('#genst').textContent))
      $('#genst').textContent = aff[gp] ? 'She already has a code: ' + aff[gp] + ' (shown below).' : 'Opens the popup with Default Discount Template + Make Primary set; you click Generate.';
    const list = $('#list'); list.innerHTML = '';
    if (!n) { list.innerHTML = '<div class="muted">Nothing yet. On her Saral profile, generate the discount code; it shows up here.</div>'; return; }
    for (const it of items) {
      const card = cardFor(it.pid);
      const nm = (card && card.querySelector('h3') ? card.querySelector('h3').textContent : '') || it.name || it.code || it.pid;
      const d = document.createElement('div'); d.className = 'it';
      d.innerHTML = `<div class="nm"></div>
        <div class="row"><span class="muted">Code</span><span class="val c"></span><button class="b cc">Copy</button></div>
        <div class="row"><span class="muted">Link</span><span class="val l"></span><button class="b cl">Copy</button></div>
        <div class="row">${onSaral ? '' : '<button class="b fill">Fill her card</button>'}<button class="b rm">Remove</button></div><div class="st"></div>`;
      d.querySelector('.nm').textContent = nm + (it.t ? ' · ' + new Date(it.t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '');
      d.querySelector('.c').textContent = it.code || '(not generated yet)';
      d.querySelector('.l').textContent = it.link ? 'magic link ✓' : '(no link yet)';
      d.querySelector('.cc').disabled = !it.code; d.querySelector('.cl').disabled = !it.link;
      d.querySelector('.cc').onclick = e => copy(it.code, e.target);
      d.querySelector('.cl').onclick = e => copy(it.link, e.target);
      d.querySelector('.rm').onclick = async () => { await send({ type: 'remove', pid: it.pid }); draw(); };
      const fb = d.querySelector('.fill'), st = d.querySelector('.st');
      if (fb) {
        if (!card) { fb.disabled = true; st.textContent = 'No Posted card for her on this page (use Copy).'; }
        fb.onclick = () => {
          const c = cardFor(it.pid); if (!c) return;
          if (it.code) setVal(c.querySelector('.codein'), it.code);
          if (it.link) setVal(c.querySelector('.dashin'), it.link);
          c.scrollIntoView({ behavior: 'smooth', block: 'center' });
          st.textContent = 'Filled into her card: ' + [it.code ? 'code' : '', it.link ? 'dashboard link' : ''].filter(Boolean).join(' + ') + '. Check the draft, then Copy.';
        };
      }
      list.appendChild(d);
    }
  }
  draw();
  setInterval(draw, 3000);
  window.addEventListener('focus', draw);
})();
