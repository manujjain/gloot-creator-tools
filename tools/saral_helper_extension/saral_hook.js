// Runs inside the Saral page. READ-ONLY: it never clicks or sends anything; it only watches the answers Saral's own
// page receives when the user clicks "Generate" (coupon/create) and when the page loads her magic link.
(function () {
  const PROFILE = /\/v2\/affiliate\/([a-f0-9]{24})\/?$/;
  // Saral often answers before the extension's panel is listening: keep every message and replay it when the panel says it's ready.
  const sent = [];
  const post = m => { const x = { __glootHelper: true, ...m }; sent.push(x); window.postMessage(x, location.origin); };
  window.addEventListener('message', ev => { if (ev.source === window && ev.data && ev.data.__glootPanelReady) sent.forEach(x => window.postMessage(x, location.origin)); });
  function handle(url, body, reqBody) {
    try {
      if (!/api\.getsaral\.com\/dashboard\//.test(url)) return;
      const j = typeof body === 'string' ? JSON.parse(body) : body;
      const d = j && j.data;
      if (!d) return;
      let msg = null;
      if (/\/affiliate\/coupon\/create/.test(url)) {
        let pid = '';
        try { pid = JSON.parse(reqBody || '{}').influencerId || ''; } catch (e) {}
        const code = d.currentCode || ((d.couponCodes || []).find(c => c.isPrimary) || {}).code || '';
        if (code) msg = { kind: 'code', pid, code };
      } else if (/\/affiliate\/sathi\/[a-f0-9]{24}\/magic-link/.test(url) && d.magicLink) {
        msg = { kind: 'link', pid: (url.match(/sathi\/([a-f0-9]{24})/) || [])[1] || '', link: d.magicLink };
      } else if (/\/profile\/show\/[a-f0-9]{24}/.test(url)) {
        const p = d.profile || d.influencer || d;
        const name = p.name || p.fullName || p.full_name || [p.first_name, p.last_name].filter(Boolean).join(' ') || p.userName || p.username || '';
        if (name) msg = { kind: 'name', pid: (url.match(/show\/([a-f0-9]{24})/) || [])[1] || '', name };
      } else if (PROFILE.test(url.split('?')[0])) {
        // her affiliate details on page load: does she already have a code? (the Generate button refuses if so)
        const codes = d.coupons || d.couponCodes || (d.affiliate && (d.affiliate.coupons || d.affiliate.couponCodes)) || [];
        const code = d.currentCode || ((codes.find(c => c.isPrimary) || codes[0] || {}).code) || '';
        const pid = url.split('?')[0].match(PROFILE)[1];
        post({ kind: 'aff', pid, existingCode: code });
        if (code) msg = { kind: 'code', pid, code, existing: true };
      }
      if (msg && msg.pid) post(msg);
    } catch (e) { /* not JSON / not ours */ }
  }
  const of = window.fetch;
  window.fetch = async function (input, init) {
    const res = await of.apply(this, arguments);
    try {
      const url = typeof input === 'string' ? input : input.url;
      if (/api\.getsaral\.com\/dashboard\/(v2\/affiliate|v2\/profile\/show)/.test(url))
        res.clone().text().then(t => handle(url, t, init && init.body));
    } catch (e) {}
    return res;
  };
  // Saral's own monitoring script replaces XMLHttpRequest open/send after us (16 Nov), so also catch answers where the page
  // READS them: the response / responseText getters (not replaced by it). responseURL gives the URL; each request once.
  const RX = /api\.getsaral\.com\/dashboard\/(v2\/affiliate|v2\/profile\/show)/, seenX = new WeakSet();
  const pagePid = () => (location.pathname.match(/\/dashboard\/profile\/[a-f0-9]{24}\/([a-f0-9]{24})/) || [])[1] || '';
  ['response', 'responseText'].forEach(name => {
    const d = Object.getOwnPropertyDescriptor(XMLHttpRequest.prototype, name);
    if (!d || !d.get) return;
    Object.defineProperty(XMLHttpRequest.prototype, name, { configurable: true, enumerable: d.enumerable, get: function () {
      const v = d.get.call(this);
      try {
        if (this.readyState === 4 && !seenX.has(this) && RX.test(this.responseURL || '')) {
          seenX.add(this);
          const body = /coupon\/create/.test(this.responseURL) ? JSON.stringify({ influencerId: pagePid() }) : null;
          handle(this.responseURL, v, this.__gb || body);
        }
      } catch (e) {}
      return v;
    } });
  });
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, url) { this.__gu = url; return oo.apply(this, arguments); };
  XMLHttpRequest.prototype.send = function (body) {
    const url = String(this.__gu || '');
    this.__gb = body;
    if (RX.test(url))
      this.addEventListener('load', () => { try { if (seenX.has(this)) return; seenX.add(this);
        handle(url, this.responseType === '' || this.responseType === 'text' ? this.responseText : this.response, body); } catch (e) {} });
    return os.apply(this, arguments);
  };
})();
