// Stacked creator filters (the user 26 Nov 2026). Loaded after app.js. Read-only: one GET /api/filters, no POST.
// Levels drill down in the order he adds them: Order status -> Days since delivered -> Posted -> Follow-up ...
// Inside a level the ticked options are OR; levels combine with AND. Each option shows how many creators it would
// leave, counted among the creators that pass the levels ABOVE it. Options and labels come from the server
// (live data/*.csv), nothing is hard-coded here. A creator is her creator ID (cards: data-cid, else data-email).
// Draft status + "Write draft" (26-27 Nov). Every result row says "Draft ready", "Draft outdated" (she wrote after
// the draft was made) or "No draft": decided by the server from the card files + her newest message. Rows without a
// ready draft get ONE button, named after what it asks for:
//   "Write follow-up" (she has not posted, has a delivery, did not write last) -> the background worker (27 Nov, ~40 s):
//        POST /api/draft_for_email {emails:[...], kind:"followup"}  (draft_worker.py followup; the follow-ups of one
//        "all shown" click go together, at most 5 per worker job = one Claude call each; no note)
//   "Write reply" (she wrote last) -> the reply worker: POST /api/draft_for_email {emails:[her email]}  (NO note: a note
//        would reach the draft as "The user's instructions" and force a draft)
// One request per creator, never a shared note. At most MAX_OUT drafts are outstanding at any time (asked and not
// drafted yet, across clicks; the server counts the open requests in the queue files) -> "N in progress".
// A creator in a colleague stage (draft_pack.py EARLY) is never reported as asked: her row says "skipped: colleague stage".
// On the STAGING copy (the server says staging:true) NOTHING is posted: the requests it would send are shown instead.
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const KEY = 'la:fx';
  let state = { open: false, only: false, levels: [] };       // levels: [{k: dimension key, sel: [option values]}]
  try { const s = JSON.parse(localStorage.getItem(KEY) || 'null'); if (s && Array.isArray(s.levels)) state = { open: false /* the user 27 Nov: collapsed on every load */, only: false, levels: s.levels.filter(l => l && typeof l.k === 'string').map(l => ({ k: l.k, sel: Array.isArray(l.sel) ? l.sel.map(String) : [] })) }; } catch (e) {}
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ open: state.open, levels: state.levels })); } catch (e) {} };   // QA 27 Nov: "only" is never saved
  let data = null, err = '';

  const st = document.createElement('style');
  st.textContent = '#la-fx{background:var(--surface,#fff);border:1px solid var(--line,#eadfe4);border-radius:12px;padding:10px 14px;font-size:14.5px}' +
    '#la-fx .fx-head{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}' +
    '#la-fx button{font:600 13.5px var(--body,system-ui);border:1px solid var(--line,#eadfe4);background:var(--surface,#fff);color:var(--fg,#231a1f);padding:5px 11px;border-radius:999px;cursor:pointer}' +
    '#la-fx button:focus-visible{outline:2px solid var(--accent,#b8336a);outline-offset:2px}' +
    '#la-fx button.fx-toggle{font-size:14.5px}#la-fx button.fx-toggle[aria-expanded="true"]{background:var(--accent-soft,#f8e3ec)}' +
    '#la-fx.la-slim{padding:0;border-radius:10px;border-color:#d9cfd3;background:#fbf8f9;font:14px system-ui,sans-serif}' +
    '#la-fx.la-slim button.fx-toggle{border:0;background:none;padding:7px 4px 7px 12px;font:700 14px system-ui,sans-serif;color:inherit;border-radius:10px}' +
    '#la-fx.la-slim .fx-sum{font-size:13px;color:#6b5d63;padding-right:12px}' +
    '#la-fx .fx-sum{color:var(--muted,#6f6168);flex:1 1 200px;min-width:0}#la-fx .fx-sum b{color:var(--fg,#231a1f)}' +
    '#la-fx .fx-body{margin-top:10px;display:flex;flex-direction:column;gap:10px}' +
    '#la-fx .fx-level{border-top:1px solid var(--line,#eadfe4);padding-top:8px}' +
    '#la-fx .fx-lhead{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;margin-bottom:6px}' +
    '#la-fx .fx-lhead b{font-family:var(--display,inherit)}#la-fx .fx-lhead .fx-in{color:var(--muted,#6f6168);font-size:13px;flex:1 1 auto}' +
    '#la-fx .fx-lhead button{padding:2px 9px;font-size:12.5px;font-weight:600}' +
    '#la-fx .fx-opts,#la-fx .fx-add{display:flex;flex-wrap:wrap;gap:6px}' +
    '#la-fx .fx-opts button[aria-pressed="true"]{background:var(--accent,#b8336a);border-color:var(--accent,#b8336a);color:var(--bg,#fff)}' +
    '#la-fx .fx-opts button .n{font-family:var(--mono,monospace);font-weight:500;font-size:12.5px;opacity:.8;margin-left:5px}' +
    '#la-fx .fx-add{align-items:center;border-top:1px solid var(--line,#eadfe4);padding-top:8px}#la-fx .fx-add span{color:var(--muted,#6f6168);font-size:13px}' +
    '#la-fx .fx-add button{border-style:dashed}' +
    '#la-fx .fx-res{border-top:1px solid var(--line,#eadfe4);padding-top:8px}' +
    '#la-fx .fx-rhead{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;margin-bottom:6px}#la-fx .fx-rhead label{display:inline-flex;gap:6px;align-items:center;cursor:pointer}' +
    '#la-fx .fx-list{max-height:420px;overflow:auto;border:1px solid var(--line,#eadfe4);border-radius:8px}' +
    '#la-fx .fx-row{display:grid;grid-template-columns:minmax(120px,170px) minmax(110px,150px) minmax(0,1fr) auto;gap:4px 12px;align-items:baseline;padding:6px 10px;border-bottom:1px solid var(--line,#eadfe4)}#la-fx .fx-row:last-child{border-bottom:0}' +
    '#la-fx .fx-row > .fx-note:only-child{grid-column:1 / -1}' +
    '#la-fx .fx-row .nm{font-weight:600;flex:0 1 230px;min-width:0;overflow-wrap:anywhere}#la-fx .fx-row .id{font-family:var(--mono,monospace);font-size:12px;color:var(--muted,#6f6168);margin-left:6px;font-weight:400}' +
    '#la-fx .fx-row .facts{flex:1 1 260px;min-width:0;color:var(--muted,#6f6168);font-size:13.5px}' +
    '#la-fx .fx-row .acts{display:flex;gap:6px;align-items:center;justify-content:flex-end}#la-fx .fx-row .acts a{font-size:13px;color:var(--accent,#b8336a)}#la-fx .fx-row .acts button{padding:2px 9px;font-size:12.5px}' +
    '#la-fx .fx-row .ds{flex:0 1 auto;font-size:12.5px;color:var(--muted,#6f6168)}#la-fx .fx-row .ds b{display:inline-block;font-weight:600;padding:1px 8px;border-radius:999px;border:1px solid var(--line,#eadfe4);color:var(--muted,#6f6168);margin-right:5px;white-space:nowrap}' +
    '#la-fx .fx-row .ds.ok b{background:#e3f4e8;border-color:#b7dfc3;color:#17603a}#la-fx .fx-row .ds.old b{background:#fdf0d5;border-color:#ecd08f;color:#7a4d00}' +
    '#la-fx .fx-row .flag{display:inline-block;font-size:12px;padding:0 7px;border-radius:999px;background:#fdf0d5;color:#7a4d00;margin-left:6px;white-space:nowrap}' +
    '#la-fx .fx-prog{font-weight:600;color:#7a4d00}' +
    '#la-fx .fx-row .acts{flex-wrap:wrap;max-width:330px}#la-fx .fx-row .acts > *{white-space:nowrap}#la-fx .fx-row .acts .fx-note{white-space:normal}#la-fx .fx-row .acts .rq{font-size:12.5px;color:#17603a;font-weight:600}' +
    '#la-fx button.fx-wr{background:#1f1a1c;border-color:#1f1a1c;color:#fff}#la-fx button:disabled{opacity:.5;cursor:default}' +
    '#la-fx .fx-ask{display:inline-flex;flex-wrap:wrap;gap:6px;align-items:center;font-weight:600}' +
    '#la-fx .fx-would{border:1px dashed var(--line,#d9c9d1);border-radius:8px;padding:8px 10px;margin-bottom:8px;font-size:13px;background:var(--accent-soft,#fbf1f5)}' +
    '#la-fx .fx-would.err{border-color:var(--miss,#b42318)}#la-fx .fx-would .x{float:right;padding:0 8px}' +
    '#la-fx .fx-would pre{margin:6px 0 0;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.45 var(--mono,monospace);max-height:220px;overflow:auto}' +
    '#la-fx .fx-note{color:var(--muted,#6f6168);font-size:13px}#la-fx .fx-err{color:var(--miss,#b42318);font-weight:600}' +
    'main article.card.la-fx-hide{display:none!important}' +
    '#la-fx-only{position:fixed;left:16px;bottom:48px;z-index:65;display:flex;gap:10px;align-items:center;background:#7a4d00;color:#fff;font:600 14px system-ui,sans-serif;padding:7px 8px 7px 14px;border-radius:999px;box-shadow:0 4px 14px rgba(0,0,0,.25);max-width:calc(100vw - 32px)}' +
    '#la-fx-only[hidden]{display:none}#la-fx-only span{display:flex;flex-wrap:wrap;gap:4px;align-items:center}#la-fx-only .la-fx-go{background:transparent!important;color:#fff!important;text-decoration:underline;padding:0 4px!important}#la-fx-only button{font:inherit;border:1px solid #fff;background:#fff;color:#7a4d00;border-radius:999px;padding:2px 12px;cursor:pointer}' +
    '@media (max-width:760px){#la-fx .fx-row{grid-template-columns:minmax(0,1fr) auto}#la-fx .fx-row .nm{grid-column:1}#la-fx .fx-row .ds{grid-column:2;justify-self:end}' +
    '#la-fx .fx-row .facts,#la-fx .fx-row .acts{grid-column:1 / -1}#la-fx .fx-row .acts{justify-content:flex-start;max-width:none}}' +
    '@media (max-width:560px){#la-fx{padding:10px}}';
  document.head.appendChild(st);

  const box = document.createElement('section');
  box.id = 'la-fx'; box.setAttribute('aria-label', 'Filter creators');
  const intro = $('main .intro'), main = $('main');
  box.style.margin = '12px 0';
  const lead = intro && [...intro.children].filter(e => e.tagName === 'H1' || e.tagName === 'P').pop();     // title + its first line stay on top
  if (lead) lead.after(box); else if (intro) intro.prepend(box); else if (main) main.prepend(box); else document.body.prepend(box);   // inside .intro: the tab switchers hide every other child of <main>

  const dim = k => data.dims.find(d => d.key === k);
  const pass = (c, lv) => !lv.sel.length || lv.sel.includes(c.v[lv.k]);
  const upTo = n => data.creators.filter(c => state.levels.slice(0, n).every(lv => pass(c, lv)));     // creators that pass the first n levels
  const active = () => state.levels.filter(lv => lv.sel.length);
  function tidy() {                 // drop levels / options the live data no longer has (a status that disappeared, an old save)
    const seen = new Set();
    state.levels = state.levels.filter(lv => { const d = dim(lv.k); if (!d || seen.has(lv.k)) return false; seen.add(lv.k); lv.sel = lv.sel.filter(v => d.options.some(o => o.v === v)); return true; });
  }
  const label = (k, v) => { const o = dim(k).options.find(x => x.v === v); return o ? o.label : v; };

  // ---- cards on the page: whose card is it (creator ID from data-cid, else her email) ----
  let byEmail = {};
  const cardCid = c => c.dataset.cid || byEmail[(c.dataset.email || '').trim().toLowerCase()] || '';
  const cards = () => $$('main article.card[id]').filter(c => !c.closest('#archlist') && !c.classList.contains('la-removed'));
  function applyCards() {
    if (!data) return;
    const on = state.only && active().length > 0;
    const ok = on ? new Set(upTo(state.levels.length).map(c => c.id)) : null;
    cards().forEach(c => { const id = cardCid(c); c.classList.toggle('la-fx-hide', !!(on && id && !ok.has(id))); });
    $$('main article.card.la-fx-hide').forEach(c => { if (!on) c.classList.remove('la-fx-hide'); });
    // QA 27 Nov: while "only their cards" is on, a clear bar says so, with Show all
    let bar = document.getElementById('la-fx-only');
    if (!on) { if (bar) bar.hidden = true; return; }
    if (!bar) {
      bar = document.createElement('div'); bar.id = 'la-fx-only'; bar.setAttribute('role', 'status');
      bar.innerHTML = '<span></span><button type="button">Show all</button>';
      bar.querySelector('button').addEventListener('click', () => { state.only = false; render(); });
      document.body.appendChild(bar);
    }
    bar.hidden = false;
    // 27 Nov (the count showed cards that weren't visible): count only cards you can SEE on this tab; say which
    // other tabs hold the rest (click to go there) and how many matching creators have no card at all
    const mine = cards().filter(c => !c.classList.contains('la-fx-hide'));
    const seen = mine.filter(c => c.getClientRects().length > 0).length;
    const other = {};
    let subHidden = 0;                  // on this tab, but hidden by a sub-filter chip (e.g. "She wrote · reply owed")
    mine.forEach(c => {
      if (c.getClientRects().length) return;
      const sec = c.closest('section[id]'), tb = sec && document.querySelector('.ptabs button[data-t="' + sec.id + '"]');
      if (tb && tb.getAttribute('aria-selected') !== 'true') { const k = sec.id; other[k] = other[k] || { n: 0, name: tb.textContent.replace(/\s*\(\d+\)\s*$/, '') }; other[k].n++; }
      else subHidden++;
    });
    const withCard = new Set(mine.map(cardCid));
    const total = upTo(state.levels.length).length, none = upTo(state.levels.length).filter(c => !withCard.has(c.id)).length;
    const span = bar.querySelector('span');
    span.textContent = 'Their cards here: ' + seen;
    Object.entries(other).forEach(([k, o]) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'la-fx-go';
      b.textContent = o.n + ' in ' + o.name;
      b.addEventListener('click', () => { const tb = document.querySelector('.ptabs button[data-t="' + k + '"]'); if (tb) tb.click(); setTimeout(applyCards, 50); });
      span.append(' · ', b);
    });
    if (subHidden) span.append(' · ' + subHidden + ' hidden by a sub-filter here (pick "All cards")');
    if (none) span.append(' · ' + none + ' of ' + total + ' have no card yet');
  }
  setInterval(() => { if (state.only) applyCards(); }, 2500);       // cards that arrive later (auto reload, queue cards) follow the filter

  function facts(c) {
    const p = [];
    p.push(c.order || 'No order yet');
    if (c.days != null) p.push('delivered ' + (c.days === 0 ? 'today' : c.days + (c.days === 1 ? ' day ago' : ' days ago')));
    p.push(c.stories || c.posts ? 'posted (' + c.stories + (c.stories === 1 ? ' story, ' : ' stories, ') + c.posts + (c.posts === 1 ? ' post)' : ' posts)') : 'not posted');
    if (c.fu) p.push(c.fu + (c.fu === 1 ? ' follow-up' : ' follow-ups'));
    if (c.status && !(c.fu && /^followup_\d+$/.test(c.status))) p.push(c.status.replace(/_/g, ' '));   // "1 follow-up" already says it
    if (c.wrote) p.push((c.wrote === 'she' ? 'she wrote last' : 'we wrote last') + (c.last_contact ? ' (' + c.last_contact + ')' : ''));
    return p.join(' · ');
  }

  // ---- draft status + Write draft ----
  const MAX_OUT = 20;                  // most drafts outstanding at any time (asked, not drafted yet), across clicks
  const MAX_REPLY = 10;                // most REPLY requests in one "all shown" click (each starts a worker job that waits its turn); follow-ups only have MAX_OUT
  const pickBatch = list => { let nr = 0; const out = []; for (const c of list) { if (out.length >= room()) break; if (c.write === 'reply') { if (nr >= MAX_REPLY) continue; nr++; } out.push(c); } return out; };
  const EMAIL_RE = /^[^@\s,;<>"']+@[^@\s,;<>"']+\.[a-z]{2,}$/;      // server.py EMAIL_RE
  const DLABEL = { ready: 'Draft ready', outdated: 'Draft outdated', answered: 'Answered', none: 'No draft' };
  const KIND = { followup: 'follow-up', reply: 'reply' };
  let mine = {};                       // creator id -> {st: 'asked' | 'staging' | 'skipped', kind, t}  (this page view; the server reports real open requests)
  let ask = false, last = null, sending = false;   // ask: the "all shown" question is open; last: {cls, msg, req} shown above the list
  const asked = c => c.asked ? { st: 'asked', kind: c.asked } : mine[c.id] || null;
  const inProgress = () => data.creators.filter(c => c.draft !== 'ready' && (c.asked || (mine[c.id] && mine[c.id].st !== 'skipped'))).length;
  const room = () => Math.max(0, MAX_OUT - inProgress());
  const canWrite = c => c.draft !== 'ready' && !!c.write && !asked(c) && EMAIL_RE.test(c.email || '');
  function request(c) {                // the ONE request for this creator (no note, no shared text)
    if (c.write === 'reply') return { url: '/api/draft_for_email', body: { emails: [c.email] } };
    return { url: '/api/draft_for_email', body: { emails: [c.email], kind: 'followup' } };
  }
  // the requests of one click: every reply on its own; follow-ups together, at most FU_JOB per worker job (27 Nov; server.py FU_JOB)
  const FU_JOB = 5;
  function requests(go) {
    const out = go.filter(c => c.write === 'reply').map(c => ({ who: [c], ...request(c) }));
    const fu = go.filter(c => c.write === 'followup');
    const jobs = [];
    for (let i = 0; i < fu.length; i += FU_JOB) {     // jobs of at most FU_JOB, in list order, before the replies
      const ch = fu.slice(i, i + FU_JOB);
      jobs.push({ who: ch, url: '/api/draft_for_email', body: { emails: ch.map(c => c.email), kind: 'followup' } });
    }
    return jobs.concat(out);
  }
  async function writeDrafts(list) {
    if (sending) return;
    list = list.filter(canWrite); if (!list.length) return;
    const skip = list.filter(c => c.colleague), go = list.filter(c => !c.colleague).slice(0, room());
    skip.forEach(c => { mine[c.id] = { st: 'skipped', kind: c.write, t: Date.now() }; });
    const skipTxt = skip.length ? 'Not asked, skipped: ' + skip.map(c => c.id + ' (Saral stage ' + (c.stage || '?') + ', colleague stage: the drafting pipeline skips it)').join(', ') + '. ' : '';
    ask = false;
    if (!go.length) { last = { cls: 'err', msg: skipTxt || 'Nothing asked: ' + MAX_OUT + ' drafts are already in progress.', req: '' }; render(); return; }
    const what = c => c.id + ' ' + KIND[c.write];
    if (data.staging) {               // staging copy: nothing leaves the page
      go.forEach(c => { mine[c.id] = { st: 'staging', kind: c.write, t: Date.now() }; });
      const rq = requests(go);
      last = { cls: '', msg: skipTxt + 'Staging: nothing was sent or saved. The real app would send ' + rq.length + ' request' + (rq.length === 1 ? '' : 's') + ' for ' + go.length + ' draft' + (go.length === 1 ? '' : 's') + ' (' + go.map(what).join(', ') + '):',
        req: rq.map(r => 'POST ' + r.url + '\n' + JSON.stringify(r.body, null, 1)).join('\n\n') };
      render(); return;
    }
    sending = true; const okd = [], bad = [], rqs = requests(go);
    for (let i = 0; i < rqs.length; i++) {
      const rq = rqs[i];
      rq.who.forEach(c => { mine[c.id] = { st: 'asked', kind: c.write, t: Date.now() }; });
      last = { cls: '', msg: skipTxt + 'Asking: ' + (i + 1) + ' of ' + rqs.length + ' (' + rq.who.map(what).join(', ') + ')…', req: '' }; render();
      let r;
      try { r = await (await fetch(rq.url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(rq.body) })).json(); }
      catch (e) { r = { ok: false, error: 'Local server not reachable.' }; }
      const took = new Set([...((r && r.started) || []), ...((r && r.already) || [])]);
      rq.who.forEach(c => {
        if (r && r.ok && (r.fallback || took.has(c.email))) okd.push(what(c));
        else { delete mine[c.id]; bad.push(c.id + ': ' + ((r && (r.error || r.msg)) || 'no answer')); }
      });
    }
    sending = false;
    last = { cls: bad.length ? 'err' : '', msg: skipTxt + (okd.length ? 'Asked: ' + okd.join(', ') + '. The background worker is drafting them (about 35-40 s each, one after another). ' : '') + (bad.length ? 'NOT asked: ' + bad.join('; ') : ''), req: '' };
    if (window.__laLoadLog) window.__laLoadLog(); if (window.__laWorkerPoll) window.__laWorkerPoll();
    render(); load();
  }
  // while drafts are in progress the list refreshes by itself, so finished ones turn into "Draft ready" and free a place
  setInterval(() => { if (data && !document.hidden && !sending && !data.staging && inProgress()) load(); }, 30000);

  function render() {
    if (err) { box.innerHTML = '<div class="fx-head"><b>Filter creators</b> <span class="fx-err">' + esc(err) + '</span> <button type="button" data-a="reload">Try again</button></div>'; return; }
    if (!data) { box.innerHTML = '<div class="fx-head"><b>Filter creators</b> <span class="fx-note">Loading…</span></div>'; return; }
    const res = upTo(state.levels.length), act = active();
    const sum = act.length
      ? act.map(lv => esc(dim(lv.k).label) + ': <b>' + lv.sel.map(v => esc(label(lv.k, v))).join(' or ') + '</b>').join(' › ') + ' = <b class="fx-total">' + res.length + '</b> of ' + data.creators.length + ' creators' +
        (state.only ? ' · only their cards are shown' : '')
      : data.creators.length + ' creators · no filter set';
    box.classList.toggle('la-slim', !state.open);      // 27 Nov: closed = slim bar like "Ready-made emails"
    let h = '<div class="fx-head"><button type="button" class="fx-toggle" data-a="toggle" aria-expanded="' + state.open + '">' + (state.open ? '▼' : '▶') + ' Filter creators</button>' +
      '<span class="fx-sum">' + sum + '</span>' + (state.levels.length && state.open ? '<button type="button" data-a="clearall">Clear all</button>' : '') + '</div>';
    if (state.open) {
      h += '<div class="fx-body">';
      state.levels.forEach((lv, i) => {
        const d = dim(lv.k), pool = upTo(i), n = {};
        pool.forEach(c => { n[c.v[lv.k]] = (n[c.v[lv.k]] || 0) + 1; });
        h += '<div class="fx-level" data-i="' + i + '" data-k="' + esc(lv.k) + '"><div class="fx-lhead"><b>' + (i + 1) + '. ' + esc(d.label) + '</b>' +
          '<span class="fx-in" title="' + esc(d.source) + '">among ' + pool.length + (i ? ' from the steps above' : ' creators') + '</span>' +
          (lv.sel.length ? '<button type="button" data-a="clear">Clear</button>' : '') + '<button type="button" data-a="remove" aria-label="Remove this step">Remove ✕</button></div><div class="fx-opts">';
        d.options.forEach(o => {
          const on = lv.sel.includes(o.v), cnt = n[o.v] || 0;
          if (!cnt && !on) return;                    // nothing left under this option: not shown
          h += '<button type="button" data-a="opt" data-v="' + esc(o.v) + '" aria-pressed="' + on + '">' + esc(o.label) + '<span class="n">' + cnt + '</span></button>';
        });
        h += '</div></div>';
      });
      const free = data.dims.filter(d => !state.levels.some(lv => lv.k === d.key));
      if (free.length) h += '<div class="fx-add"><span>' + (state.levels.length ? 'Then narrow by:' : 'Filter by:') + '</span>' +
        free.map(d => '<button type="button" data-a="add" data-k="' + esc(d.key) + '" title="' + esc(d.source) + '">+ ' + esc(d.label) + '</button>').join('') + '</div>';
      h += '<div class="fx-res"><div class="fx-rhead"><b><span class="fx-count">' + res.length + '</span> creator' + (res.length === 1 ? '' : 's') + (act.length ? ' match' + (res.length === 1 ? 'es' : '') : '') + '</b>' +
        '<label><input type="checkbox" data-a="only"' + (state.only ? ' checked' : '') + '> Show only their cards on this page</label>' +
        '<button type="button" data-a="copy">Copy list</button><span class="fx-note">Data as of ' + esc(data.asof) + '</span><button type="button" data-a="reload">Reload data</button></div>';
      if (act.length) {
        const all = res.filter(canWrite), todo = all.filter(c => !c.colleague), nIn = inProgress(), free = room(), batch = pickBatch(todo);
        const nf = batch.filter(c => c.write === 'followup').length, nr = batch.length - nf, kinds = nr + ' repl' + (nr === 1 ? 'y' : 'ies') + ' + ' + nf + ' follow-up' + (nf === 1 ? '' : 's'),
          held = todo.filter(c => c.write === 'reply').length > nr && nr >= MAX_REPLY ? ' · max ' + MAX_REPLY + ' replies a click' : '';
        if (todo.length || nIn) h += '<div class="fx-rhead fx-bulk">' +
          (nIn ? '<span class="fx-prog" data-n="' + nIn + '">' + nIn + ' in progress (max ' + MAX_OUT + ' at a time)</span>' : '') +
          (!todo.length ? '' : ask && batch.length
            ? '<span class="fx-ask" role="alertdialog" aria-label="Confirm">Ask for ' + batch.length + ' draft' + (batch.length === 1 ? '' : 's') + ' (' + kinds + ': ' + esc(batch.slice(0, 6).map(c => c.id).join(', ')) + (batch.length > 6 ? ' …' : '') + ')' + held + '? ' +
              '<button type="button" class="fx-wr" data-a="bulkyes">Yes, write ' + batch.length + '</button><button type="button" data-a="bulkno">Cancel</button></span>'
            : '<button type="button" class="fx-wr" data-a="bulk"' + (free && !sending ? '' : ' disabled title="' + MAX_OUT + ' drafts are in progress: more can be asked when they finish"') + '>' +
              (!free ? 'Wait: ' + nIn + ' drafts in progress' : batch.length < todo.length ? 'Write drafts for the first ' + batch.length + ' of ' + todo.length + ' shown (' + kinds + ')' : 'Write drafts for all ' + todo.length + ' shown (' + kinds + ')') + '</button>') +
          (all.length > todo.length ? '<span class="fx-note">' + (all.length - todo.length) + ' in a colleague stage are left out</span>' : '') +
          (data.staging && Object.keys(mine).length ? '<button type="button" data-a="clearmine">Clear staging test marks</button>' : '') + '</div>';
        if (last) h += '<div class="fx-would' + (last.cls ? ' ' + last.cls : '') + '" role="status"><button type="button" class="x" data-a="closewould" aria-label="Close">✕</button>' + esc(last.msg) + (last.req ? '<pre>' + esc(last.req) + '</pre>' : '') + '</div>';
        const open = cards(), cardOf = {};
        open.forEach(c => { const id = cardCid(c); if (id && !cardOf[id]) cardOf[id] = c.id; });
        h += '<div class="fx-list">' + (res.length ? res.map(c => '<div class="fx-row" data-id="' + esc(c.id) + '"><span class="nm">' + esc(c.name || c.email || c.id) + '<span class="id">' + esc(c.id) + '</span></span>' +
          '<span class="ds ' + ({ ready: 'ok', outdated: 'old' }[c.draft] || 'no') + '" data-draft="' + esc(c.draft) + '"><b>' + DLABEL[c.draft] + '</b>' + esc(c.draft_note || '') + '</span>' +
          '<span class="facts">' + esc(facts(c)) + (c.story_pending ? '<span class="flag" data-f="story">story pending review' + (c.story_pending > 1 ? ' (' + c.story_pending + ')' : '') + '</span>' : '') +
          (c.colleague ? '<span class="flag" data-f="colleague">colleague stage: ' + esc(c.stage) + '</span>' : '') + '</span><span class="acts">' +
          (c.draft === 'ready' ? '' : (a => a
            ? '<span class="rq" data-st="' + a.st + '"' + (a.st === 'skipped' ? ' style="color:var(--miss,#b42318)"' : '') + '>' + (a.st === 'skipped' ? 'skipped: colleague stage' : a.st === 'staging' ? 'Staging: ' + KIND[a.kind] + ' not sent' : (a.kind === 'followup' ? 'Follow-up' : 'Reply') + ' asked ✓') + '</span>'
            : !EMAIL_RE.test(c.email || '') ? '<span class="fx-note">no email on file</span>'
            : !c.write ? '<span class="fx-note" data-nowrite="1">nothing to write: ' + esc(c.write_why) + '</span>'
            : c.colleague ? '<span class="fx-note" data-nowrite="colleague">colleague stage: your colleague handles her</span>'
            : '<button type="button" class="fx-wr" data-a="write" data-kind="' + c.write + '"' + (room() && !sending ? '' : ' disabled title="' + MAX_OUT + ' drafts are in progress: more can be asked when they finish"') + '>' + (c.write === 'followup' ? 'Write follow-up' : 'Write reply') + '</button>')(asked(c))) +
          (cardOf[c.id] ? '<button type="button" data-a="card" data-card="' + esc(cardOf[c.id]) + '">Open card</button>' : '') +
          (/^https:\/\/app\.getsaral\.com\/dashboard\/inbox\?threadId=/.test(c.thread || '') ? '<a href="' + esc(c.thread) + '" target="_blank" rel="noopener">Saral thread</a>'
            : /^https:\/\/app\.getsaral\.com\/dashboard\/profile\//.test(c.profile) ? '<a href="' + esc(c.profile) + '" target="_blank" rel="noopener">Saral profile</a>' : '') + '</span></div>').join('')
          : '<div class="fx-row"><span class="fx-note">No creator matches all the steps.</span></div>') + '</div>';
      } else h += '<p class="fx-note">Add a step and tick an option to see the creators.</p>';
      h += '</div></div>';
    }
    box.innerHTML = h;
    applyCards();
  }

  box.addEventListener('click', ev => {
    const b = ev.target.closest('[data-a]'); if (!b || !box.contains(b)) return;
    const a = b.dataset.a, lvEl = b.closest('.fx-level'), i = lvEl ? +lvEl.dataset.i : -1;
    if (a === 'only') { state.only = b.checked; save(); render(); return; }
    if (a === 'toggle') state.open = !state.open;
    else if (a === 'clearall') { state.levels = []; state.only = false; }
    else if (a === 'add') { state.levels.push({ k: b.dataset.k, sel: [] }); }
    else if (a === 'remove' && i >= 0) state.levels.splice(i, 1);
    else if (a === 'clear' && i >= 0) state.levels[i].sel = [];
    else if (a === 'opt' && i >= 0) { const s = state.levels[i].sel, v = b.dataset.v, at = s.indexOf(v); if (at >= 0) s.splice(at, 1); else s.push(v); }
    else if (a === 'reload') { load(); return; }
    else if (a === 'write') { const row = b.closest('.fx-row'), c = row && data.creators.find(x => x.id === row.dataset.id); if (c) { b.disabled = true; writeDrafts([c]); } return; }
    else if (a === 'bulk') { ask = true; render(); return; }
    else if (a === 'bulkno') { ask = false; render(); return; }
    else if (a === 'bulkyes') { b.disabled = true; writeDrafts(pickBatch(upTo(state.levels.length).filter(c => canWrite(c) && !c.colleague))); return; }
    else if (a === 'closewould') { last = null; render(); return; }
    else if (a === 'clearmine') { mine = {}; last = null; ask = false; render(); return; }
    else if (a === 'copy') {
      const txt = upTo(state.levels.length).map(c => [c.id, c.name, c.email, DLABEL[c.draft] + (c.draft_note ? ' (' + c.draft_note + ')' : ''), facts(c) + (c.story_pending ? ' · story pending review' : '') + (c.colleague ? ' · colleague stage: ' + c.stage : '')].join('\t')).join('\n');
      const done = t => { b.textContent = t; setTimeout(() => { b.textContent = 'Copy list'; }, 1800); };
      try { navigator.clipboard.writeText(txt).then(() => done('Copied ✓'), () => done('Copy failed')); } catch (e) { done('Copy failed'); }
      return;
    }
    else if (a === 'card') { const c = document.getElementById(b.dataset.card); if (c) { c.classList.remove('la-fx-hide'); if (window.__laJumpCard) window.__laJumpCard(c); else c.scrollIntoView({ block: 'start' }); } return; }
    else return;
    ask = false;                       // the list changed: the "all shown" question no longer fits
    save(); render();
  });

  function load() {
    err = ''; if (!data) render();
    return fetch('/api/filters', { cache: 'no-store' }).then(r => r.json()).then(d => {
      if (!d || d.error || !Array.isArray(d.creators) || !Array.isArray(d.dims)) throw new Error((d && d.error) || 'bad answer');
      data = d; byEmail = {};
      d.creators.forEach(c => { if (c.email && !byEmail[c.email]) byEmail[c.email] = c.id; });
      d.creators.forEach(c => { const m = mine[c.id]; if (m && m.st === 'asked' && (c.asked || c.draft === 'ready' || Date.now() - m.t > 180000)) delete mine[c.id]; });   // the server's queue decides after 3 min
      tidy(); save(); render();
    }).catch(e => { if (!data) { err = 'Creator list not loaded (' + String(e.message || e).slice(0, 80) + ').'; } render(); });
  }
  // Round 1 (27 Nov): the Today panel sets a whole filter in one click (levels = [{k, sel}], only = show only their cards)
  function set(levels, only) {
    state.levels = (levels || []).filter(l => l && typeof l.k === 'string').map(l => ({ k: l.k, sel: (l.sel || []).map(String) }));
    state.open = true; state.only = false; ask = false; last = null;     // QA 27 Nov: Today clicks never hide cards
    if (data) tidy(); save(); render();
    box.scrollIntoView({ block: 'start' });
  }
  window.__laFilters = { load, set, state: () => state, result: () => (data ? upTo(state.levels.length).map(c => c.id) : []) };
  load();
})();
