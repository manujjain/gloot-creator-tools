// Gloot Saral Fill - runs inside the Saral page (MAIN world). Never clicks or sends anything. Two jobs:
// (a) read the thread's addresses (below), (b) put the draft into the reply box fill.js marked, via Quill's API (further down).
// It watches the answer Saral's own page receives when a thread opens (GET /dashboard/inbox/email/<threadId>) and passes
// ONLY the e-mail addresses of that thread (from / to / cc fields, never message bodies) to fill.js, so the Fill can
// check the thread belongs to the right creator. Separate from the "Gloot Saral helper" extension (own message keys).
(function () {
  if (window.__gsFillHook) return;
  window.__gsFillHook = true;
  const RX = /api\.getsaral\.com\/dashboard\/inbox\/email\/([A-Za-z0-9]+)/;
  const ADDR = /[\w.+'-]+@[\w-]+(\.[\w-]+)+/g;
  const SKIP = /body|html|text|snippet|subject|content|attach|preview|summary/i;
  const sent = [];
  const post = m => { const x = { __gsFillThread: true, ...m }; sent.push(x); window.postMessage(x, location.origin); };
  window.addEventListener('message', ev => { if (ev.source === window && ev.data && ev.data.__gsFillReady) sent.forEach(x => window.postMessage(x, location.origin)); });
  function addrsOf(o, out) {
    if (!o || typeof o !== 'object') return;
    for (const k of Object.keys(o)) {
      if (SKIP.test(k)) continue;
      const v = o[k];
      if (typeof v === 'string') (v.match(ADDR) || []).forEach(a => out.add(a.toLowerCase()));
      else if (v && typeof v === 'object') { try { (JSON.stringify(v).match(ADDR) || []).forEach(a => out.add(a.toLowerCase())); } catch (e) {} }
    }
  }
  const seen = new Set();
  function handle(url, body) {
    try {
      const m = String(url || '').split('?')[0].match(RX);
      if (!m) return;
      const j = typeof body === 'string' ? JSON.parse(body) : body;
      const d = j && j.data;
      if (!d) return;
      const out = new Set();
      (d.emails || []).forEach(e => addrsOf(e, out));
      const top = {}; Object.keys(d).forEach(k => { if (k !== 'emails') top[k] = d[k]; }); addrsOf(top, out);
      const key = m[1] + '|' + [...out].sort().join(',');
      if (seen.has(key)) return; seen.add(key);
      post({ tid: m[1], addrs: [...out], n: (d.emails || []).length });
    } catch (e) { /* not JSON / not ours */ }
  }
  const of = window.fetch;
  window.fetch = async function (input, init) {
    const res = await of.apply(this, arguments);
    try {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      if (RX.test(url)) res.clone().text().then(t => handle(url, t)).catch(() => {});
    } catch (e) {}
    return res;
  };
  // Saral's monitoring script re-wraps XHR open/send, so (like the helper extension) read answers where the page reads them.
  const seenX = new WeakSet();
  ['response', 'responseText'].forEach(name => {
    const d = Object.getOwnPropertyDescriptor(XMLHttpRequest.prototype, name);
    if (!d || !d.get) return;
    Object.defineProperty(XMLHttpRequest.prototype, name, { configurable: true, enumerable: d.enumerable, get: function () {
      const v = d.get.call(this);
      try { if (this.readyState === 4 && !seenX.has(this) && RX.test(this.responseURL || '')) { seenX.add(this); handle(this.responseURL, v); } } catch (e) {}
      return v;
    } });
  });
  // Fill (asked by fill.js, which has already checked the thread/email): Saral's reply box is
  // Quill 1.3.7 (react-quill). The Quill instance is only reachable from the page itself (.ql-container.__quill), so the
  // text is put in here with Quill's own API - the same call Saral uses for templates - as source "user", which is what
  // Saral's onChange needs to take the text into its state (Send). Only into the exact box fill.js marked.
  // If the box has text (an older draft, Saral's SIA suggestion, typed text) it is REPLACED (the user, 19 Nov): what was there
  // is handed back to fill.js (that tab's memory only) so its Undo button can put it back exactly ("restore" below).
  // Nothing is stored or logged here; the draft is only passed through.
  window.addEventListener('message', ev => {
    const d = ev.data;
    if (ev.source !== window || !d || typeof d.nonce !== 'string') return;
    const paste = d.__gsFillPaste === 1 && typeof d.html === 'string', restore = d.__gsFillRestore === 1 && Array.isArray(d.ops);
    if (!paste && !restore) return;
    let r;
    try {
      const el = [...document.querySelectorAll('[data-gsfill-target]')].find(e => e.getAttribute('data-gsfill-target') === d.nonce);
      const c = el && el.closest('.ql-container'), q = c && c.__quill;
      if (!el) r = { ok: false, why: 'reply box not found' };
      else if (!q || q.root !== el || typeof q.clipboard?.dangerouslyPasteHTML !== 'function') r = { ok: false, why: 'no Quill editor on the box' };
      else if (restore) {                                      // Undo: put back exactly what was in the box
        q.setContents({ ops: d.ops }, 'user');
        r = { ok: true };
      } else {
        const had = !!q.getText().trim() || q.getLength() > 1;
        const prev = had ? q.getContents().ops : null;
        if (had) q.setContents([], 'user');                    // clear (source user, so Saral's state follows)
        q.focus();
        q.clipboard.dangerouslyPasteHTML(0, d.html, 'user');
        const n = q.getLength();                               // drop the one empty line Quill leaves after the pasted text
        if (n > 1 && q.getText(n - 2, 2) === '\n\n') q.deleteText(n - 2, 1, 'user');
        r = { ok: true, prev };
      }
    } catch (e) { r = { ok: false, why: 'Quill error: ' + (e && e.message || e) }; }
    window.postMessage({ __gsFillPasted: true, nonce: d.nonce, ok: r.ok, why: r.why || '', prev: r.prev || null }, location.origin);
  });
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, url) { this.__gsfu = url; return oo.apply(this, arguments); };
  XMLHttpRequest.prototype.send = function () {
    const url = String(this.__gsfu || '');
    if (RX.test(url)) this.addEventListener('load', () => { try { if (seenX.has(this)) return; seenX.add(this);
      handle(this.responseURL || url, this.responseType === '' || this.responseType === 'text' ? this.responseText : this.response); } catch (e) {} });
    return os.apply(this, arguments);
  };
})();
