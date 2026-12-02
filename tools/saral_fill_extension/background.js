// Gloot Saral Fill - holds ONE pending draft in chrome.storage.session (memory only, gone when Chrome closes).
// One-time use: the Saral tab takes it (and it is deleted) when her thread opens; it expires after 10 minutes.
// The draft can contain her dashboard magic link (a login token): never written to disk, never logged, never sent anywhere.
const KEY = 'gsfill_pending';
const TTL = 10 * 60 * 1000;
const URL_RX = /^https:\/\/app\.getsaral\.com\/dashboard\/inbox\?threadId=([A-Za-z0-9]+)$/;
const EMAIL_RX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

async function pending() {
  const o = await chrome.storage.session.get(KEY);
  const p = o[KEY];
  if (p && Date.now() - (p.t || 0) > TTL) { await chrome.storage.session.remove(KEY); return null; }
  return p || null;
}
const tidOf = u => { try { const x = new URL(u); return x.hostname === 'app.getsaral.com' && x.pathname.startsWith('/dashboard/inbox') ? (x.searchParams.get('threadId') || '') : ''; } catch (e) { return ''; } };

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  (async () => {
    if (!m || typeof m.type !== 'string' || !m.type.startsWith('gsfill-')) return reply({});
    if (m.type === 'gsfill-set') {
      const p = m.p || {};
      const u = String(p.url || ''), mm = u.match(URL_RX);
      if (!mm) return reply({ ok: false, msg: 'This card has no Saral thread link.' });
      if (!EMAIL_RX.test(String(p.email || ''))) return reply({ ok: false, msg: 'This card has no creator email, so the thread cannot be checked.' });
      if (!p.text || String(p.text).length > 60000 || String(p.html || '').length > 200000) return reply({ ok: false, msg: 'No draft text.' });
      const rec = { t: Date.now(), tid: mm[1], url: u, email: String(p.email).toLowerCase(), who: String(p.who || '').slice(0, 80),
                    html: String(p.html || ''), text: String(p.text) };
      await chrome.storage.session.set({ [KEY]: rec });
      // her thread already open in a tab? switch to it (never navigate a tab away from what it shows)
      const tabs = await chrome.tabs.query({ url: 'https://app.getsaral.com/*' });
      const t = tabs.find(x => tidOf(x.url || '') === rec.tid);
      if (t) {
        await chrome.tabs.update(t.id, { active: true });
        try { await chrome.windows.update(t.windowId, { focused: true }); } catch (e) {}
        try { await chrome.tabs.sendMessage(t.id, { type: 'gsfill-now' }); } catch (e) {}
        return reply({ ok: true, msg: 'Switched to her open Saral thread.' });
      }
      await chrome.tabs.create({ url: u, active: true });
      return reply({ ok: true, msg: 'Opened her Saral thread in a new tab.' });
    }
    if (m.type === 'gsfill-take') {
      const p = await pending();
      if (!p) return reply({});
      if (p.tid !== String(m.tid || '')) return reply({ other: true });
      await chrome.storage.session.remove(KEY);           // one-time use
      return reply({ p });
    }
    if (m.type === 'gsfill-clear') { await chrome.storage.session.remove(KEY); return reply({ ok: true }); }
    reply({});
  })();
  return true;
});
