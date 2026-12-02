// Keeps the captured codes / magic links in chrome.storage.session: memory only, gone when Chrome closes.
// Magic links are login tokens: never written to disk, never sent anywhere.
const TTL = 47 * 3600 * 1000;          // magic links expire after 48 hours

async function all() {
  const { items = {} } = await chrome.storage.session.get('items');
  const now = Date.now();
  for (const k of Object.keys(items)) if (now - (items[k].t || 0) > TTL) delete items[k];
  return items;
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  (async () => {
    const items = await all();
    if (m.type === 'capture' && m.pid) {
      const it = items[m.pid] || { pid: m.pid };
      if (m.kind === 'code' && (!m.existing || !it.code)) it.code = m.code;
      if (m.kind === 'link') { it.link = m.link; it.t = Date.now(); }
      if (m.kind === 'name') it.name = m.name;
      if (m.kind !== 'name') it.t = Date.now();
      if (m.kind === 'name' && !it.t) { items[m.pid] = it; await chrome.storage.session.set({ items }); return reply({ ok: true }); }
      items[m.pid] = it;
      await chrome.storage.session.set({ items });
      reply({ ok: true });
    } else if (m.type === 'list') {
      reply({ items: Object.values(items).filter(x => x.code || x.link).sort((a, b) => (b.t || 0) - (a.t || 0)) });
    } else if (m.type === 'remove') {
      delete items[m.pid]; await chrome.storage.session.set({ items }); reply({ ok: true });
    } else if (m.type === 'clear') {
      await chrome.storage.session.set({ items: {} }); reply({ ok: true });
    }
  })();
  return true;
});
