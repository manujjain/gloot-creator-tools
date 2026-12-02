// Gigi Reply Queue - LOCAL APP layer (the user 15 Nov 2026). Loaded after the page's own scripts.
// Routine buttons go to the local server (instant); writing work is queued for Claude.
// Cards never move by themselves: updates apply in place; "Re-sort" reloads on request.
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  let API_MS = 45000;                                   // Sent / queue / undo normally answer in a second or two
  window.__laSetApiTimeout = ms => { API_MS = ms; };
  const SLOW_OK = /^\/api\/(refresh|check_one|check_posted)$/;   // these read Saral or the sheet: they may take minutes
  async function api(path, body) {
    const ctl = new AbortController(); let timedOut = false;
    const timer = SLOW_OK.test(path) ? null : setTimeout(() => { timedOut = true; ctl.abort(); }, API_MS);
    try {
      const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}), signal: ctl.signal });
      return await r.json();
    } catch (e) {
      if (timedOut) return { ok: false, error: 'No answer from the app after ' + Math.round(API_MS / 1000) + ' s. It may still finish: if you click again and it was already saved, the button will say "Already logged".' };
      if (window.__laServerDown) window.__laServerDown();
      return { ok: false, error: 'App not reachable: the local app is not running, so nothing was saved. Click again once it is back.' };
    } finally { clearTimeout(timer); }
  }
  // ---- top bar: local badge, change counter, re-sort ----
  const bar = document.createElement('div');
  bar.id = 'localbar';
  bar.innerHTML = '<b>Local app</b> <span class="lb-msg">Buttons log instantly here. Writing work is queued for Claude.</span>' +
    '<span class="lb-chg" hidden></span><button type="button" class="lb-resort" hidden>Re-sort</button>';
  document.body.prepend(bar);
  const st = document.createElement('style');
  st.textContent = '.intro .how{display:none}' +   // help boxes removed (the user 15 Nov)
    '@media (min-width:821px){.wrap > main{grid-column:2}}' +   // keep the content column wide even when no side list is shown
    '.la-badge{display:inline-block;margin-left:6px;font-size:12px;font-weight:700;border-radius:999px;padding:2px 9px;background:#2563eb;color:#fff;cursor:pointer}' +
    '.la-badge.new{background:#16a34a}article.card.la-updated{box-shadow:0 0 0 2px #2563eb}article.card.la-new{box-shadow:0 0 0 2px #16a34a}' +
    '#localbar{position:sticky;top:0;z-index:50;display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;padding:8px 16px;background:#1f1a1c;color:#fff;font:14px system-ui,sans-serif}' +
    '#localbar .lb-chg{background:#f0b45c;color:#3a2a10;border-radius:999px;padding:2px 10px;font-weight:600}' +
    '#localbar button{font:inherit;border-radius:999px;border:1px solid #fff;background:none;color:#fff;padding:3px 12px;cursor:pointer}' +
    '.la-note{display:block;margin-top:6px;font-size:13px;font-weight:600}.la-note.ok{color:#1a7f37}.la-note.bad{color:#b42318}' +
    'article.card.la-done{opacity:.55}article.card.la-done .draftwrap{filter:grayscale(1)}' +
    '.la-upd{margin:8px 0;padding:8px 12px;border:2px solid #f0b45c;border-radius:10px;background:#fff4e5;color:#7a4100;font-size:14px}' +
    '.la-upd button{margin-left:8px;font:inherit;border-radius:999px;border:1px solid #7a4100;background:none;color:#7a4100;padding:2px 10px;cursor:pointer}' +
    // button feedback (15 Nov: show a result after every click, e.g. Replied my own way)
    'article.card button.la-busy{background:#1f1a1c!important;color:#fff!important;border-color:#1f1a1c!important;cursor:progress!important;opacity:1!important}' +
    'article.card button.la-ok{background:#1a7f37!important;color:#fff!important;border-color:#1a7f37!important;opacity:1!important}' +
    'article.card button.la-bad{background:#b42318!important;color:#fff!important;border-color:#b42318!important;opacity:1!important}' +
    'article.card form.fb button:disabled{cursor:default;opacity:.4}' +
    'article.card.la-collapsed{opacity:1;padding-top:10px;padding-bottom:10px}article.card.la-collapsed > :not(header):not(.la-line){display:none!important}' +
    '.la-line{margin:6px 0 0;font-size:14px;font-weight:600;color:#1a7f37}' +
    '.la-undo{font:inherit;font-size:13px;font-weight:600;margin-left:8px;padding:2px 12px;border-radius:999px;border:1px solid #1f1a1c;background:#fff;color:#1f1a1c;cursor:pointer}' +
    'article.card.la-vanish{opacity:0;transition:opacity .4s}article.card.la-removed{display:none!important}' +
    // QA 27 Nov: a card / panel scrolled to ("Open card", Today) lands below the sticky top bars (--la-stick = their height)
    'main article.card,#la-fx,#la-today{scroll-margin-top:calc(var(--la-stick,48px) + 12px)}';
  document.head.appendChild(st);
  const stick = () => { let h = 0; ['localbar', 'la-banner'].forEach(id => { const e = document.getElementById(id); if (e && e.offsetHeight && getComputedStyle(e).position === 'sticky') h = Math.max(h, e.offsetHeight); }); document.documentElement.style.setProperty('--la-stick', (h || 48) + 'px'); };
  window.__laStick = stick; window.addEventListener('resize', stick); setInterval(stick, 2000); setTimeout(stick, 0);
  let changed = new Set(), added = 0;
  function showBar() {
    const c = $('.lb-chg', bar), b = $('.lb-resort', bar);
    const parts = [];
    if (changed.size) parts.push(changed.size + ' card' + (changed.size > 1 ? 's' : '') + ' changed');
    if (added) parts.push(added + ' new');
    c.hidden = b.hidden = !parts.length; c.textContent = parts.join(' · ');
  }
  function reloadKeepingPlace(anchorId) {
    try { sessionStorage.setItem('la:y', String(scrollY)); if (anchorId) sessionStorage.setItem('la:a', anchorId); } catch (e) {}
    location.reload();
  }
  $('.lb-resort', bar).addEventListener('click', () => reloadKeepingPlace());
  try {
    const a = sessionStorage.getItem('la:a'), y = sessionStorage.getItem('la:y');
    sessionStorage.removeItem('la:a'); sessionStorage.removeItem('la:y');
    setTimeout(() => { if (a && document.getElementById(a)) document.getElementById(a).scrollIntoView({ block: 'center' }); else if (y) scrollTo(0, +y); }, 300);
  } catch (e) {}

  function note(card, msg, ok) {
    let n = card.querySelector('.la-note');
    if (!n) { n = document.createElement('span'); n.className = 'la-note'; (card.querySelector('form.fb .fbrow') || card).appendChild(n); }
    n.textContent = msg; n.className = 'la-note ' + (ok ? 'ok' : 'bad');
  }
  // ---- feedback ON the clicked button: "Saving…" -> "Logged ✓" / red error. While a request runs, every button of
  // the card's form is locked, so a double click can't log twice.
  const formBtns = card => $$('form.fb button', card);
  function begin(btn, card, label) {
    if (card.dataset.laBusy === '1') return false;
    card.dataset.laBusy = '1';
    clearTimeout(btn._laBack);
    if (!btn.dataset.laLabel) btn.dataset.laLabel = btn.textContent;
    btn.classList.remove('la-ok', 'la-bad'); btn.classList.add('la-busy'); btn.textContent = label;
    formBtns(card).forEach(b => { b.disabled = true; });
    btn._laSlow = setTimeout(() => { if (card.dataset.laBusy === '1') btn.textContent = 'Still working…'; }, 5000);
    return true;
  }
  // keep: 'all' = every button stays locked (card is going away), 'picks' = Sent/decision buttons stay locked
  // (already sent to Claude), '' = everything usable again and the button label comes back after a moment.
  function finish(btn, card, ok, label, keep) {
    clearTimeout(btn._laSlow); delete card.dataset.laBusy;
    btn.classList.remove('la-busy'); btn.classList.add(ok ? 'la-ok' : 'la-bad'); btn.textContent = label;
    formBtns(card).forEach(b => { b.disabled = keep === 'all' || (keep === 'picks' && !!b.closest('.picks, .rejrow')); });
    if (!keep) btn._laBack = setTimeout(() => { btn.classList.remove('la-ok', 'la-bad'); btn.textContent = btn.dataset.laLabel; }, ok ? 2500 : 6000);
  }
  // logged + archived: one-line confirmation for a few seconds, then the card disappears (the user 15 Nov)
  // Undo a log made by mistake (the user 16 Nov): the server reopens the card and puts her creators.csv row back
  async function undoLog(cardId, who, show) {
    show('Undoing…', true);
    const res = await api('/api/unsent', { id: cardId, who: who || '' });
    if (res.ok) { show('Undone · the card is open again. Reloading…', true); setTimeout(() => reloadKeepingPlace(cardId), 700); }
    else show('Not undone: ' + (res.error || res.msg || 'no answer from the local server'), false);
    return !!res.ok;
  }
  window.__laUndoLog = undoLog;
  // the user 27 Nov: collapse the card THE MOMENT Sent / Already replied / No reply needed / Reject is clicked;
  // if the save fails it opens again with the error (nothing is lost)
  function quickCollapse(card, text) {
    let l = card.querySelector(':scope > .la-line');
    if (!l) { l = document.createElement('p'); l.className = 'la-line'; card.appendChild(l); }
    l.textContent = '… ' + text; l.style.color = '';
    card.classList.add('la-collapsed');
  }
  function quickReopen(card) {
    card.classList.remove('la-collapsed');
    const l = card.querySelector(':scope > .la-line'); if (l) l.remove();
  }
  window.__laQuick = { collapse: quickCollapse, reopen: quickReopen };
  function archiveAway(card, line, canUndo) {
    card.dataset.laDone = '1'; card.classList.add('la-done');
    const already = card.classList.contains('la-collapsed');
    setTimeout(() => {
      let l = card.querySelector(':scope > .la-line');
      if (!l) { l = document.createElement('p'); l.className = 'la-line'; card.appendChild(l); }
      l.textContent = '✓ ' + line;
      card.classList.add('la-collapsed');
      let gone = setTimeout(vanish, canUndo ? 8000 : 4000);
      function vanish() {
        card.classList.add('la-vanish');
        setTimeout(() => {
          card.classList.add('la-removed');
          $$('nav a[href="#' + card.id + '"]').forEach(a => { a.hidden = true; });
        }, 450);
      }
      if (canUndo) {
        const u = document.createElement('button'); u.type = 'button'; u.className = 'la-undo'; u.textContent = 'Undo';
        u.title = 'Logged by mistake? Reopens the card and puts her record back';
        l.append(' '); l.appendChild(u);
        u.addEventListener('click', async ev => {
          ev.preventDefault(); ev.stopPropagation(); clearTimeout(gone); u.disabled = true;
          const f = card.querySelector('form.fb');
          const ok = await undoLog(card.id, f ? f.dataset.who : '', (t, good) => { l.textContent = t; l.style.color = good ? '' : '#b42318'; });
          if (!ok) gone = setTimeout(vanish, 8000);
        });
      }
      if (window.__laLoggedRefresh) setTimeout(window.__laLoggedRefresh, 300);
    }, already ? 0 : 900);
  }
  window.__laBtn = { begin, finish };
  window.__laArchiveAway = archiveAway;
  const busy = card => card.contains(document.activeElement) || $$('textarea', card).some(t => t.value.trim());
  function boxText(card, ver) {
    const bx = card.querySelector('.draftwrap[data-box="' + ver + '"]') || card.querySelector('.draftwrap');
    const cp = bx && bx.querySelector('.copy');
    return cp ? (cp.dataset.src || '') : '';
  }

  // ---- intercept the page's buttons (capture phase: runs before the page's own comment handlers) ----
  document.addEventListener('click', async ev => {
    const t = ev.target.closest('button');
    if (!t) return;
    const card = t.closest('article.card');
    // stale-draft guard on Copy
    if (t.classList.contains('copy') && card && !window.__gsFillCapture && (card.querySelector('.stamp.chg') || card.dataset.laStale === '1')) {   // Fill asks its own question
      if (!confirm('She has new activity after this draft was written. Copy it anyway?')) { ev.preventDefault(); ev.stopImmediatePropagation(); }
      return;
    }
    // Sent / Replied / decisions on cards
    if (t.classList.contains('pick') && !t.classList.contains('la-noreply') && card && t.closest('form.fb')) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      const label = t.dataset.t || '', who = t.closest('form.fb').dataset.who || '';
      const extra = (t.closest('form.fb').querySelector('textarea') || {}).value || '';
      let res;
      const m = label.match(/^Sent ([ABCD])\b/);
      const isSent = !!m || label.startsWith('Sent as is'), isOwn = !isSent && /^Already replied|own way/i.test(label);
      if (!begin(t, card, isSent || isOwn ? 'Saving…' : 'Sending…')) return;
      if (isSent || isOwn) quickCollapse(card, isSent ? 'Saving "' + label + '"…' : 'Saving "Already replied"…');
      if (isSent) {
        const ver = m ? m[1] : 'A';
        let pick; try { pick = card.dataset.poPick ? JSON.parse(card.dataset.poPick) : undefined; } catch (e) {}   // personal line / invite picks (learning data)
        res = await api('/api/sent', { id: card.id, ver, text: boxText(card, ver), who, label, pick });
      } else if (isOwn) {
        res = await api('/api/sent', { id: card.id, ver: 'own', text: extra.trim(), who, label });
      } else {
        res = await api('/api/queue', { action: 'decision', id: card.id, who, text: label + (extra.trim() ? ' — ' + extra.trim() : '') });
      }
      const msg = res.msg || '', err = res.error || res.msg || 'no answer from the local server';
      if (!res.ok && (isSent || isOwn) && /not found \(already (logged|archived)\?\)/i.test(err)) {
        // the server has no OPEN card with this id any more: it was logged / archived earlier (e.g. by Claude). Not a failure.
        finish(t, card, true, 'Already logged ✓', 'all');
        note(card, 'Already logged earlier. Nothing was changed.', true);
        archiveAway(card, 'Already logged earlier (this card was archived before your click). Nothing was changed.');
      } else if (!res.ok) {
        quickReopen(card);
        finish(t, card, false, (isSent || isOwn ? 'Not logged' : 'Not sent') + ' · try again', '');
        note(card, (isSent || isOwn ? 'Not logged: ' : 'Not sent: ') + err, false);
      } else if (/queued/i.test(msg)) {                      // a decision for Claude: the card stays until he acts
        finish(t, card, true, 'Sent to Claude ✓', 'picks');
        note(card, msg, true);
      } else {                                               // logged + archived by the server
        finish(t, card, true, 'Logged ✓', 'all');
        note(card, msg, true);
        archiveAway(card, msg, true);
      }
      return;
    }
    // Reject (second click of the armed button)
    if (t.classList.contains('reject') && card) {
      if (t.dataset.laOwn === '1' && !t.classList.contains('arm')) {     // our copy of the button: arm it like the page does
        ev.preventDefault(); ev.stopImmediatePropagation();
        t.classList.remove('la-ok', 'la-bad'); clearTimeout(t._laBack);
        t.classList.add('arm'); t.textContent = 'Click again to reject';
        t._laArm = setTimeout(() => { if (t.classList.contains('arm')) { t.classList.remove('arm'); t.textContent = 'Reject (no reply)'; } }, 4000);
        return;
      }
      if (!t.classList.contains('arm')) return;            // first click: let the page arm it
      ev.preventDefault(); ev.stopImmediatePropagation();
      if (card.dataset.laBusy === '1') return;
      // work on a copy: the page's own 4-second "disarm" timer would otherwise overwrite the feedback text
      const b = t.cloneNode(true); b.dataset.laOwn = '1'; b.classList.remove('arm'); b.dataset.laLabel = 'Reject (no reply)'; t.replaceWith(b);
      clearTimeout(t._laArm);
      const f = card.querySelector('form.fb');
      begin(b, card, 'Sending…');
      quickCollapse(card, 'Rejecting…');
      const res = await api('/api/queue', { action: 'reject', id: card.id, who: f ? f.dataset.who : '', text: (b.dataset.t || 'Rejected') });
      if (res.ok) { finish(b, card, true, 'Rejection sent ✓', 'picks'); note(card, 'Rejection queued for Claude.', true); quickCollapse(card, 'Rejected · Claude archives it'); const l = card.querySelector(':scope > .la-line'); if (l) l.textContent = '✓ Rejected · Claude archives it'; }
      else { quickReopen(card); finish(b, card, false, 'Not sent · try again', ''); note(card, 'Not sent: ' + (res.error || res.msg || 'no answer from the local server'), false); }
      return;
    }
    // tab-level stamp buttons
    if (t.classList.contains('stbtn')) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      const s = t.closest('.stbar').querySelector('.stst'), act = t.dataset.act, tab = t.closest('.stbar').dataset.tab;
      const stop = window.__laProgress(s, act === 'quick' ? 'Checking the top of the inbox' : 'Checking the whole inbox', act === 'quick' ? '~1.5 min' : '~3 min');
      const res = await api('/api/refresh', { quick: act === 'quick' });
      stop();
      s.textContent = res.ok ? res.msg.split('\n')[0] : 'Check failed: ' + (res.error || res.msg);
      if (act === 'latest' && res.ok) { await api('/api/queue', { action: 'check_latest_replies', text: tab }); s.textContent += ' · New replies queued for Claude to draft.'; }
      lightUpdate();
      return;
    }
    if (t.classList.contains('stone') && card) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      // visible on the button + the stamp line itself (15 Nov: show that the button was clicked)
      if (t.disabled) return;
      const bar = t.closest('.stamp');
      let st = bar.querySelector('.la-onest');
      if (!st) { st = document.createElement('span'); st.className = 'la-onest'; t.after(st); }
      t.disabled = true; t.textContent = 'Checking Saral…'; t.classList.add('la-busy');
      st.textContent = ' reading her thread live (30–60 s)'; st.className = 'la-onest';
      const res = await api('/api/check_one', { id: card.id, text: t.dataset.h, email: t.dataset.m });
      t.classList.remove('la-busy');
      t.textContent = res.ok ? 'Checked ✓' : 'Check this one'; t.disabled = !!res.ok;
      st.textContent = ' ' + (res.msg || res.error || 'Failed');
      st.className = 'la-onest ' + (!res.ok ? 'bad' : res.changed ? 'chg' : 'ok');
      card._laCheck = { ok: !!res.ok, msg: st.textContent, cls: st.className };      // kept when the stamp line is refreshed
      if (res.ok) setTimeout(() => lightUpdate(), 400);
      return;
    }
    if (t.id === 'refreshbtn') {
      ev.preventDefault(); ev.stopImmediatePropagation();
      $('#refreshst') && ($('#refreshst').textContent = 'Updating cards in place…');
      await lightUpdate(); $('#refreshst') && ($('#refreshst').textContent = 'Up to date.');
    }
  }, true);

  // Quick edit / Detailed (form submit)
  document.addEventListener('submit', async ev => {
    const f = ev.target.closest('form.fb');
    if (!f) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    const ta = f.querySelector('textarea'), card = f.closest('article.card');
    let text = (ta.value || '').trim();
    if (!text) { note(card, 'Type your change first.', false); ta.focus(); return; }
    const detailed = /^\[Detailed\]/.test(text);
    text = text.replace(/^\[(Quick|Detailed)\]\s*/, '');
    if (!text) { ta.value = ''; note(card, 'Type your change first.', false); ta.focus(); return; }
    const btn = (detailed && f.querySelector('button.senddet')) || f.querySelector('button.send:not(.senddet)') || f.querySelector('button.send');
    if (!begin(btn, card, 'Sending…')) return;
    // Quick edit -> background worker at once (24 Nov); Detailed -> background worker too (Round 1, 27 Nov:
    // communication agent in REVISE mode, draft_worker.py detailed); a card without a draft file still goes to the main chat
    const qsel = f.querySelector('.la-qbox');
    const res = detailed ? await api('/api/detailed_edit', { id: card.id, who: f.dataset.who || '', text })
      : await api('/api/quick_edit', { id: card.id, who: f.dataset.who || '', text, box: qsel ? (qsel.dataset.value || '') : '' });
    if (res.ok) { ta.value = ''; try { localStorage.removeItem('note:' + ta.id); } catch (e) {} }
    else ta.value = text;                                   // keep what he typed (without the [Quick]/[Detailed] tag)
    const toWorker = res.ok && (res.started || res.already);
    finish(btn, card, !!res.ok, !res.ok ? (res.need_box ? 'Pick an option' : 'Not sent · try again') : toWorker ? 'Editing ✓' : 'Sent to Claude ✓', '');
    if (!res.ok && res.need_box && qsel) { qsel.classList.add('need'); const l = qsel.querySelector('.la-ql'); if (l) l.textContent = 'Pick one:';
      const b0 = qsel.querySelector('button.la-qb'); if (b0) b0.focus(); }
    note(card, res.ok ? (toWorker ? (res.msg || 'Editing now.') + ' The card reloads with the new text when it is done.'
      : detailed ? (res.msg || 'Sent to the communication agent.') + ' The card will show "Updated draft ready".'
      : (res.msg || 'Queued for a quick edit.') + ' The card will show "Updated draft ready".')
      : 'Not sent: ' + (res.error || res.msg || 'no answer from the local server'), res.ok);
    if (toWorker && window.__laWorkerPoll) window.__laWorkerPoll();
  }, true);

  // ---- in-place updates: stamps refresh, drafts never swapped under you ----
  // compare the drafts as the SERVER wrote them: pickers on the page (starting line, personal line, dashboard link)
  // change the shown text, and that must not look like "Claude rewrote this draft"
  const asWritten = c => {
    const w = c.closest('.draftwrap');
    if (c.dataset.orig !== undefined) return c.dataset.orig;
    if (w && w.dataset.raw !== undefined) return w.dataset.raw;
    if (w && w.dataset.op !== undefined && w.dataset.pre !== undefined) return w.dataset.pre + w.dataset.op + (w.dataset.post || '');
    return c.dataset.src || '';
  };
  const drafts = el => $$('.draftwrap .copy', el).map(asWritten).join('\u0001');
  function keepCheck(card) {          // the result of "Check this one" stays visible after the stamp line is refreshed
    const k = card._laCheck; if (!k) return;
    const b = card.querySelector(':scope > header ~ .stamp .stone'); if (!b) return;
    if (k.ok) { b.textContent = 'Checked ✓'; b.disabled = true; }
    let st = b.parentNode.querySelector('.la-onest'); if (!st) { st = document.createElement('span'); b.after(st); }
    st.textContent = k.msg; st.className = k.cls;
  }
  // ---- Automatic soft reload (17 Nov): new drafts show up without a manual page refresh ----
  // When a card is new / rewritten / closed on disk, the page reloads by itself once he is idle (no focus in a box,
  // nothing typed or clicked for 5 s, no button working, no Undo showing) and puts back: tab (already in localStorage),
  // the card in view + its offset, open <details>, typed text, then shows a short note naming the changed cards.
  const AUTO_KEY = 'la:auto', IDLE_MS = 5000;
  let baseSig = null, lastAct = Date.now(), autoTimer = null;
  const autoPending = new Map();                       // card id -> {name, kind}
  const cardSig = c => { const x = c.cloneNode(true); x.querySelectorAll(':scope > .stamp, :scope > .thl').forEach(e => e.remove()); return x.outerHTML; };
  const sigs = doc => { const o = {}; $$('article.card[id]', doc).forEach(c => { if (!c.closest('#archlist')) o[c.id] = cardSig(c); }); return o; };
  const nameOf = c => { const h = c && c.querySelector('header h3'); return (h ? h.textContent : (c && c.id) || '').trim(); };
  function autoQueue(id, name, kind) {
    const old = autoPending.get(id);
    if (!old || kind === 'closed') autoPending.set(id, { name: name || id, kind: old && old.kind === 'new' && kind === 'updated' ? 'new' : kind });
    if (!autoTimer) autoTimer = setInterval(tryAuto, 1000);
  }
  ['keydown', 'pointerdown', 'input', 'paste'].forEach(ev => document.addEventListener(ev, () => { lastAct = Date.now(); }, true));
  function autoBlocked() {
    const a = document.activeElement;
    if (a && a !== document.body && a.matches('input:not([type=button]):not([type=submit]):not([type=checkbox]):not([type=radio]), textarea, select, [contenteditable=""], [contenteditable="true"]')) return 'focus';
    const quiet = Date.now() - lastAct;
    if (quiet < IDLE_MS) return 'recent';
    let sel = ''; try { sel = String(getSelection() || ''); } catch (e) {}
    if (sel && quiet < 4 * IDLE_MS) return 'selection';        // probably copying a draft
    if (document.querySelector('article.card[data-la-busy="1"], button.la-busy')) return 'working';
    if ($$('article.card.la-done').some(c => c.dataset.laDone === '1' && !c.classList.contains('la-removed'))) return 'undo';
    return '';
  }
  // 27 Nov (the user): NO automatic reload any more. A bar says what is waiting and stays until he clicks Load.
  function tryAuto() { if (!autoPending.size || down) return; loadBar(); }
  function loadBar() {
    let b = document.getElementById('la-loadbar');
    if (!b) {
      b = document.createElement('div'); b.id = 'la-loadbar'; b.setAttribute('role', 'status');
      b.style.cssText = 'position:fixed;right:16px;bottom:96px;z-index:66;display:flex;gap:10px;align-items:center;background:#1f1a1c;color:#fff;font:600 14px system-ui,sans-serif;padding:7px 8px 7px 14px;border-radius:999px;box-shadow:0 4px 14px rgba(0,0,0,.3);max-width:calc(100vw - 32px)';
      b.innerHTML = '<span></span><button type="button" style="font:inherit;border:0;background:#fff;color:#1f1a1c;border-radius:999px;padding:3px 14px;cursor:pointer">Load</button>';
      b.querySelector('button').addEventListener('click', () => { b.querySelector('button').textContent = 'Loading…'; autoReload(); });
      document.body.appendChild(b);
    }
    const items = [...autoPending.values()], n = items.length;
    const nw = items.filter(i => i.kind === 'new').length, cl = items.filter(i => i.kind === 'closed').length, up = n - nw - cl;
    const parts = [];
    if (nw) parts.push(nw + ' new draft' + (nw > 1 ? 's' : ''));
    if (up) parts.push(up + ' updated');
    if (cl) parts.push(cl + ' closed');
    b.querySelector('span').textContent = parts.join(' · ') + ' ready';
    b.title = items.map(i => i.name + (i.kind !== 'updated' ? ' (' + i.kind + ')' : '')).join(', ');
  }
  function boxKey(el) { if (el.id) return '#' + el.id; const h = el.closest('[id]'); if (!h) return ''; return h.id + ':' + $$(el.tagName, h).indexOf(el); }
  function autoReload() {
    const top = (() => { const b = document.getElementById('localbar'); return b ? b.getBoundingClientRect().bottom : 0; })();
    let anchor = null, off = 0;
    for (const c of $$('article.card[id]')) {
      if (c.closest('#archlist') || !c.offsetParent || c.classList.contains('la-removed')) continue;
      const r = c.getBoundingClientRect();
      if (r.bottom > top + 10) { anchor = c.id; off = r.top; break; }
    }
    const details = {}; $$('article.card[id] details').forEach(d => { const k = boxKey(d); if (k) details[k] = d.open; });
    const texts = {}; $$('textarea, input[type=text], input[type=search], input[type=url], input:not([type])').forEach(t => { const k = boxKey(t); if (k && t.value.trim()) texts[k] = t.value; });
    const items = [...autoPending.values()];
    try { sessionStorage.setItem(AUTO_KEY, JSON.stringify({ anchor, off, y: scrollY, details, texts, items, t: Date.now() })); } catch (e) {}
    clearInterval(autoTimer); autoTimer = null;
    location.reload();
  }
  function autoNote(items) {
    if (!items || !items.length) return;
    const lab = { updated: '', new: ' (new)', closed: ' (closed)' };
    const names = items.slice(0, 6).map(i => i.name + (lab[i.kind] || '')).join(', ') + (items.length > 6 ? ' +' + (items.length - 6) + ' more' : '');
    const n = document.createElement('div'); n.id = 'la-autonote';
    n.style.cssText = 'position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:60;background:#1f1a1c;color:#fff;font:600 14px system-ui,sans-serif;padding:8px 16px;border-radius:999px;box-shadow:0 4px 14px rgba(0,0,0,.25);pointer-events:none;transition:opacity .5s;max-width:90vw';
    n.textContent = items.length + ' card' + (items.length > 1 ? 's' : '') + ' updated: ' + names;
    document.body.appendChild(n);
    setTimeout(() => { n.style.opacity = '0'; setTimeout(() => n.remove(), 600); }, 6000);
  }
  (function restoreAuto() {
    let s = null; try { s = JSON.parse(sessionStorage.getItem(AUTO_KEY) || 'null'); sessionStorage.removeItem(AUTO_KEY); } catch (e) {}
    if (!s || Date.now() - s.t > 60000) return;
    const put = () => {
      Object.entries(s.details || {}).forEach(([k, open]) => { const d = k[0] === '#' ? document.getElementById(k.slice(1)) : (() => { const i = k.lastIndexOf(':'), h = document.getElementById(k.slice(0, i)); return h ? $$('details', h)[+k.slice(i + 1)] : null; })(); if (d && d.tagName === 'DETAILS' && d.open !== open) d.open = open; });
      Object.entries(s.texts || {}).forEach(([k, v]) => {
        let t; if (k[0] === '#') t = document.getElementById(k.slice(1)); else { const i = k.lastIndexOf(':'), h = document.getElementById(k.slice(0, i)); if (h) for (const tag of ['TEXTAREA', 'INPUT']) { const c = $$(tag, h)[+k.slice(i + 1)]; if (c && boxKey(c) === k) { t = c; break; } } }
        if (t && 'value' in t && t.value !== v) { t.value = v; t.dispatchEvent(new Event('input', { bubbles: true })); }
      });
    };
    let touched = false; const mark = () => { touched = true; };
    ['wheel', 'keydown', 'pointerdown', 'touchstart'].forEach(ev => addEventListener(ev, mark, { once: true, capture: true, passive: true }));
    const scroll = () => {
      if (touched) return;
      const a = s.anchor && document.getElementById(s.anchor);
      if (a && a.offsetParent) scrollTo(0, scrollY + a.getBoundingClientRect().top - s.off); else scrollTo(0, s.y || 0);
    };
    setTimeout(() => { put(); scroll(); autoNote(s.items); }, 350);
    setTimeout(scroll, 1200); setTimeout(scroll, 2800);       // pickers / badges settle: keep the same card at the same place
  })();
  fetch('/api/page', { cache: 'no-store' }).then(r => r.text()).then(h => { if (!baseSig) baseSig = sigs(new DOMParser().parseFromString(h, 'text/html')); }).catch(() => {});
  window.__laAuto = { pending: autoPending, blocked: autoBlocked, reload: autoReload };

  let ver0 = null, busyUpdate = false;
  async function lightUpdate() {
    if (busyUpdate) return; busyUpdate = true;
    try {
      const html = await (await fetch('/api/page', { cache: 'no-store' })).text();
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const nsig = sigs(doc), osig = baseSig; baseSig = nsig;
      const cur = new Set($$('article.card[id]').map(c => c.id));
      const newIds = $$('article.card[id]', doc).filter(c => !cur.has(c.id) && !c.closest('#archlist')).map(c => c.id);
      added = newIds.length;
      if (newIds.length && window.__laMark) window.__laMark('new', newIds);
      newIds.forEach(id => autoQueue(id, nameOf(doc.getElementById(id)), 'new'));
      $$('article.card[id]').forEach(card => {
        if (card.closest('#archlist')) return;
        const nu = doc.getElementById(card.id);
        if (!nu || nu.closest('#archlist')) {                       // no longer open
          if (card.dataset.laDone !== '1' && !card.dataset.laGone) { card.dataset.laGone = '1'; card.classList.add('la-done'); note(card, 'Archived / no longer open.', true);
            autoQueue(card.id, nameOf(card), 'closed'); }
          return;
        }
        // raw card HTML vs the last fetched page (the live DOM is changed by pickers, so it can't be compared reliably)
        const rawChanged = osig && osig[card.id] !== undefined ? osig[card.id] !== nsig[card.id] : drafts(card) !== drafts(nu);
        if (card.dataset.laDone !== '1' && rawChanged) autoQueue(card.id, nameOf(card), 'updated');
        const os = card.querySelector(':scope > header ~ .stamp'), ns = nu.querySelector(':scope > header ~ .stamp');
        if (os && ns && os.outerHTML !== ns.outerHTML) {
          os.outerHTML = ns.outerHTML;                               // stamp line: safe to swap (buttons are delegated)
          keepCheck(card);
          if (ns.classList.contains('chg')) { changed.add(card.id); card.dataset.laStale = '1'; }
        }
        const ot = card.querySelector(':scope > header ~ .thl'), nt = nu.querySelector(':scope > header ~ .thl');
        if (ot && nt && ot.outerHTML !== nt.outerHTML) ot.outerHTML = nt.outerHTML;
        if (rawChanged && drafts(card) !== drafts(nu) && !card.querySelector('.la-upd')) {   // new draft text: never swapped under you
          changed.add(card.id); card.dataset.laStale = '1';
          if (window.__laMark) window.__laMark('upd', [card.id]);
          const u = document.createElement('div'); u.className = 'la-upd';
          u.innerHTML = '<b>Updated draft ready.</b> It loads by itself when you pause' + (busy(card) ? ' (your typed text is kept)' : '') + '.<button type="button">Load it</button>';
          u.querySelector('button').addEventListener('click', () => autoReload());
          (card.querySelector(':scope > header') || card).after(u);
        }
      });
      showBar();
    } catch (e) { /* server not reachable: keep the page as it is */ }
    busyUpdate = false;
  }
  const bst = document.createElement('style');
  bst.textContent = '#la-banner{position:sticky;top:0;z-index:49;padding:8px 16px;font:600 14px system-ui,sans-serif;display:flex;gap:12px;align-items:center;flex-wrap:wrap}' +
    '#la-banner.down{background:#b42318;color:#fff}#la-banner.upd{background:#2563eb;color:#fff}#la-banner.back{background:#1a7f37;color:#fff}' +
    '#la-banner button{font:inherit;border-radius:999px;border:1px solid #fff;background:#fff;color:#1f1a1c;padding:3px 14px;cursor:pointer}';
  document.head.appendChild(bst);
  // the server's /api/version "app" = newest of app.js, filters.js, today.js -> compare with the newest of the same three (27 Nov fix)
  // computed only once the page has loaded ALL its script tags (app.js runs before filters.js/today.js are parsed) - 27 Nov fix v2
  const scriptsVer = () => { try { const vs = [...document.scripts].filter(x => /\/(app|filters|today)\.js(\?|$)/.test(x.src)).map(x => parseFloat(new URL(x.src).searchParams.get('v'))).filter(v => !isNaN(v)); return vs.length ? String(Math.max(...vs)) : null; } catch (e) { return null; } };
  let myApp = null;
  let fails = 0, down = false, updShown = false;
  function banner(kind, text, btnText, onBtn) {
    let b = document.getElementById('la-banner');
    if (!kind) { if (b) b.remove(); return; }
    if (!b) { b = document.createElement('div'); b.id = 'la-banner'; bar.after(b); }
    b.className = kind; b.textContent = text;
    if (btnText) { const x = document.createElement('button'); x.type = 'button'; x.textContent = btnText; x.addEventListener('click', onBtn); b.appendChild(x); }
  }
  function showDown() {
    if (down) return; down = true;
    banner('down', 'App not reachable: the local app is not running. Nothing you click is saved until it is back (it restarts when a Claude chat opens in this project).');
  }
  window.__laServerDown = () => { fails = Math.max(fails, 2); showDown(); setTimeout(poll, 3000); };
  function showUpdated() {
    if (updShown || down) return; updShown = true;
    banner('upd', 'App updated: this page is running the older version.', 'Reload', () => reloadKeepingPlace());
  }
  async function poll() {
    let d;
    try { d = await (await fetch('/api/version', { cache: 'no-store' })).json(); }
    catch (e) { fails++; if (fails >= 2) showDown(); return; }
    fails = 0;
    if (down) { down = false; updShown = false; banner('back', 'The app is back. You can carry on.'); setTimeout(() => { const b = document.getElementById('la-banner'); if (b && b.className === 'back') b.remove(); }, 6000); }
    if (d.app != null && document.readyState !== 'loading') { if (myApp === null) myApp = scriptsVer() || String(d.app); if (String(d.app) !== String(myApp)) showUpdated(); }
    const v = d.v;
    if (ver0 === null) ver0 = v; else if (v !== ver0) { ver0 = v; await lightUpdate(); }
  }
  window.__laPoll = poll;
  // a check rebuilt the labels on the server (order line, posted counts): the open page shows them after a reload
  window.__laReloadNotice = text => { if (!down) { updShown = true; banner('upd', text, 'Reload', () => reloadKeepingPlace()); } };
  poll(); setInterval(() => poll(), 5000);
  window.__laLightUpdate = lightUpdate;
})();

// ---- One check panel at the top right (replaces the per-tab buttons; the user 15 Nov) ----
(function () {
  const intro = document.querySelector('.intro'); if (!intro) return;
  const st = document.createElement('style');
  st.textContent = '.intro{position:relative}.stbar{display:none!important}.refresh{display:none!important}' +
    '#la-check{border:1px solid var(--line,#ddd);border-radius:14px;padding:12px 14px;background:var(--card,#fff);display:flex;flex-direction:column;gap:8px;max-width:340px;margin-top:12px}' +
    '@media (min-width:1000px){.intro{padding-right:370px;min-height:150px}#la-check{position:absolute;top:0;right:0;margin-top:0;width:350px}}' +
    '#la-check .hd{display:flex;align-items:center;gap:8px;flex-wrap:wrap}#la-check .hd select{flex:1;min-width:0}#la-check .msg:empty{display:none}' +
    '#la-check b{font-size:14px}#la-check select{font:inherit;padding:5px 8px;border-radius:8px;border:1px solid var(--line,#ccc);background:none;color:inherit}' +
    '#la-check .row{display:flex;gap:6px;flex-wrap:wrap}#la-check .row button{font:inherit;font-size:13px;border-radius:999px;border:1px solid var(--line,#ccc);background:#f3f1f2;color:#1f1a1c;padding:5px 12px;cursor:pointer}' +
    '#la-check .row button.main{background:#1f1a1c;color:#fff;border-color:#1f1a1c}#la-check .msg{font-size:13px;min-height:1em}' +
    '@media (prefers-color-scheme: dark){#la-check .row button{background:#2a2628;color:#eee}#la-check .row button.main{background:#eee;color:#111}}';
  document.head.appendChild(st);
  const p = document.createElement('div'); p.id = 'la-check';
  p.innerHTML = '<div class="hd"><b>Check Saral</b><select aria-label="Tab"></select></div>' +
    '<div class="row"><button type="button" data-a="quick" title="Newest messages only (about 1.5 minutes)">Quick check</button><button type="button" class="main" data-a="refresh" title="Whole inbox (about 3 minutes)">Refresh</button><button type="button" data-a="latest" title="For creators who wrote and have NO card yet: checks the inbox, then the background worker drafts their replies (existing cards are not touched)">Draft new replies</button><button type="button" data-a="posted" title="Every Onboarded creator vs the story/post sheet (local copy; re-read only if the sheet changed). Posted -> moves to Posted (no invite draft: generate codes + the Saral campaign send the invite); follow-ups due -> background worker">Check posted</button></div>' +
    '<span class="msg" role="status"></span>';
  intro.appendChild(p);
  const sel = p.querySelector('select'), msg = p.querySelector('.msg');
  const allOpt = document.createElement('option'); allOpt.value = 'all'; allOpt.textContent = 'All tabs'; sel.appendChild(allOpt);
  document.querySelectorAll('.ptabs button[data-t]').forEach(b => {
    const o = document.createElement('option'); o.value = b.dataset.t; o.textContent = b.textContent.replace(/\s*\(\d+\)\s*$/, ''); sel.appendChild(o);
  });
  const syncSel = () => { const a = document.querySelector('.ptabs button[aria-selected=true]'); if (a) sel.value = a.dataset.t; };
  syncSel(); document.querySelectorAll('.ptabs button').forEach(b => b.addEventListener('click', () => setTimeout(syncSel, 0)));
  async function post(path, body) {
    try { return await (await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json(); }
    catch (e) { return { ok: false, error: 'Local server not reachable.' }; }
  }
  // readable names for queued request actions (anything not listed: underscores -> spaces)
  window.__laActName = a => ({ draft_no_card: 'Draft replies (no card yet)', draft_for_email: 'Draft a reply (email)' })[a] || String(a || '').replace(/_/g, ' ');
  // 'Draft a reply' box (24 Nov): type creator email(s) -> the server starts the background draft worker at once
  // (draft_worker.py); if it can't start, the request is queued for Claude as before
  const dr = document.createElement('div'); dr.className = 'la-draft';
  dr.innerHTML = '<b>Draft a reply</b><div class="dr"><input type="text" placeholder="creator email" aria-label="Creator email (several: comma, space or new line)" autocomplete="off" spellcheck="false"><button type="button" class="wr">Write reply</button></div>' +
    '<textarea class="dnote" rows="2" aria-label="Notes for this reply (optional)" spellcheck="true" ' +
    'placeholder="Notes for this reply (optional): your answers or instructions for Claude to use in the draft, e.g. her code was fixed · we\'ll send gummies after 5 sales"></textarea>' +
    '<span class="dmsg" role="status"></span>';
  p.appendChild(dr);
  const st3 = document.createElement('style');
  st3.textContent = '#la-check .la-draft{border-top:1px solid var(--line,#eee);padding-top:8px;display:flex;flex-direction:column;gap:5px}#la-check .la-draft b{font-size:13px}' +
    '#la-check .la-draft .dr{display:flex;gap:6px}#la-check .la-draft input{flex:1;min-width:0;font:inherit;font-size:13px;padding:5px 9px;border-radius:8px;border:1px solid var(--line,#ccc);background:none;color:inherit}' +
    '#la-check .la-draft .wr{font:inherit;font-size:13px;border-radius:999px;border:1px solid #1f1a1c;background:#1f1a1c;color:#fff;padding:5px 12px;cursor:pointer;white-space:nowrap}#la-check .la-draft .wr:disabled{opacity:.5;cursor:default}' +
    '#la-check .la-draft .dnote{font:inherit;font-size:13px;padding:5px 9px;border-radius:8px;border:1px solid var(--line,#ccc);background:none;color:inherit;resize:vertical;min-height:38px}' +
    '#la-check .la-draft .dmsg{font-size:12.5px}#la-check .la-draft .dmsg:empty{display:none}#la-check .la-draft .dmsg.err{color:#b91c1c}' +
    '@media (prefers-color-scheme: dark){#la-check .la-draft .wr{background:#eee;color:#111;border-color:#eee}#la-check .la-draft .dmsg.err{color:#fca5a5}}';
  document.head.appendChild(st3);
  const dIn = dr.querySelector('input'), dNote = dr.querySelector('.dnote'), dBtn = dr.querySelector('.wr'), dMsg = dr.querySelector('.dmsg');
  const EM = /^[^@\s,;<>"']+@[^@\s,;<>"']+\.[a-z]{2,}$/;
  // 27 Nov: the box is never locked while a request is starting. Each click / Enter takes what is typed, empties the box
  // at once and sends it; a second email typed meanwhile goes out as its own request (it used to be dropped).
  let dBusy = 0;
  async function writeReply() {
    const list = [...new Set(dIn.value.split(/[\s,;]+/).map(x => x.trim().replace(/^<|>$/g, '').toLowerCase()).filter(Boolean))];
    const bad = list.filter(x => !EM.test(x));
    dMsg.classList.remove('err');
    if (!list.length) { dMsg.textContent = 'Type a creator email first.'; dMsg.classList.add('err'); return; }
    if (bad.length) { dMsg.textContent = 'Not an email: ' + bad.join(', '); dMsg.classList.add('err'); return; }
    const note = dNote.value.trim();               // the user 25 Nov: notes for the draft (empty = no --note, as before)
    dIn.value = ''; dNote.value = ''; dBusy++;
    dMsg.textContent = 'Starting ' + list.join(', ') + '…' + (dBusy > 1 ? ' (' + dBusy + ' requests going)' : '');
    const r = await post('/api/draft_for_email', note ? { emails: list, note } : { emails: list });
    dBusy--;
    dMsg.classList.remove('err');
    dMsg.textContent = (r.ok ? r.msg : list.join(', ') + ': ' + (r.error || r.msg || 'Could not queue.')) + (dBusy ? ' · ' + dBusy + ' more starting…' : '');
    const took = r.ok && ((r.started && r.started.length) || r.fallback);
    if (!r.ok && !dIn.value.trim()) dIn.value = list.join(', ');            // not sent: his emails come back (unless he typed new ones)
    if (note && !took && !dNote.value.trim()) dNote.value = note;           // notes kept when nothing new started, as before
    if (r.ok) { if (window.__laLoadLog) window.__laLoadLog(); if (window.__laWorkerPoll) window.__laWorkerPoll(); } else dMsg.classList.add('err');
    if (r.fallback) dMsg.classList.add('err');             // worker could not start: said in red, queued for Claude instead
  }
  dBtn.addEventListener('click', writeReply);
  dIn.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); writeReply(); } });
  dNote.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); writeReply(); } });
  // last check + Claude working + log (kept on the server, survives reloads)
  const lst = document.createElement('div'); lst.className = 'la-last';
  lst.innerHTML = '<span class="lc"></span><span class="cw"></span><button type="button" class="lg">Log</button><div class="log" hidden></div>';
  p.appendChild(lst);
  const st2 = document.createElement('style');
  st2.textContent = '#la-check .la-last{font-size:12.5px;display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;color:#555}' +
    '#la-check .la-last .cw{font-weight:700;color:#7c3aed}#la-check .la-last .lg{font:inherit;font-size:12px;border:1px solid #ccc;border-radius:999px;background:none;padding:1px 9px;cursor:pointer;margin-left:auto}' +
    '#la-check .la-last .log{flex-basis:100%;max-height:220px;overflow:auto;border-top:1px solid #eee;margin-top:4px;padding-top:4px}' +
    '#la-check .la-last .log div{padding:2px 0;border-bottom:1px dotted #eee}';
  document.head.appendChild(st2);
  const ft = s => { const d = new Date(s); return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST'; };
  const line = e => {
    if (e.kind === 'Claude finished') return 'Claude finished · ' + ft(e.at) + ' · ' + (e.text || '');
    let s = 'Last check: ' + e.kind + ' · ' + ft(e.at) + (e.stage ? ' · Stage: ' + e.stage : '');
    if (e.kind === 'Check posted') s += ' · ' + e.changed + ' posted, moved to Posted' + (e.sent_to_claude ? ' · ' + e.sent_to_claude + ' invites to Claude' : '');
    else if (e.threads != null) {
      s += e.kind === 'Quick check' ? ' · newest ' + e.threads + ' conversations' : ' · all ' + e.threads + ' conversations';
      s += ' · ' + e.cards_checked + ' of your cards checked: ' + e.current + ' current, ' + e.changed + ' changed';
    } else if (e.current != null) s += ' · ' + e.changed + ' changed';
    if (e.followups_due) s += ' · ' + e.followups_due + ' follow-ups due';
    if (e.no_card) s += ' · ' + e.no_card + ' wrote with no draft';
    if (e.ok === false) s += ' · FAILED';
    return s;
  };
  window.__laLogLine = line;
  async function loadLog() {
    let d; try { d = await (await fetch('/api/checklog', { cache: 'no-store' })).json(); } catch (e) { return; }
    d.log = d.log.filter(e => e.kind !== 'Claude finished');      // the log shows checks only
    const lastCheck = d.log[0];
    lst.querySelector('.lc').textContent = lastCheck ? line(lastCheck) : 'No check yet';
    const n = d.pending.reduce((a, r) => a + (r.n || 1), 0);
    const cw = lst.querySelector('.cw');
    cw.textContent = n ? '· Claude working: ' + n + ' left' : '';
    cw.title = d.pending.map(r => window.__laActName(r.action) + (r.who ? ' · ' + r.who : '')).join('\n');
    if (window.__laTopLog) window.__laTopLog(d.log);
  }
  // the panel floats on the right: keep the header tall enough so it never covers the stage tabs
  const fitPanel = () => { const intro = p.closest('.intro'); if (intro) intro.style.minHeight = getComputedStyle(p).position === 'absolute' ? (p.offsetHeight + 16) + 'px' : ''; };
  try { new ResizeObserver(fitPanel).observe(p); } catch (e) {}
  window.addEventListener('resize', fitPanel); fitPanel();
  lst.querySelector('.lg').remove(); lst.querySelector('.log').remove();     // the log lives in the top bar now
  loadLog(); setInterval(loadLog, 15000);
  window.__laLoadLog = loadLog;
  p.querySelectorAll('.row button').forEach(b => b.addEventListener('click', () => setTimeout(() => window.__laLoadLog && window.__laLoadLog(), 25000)));
  p.querySelectorAll('.row button').forEach(b => b.addEventListener('click', async () => {
    const a = b.dataset.a, tab = sel.value, tabName = sel.options[sel.selectedIndex].textContent;
    p.querySelectorAll('.row button').forEach(x => x.disabled = true);
    const stop = window.__laProgress(msg, a === 'quick' ? 'Checking the newest messages' : a === 'posted' ? 'Checking onboarded creators against the sheet' : 'Checking the whole inbox', a === 'quick' ? '~1.5 min' : a === 'posted' ? '' : '~3 min');
    const r = a === 'posted' ? await post('/api/check_posted', {}) : await post('/api/refresh', { quick: a === 'quick', stage: tabName, stage_id: tab, label: a === 'quick' ? 'Quick check' : a === 'latest' ? 'Draft new replies' : 'Refresh' });
    stop();
    let t = r.ok ? (r.msg || '').split('\n')[0] : 'Check failed: ' + (r.error || r.msg);
    // 'Draft new replies' is queued by the server for the chosen stage, in click order
    msg.textContent = t;
    if (a === 'posted' && r.ok && window.__laReloadNotice) window.__laReloadNotice('Check posted is done: the order and posted labels were updated. Reload to see them.');
    if (window.__laLightUpdate) await window.__laLightUpdate();
    p.querySelectorAll('.row button').forEach(x => x.disabled = false);
  }));
})();

// ---- "still working" progress for the long inbox checks (the user 27 Nov) ----
// el.textContent = "<what>… still working, 1 min 20 s (usually ~3 min)" every second until the returned stop() is called.
window.__laProgress = function (el, what, usual) {
  const t0 = Date.now();
  const show = () => { const s = Math.round((Date.now() - t0) / 1000); el.textContent = what + (s < 5 ? '…' : '… still working, ' + (s >= 60 ? Math.floor(s / 60) + ' min ' : '') + (s % 60) + ' s') + (usual ? ' (usually ' + usual + ')' : ''); };
  show(); const iv = setInterval(show, 1000);
  return () => clearInterval(iv);
};

// ---- Saral thread + Instagram links as light pill buttons beside the name (the user 15 Nov) ----
(function () {
  const MAIL = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2" d="M3 6h18v12H3z"/><path fill="none" stroke="currentColor" stroke-width="2" d="M3 7l9 6 9-6"/></svg>';
  const IG = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="17.5" cy="6.5" r="1.3" fill="currentColor"/></svg>';
  const st = document.createElement('style');
  st.textContent = '.la-links{display:inline-flex;gap:6px;flex-wrap:wrap;align-items:center;margin-left:auto}' +
    '.la-pill{display:inline-flex;align-items:center;gap:5px;padding:4px 11px;border-radius:999px;font-size:13px;font-weight:600;text-decoration:none!important;border:1px solid transparent;line-height:1.2}' +
    '.la-pill.saral{background:#eef2ff;color:#3730a3;border-color:#c7d2fe}.la-pill.ig{background:#fdf0f7;color:#9d174d;border-color:#f9c9df}' +
    '.la-pill:hover{filter:brightness(.95)}article.card > header{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px}' +
    '@media (prefers-color-scheme: dark){.la-pill.saral{background:#262a4a;color:#c7d2fe;border-color:#3b4170}.la-pill.ig{background:#3a1f2c;color:#f9c9df;border-color:#5c2c43}}';
  document.head.appendChild(st);
  document.querySelectorAll('article.card').forEach(card => {
    const head = card.querySelector(':scope > header');
    if (!head || head.querySelector('.la-links')) return;
    const anchors = [...card.querySelectorAll('a')].filter(a => /Open thread in Saral|^Instagram/.test(a.textContent.trim()));
    if (!anchors.length) return;
    const box = document.createElement('span'); box.className = 'la-links';
    const seen = new Set();
    anchors.forEach(a => {
      const isIg = /instagram\.com/.test(a.href);
      const key = (isIg ? 'ig' : 'saral') + a.href;
      if (!seen.has(key)) {
        seen.add(key);
        const p = document.createElement('a'); p.href = a.href; p.target = '_blank'; p.rel = 'noopener';
        p.className = 'la-pill ' + (isIg ? 'ig' : 'saral');
        p.innerHTML = (isIg ? IG : MAIL) + '<span>' + (isIg ? 'Instagram' : 'Saral thread') + '</span>';
        p.title = isIg ? 'Open her Instagram' : 'Open this thread in Saral';
        box.appendChild(p);
      }
      // hide the old text link and the " · " beside it
      const nx = a.nextSibling, pv = a.previousSibling;
      if (nx && nx.nodeType === 3 && nx.textContent.trim() === '·') nx.textContent = '';
      else if (pv && pv.nodeType === 3 && pv.textContent.trim() === '·') pv.textContent = '';
      a.style.display = 'none';
    });
    const tags = head.querySelector('.tags'), h3 = head.querySelector('h3');   // right side of the header (kept on the right)
    if (tags) tags.after(box); else if (h3) h3.after(box); else head.appendChild(box);
    card.querySelectorAll('.links').forEach(l => { if (![...l.childNodes].some(n => (n.nodeType === 1 && n.style.display !== 'none') || (n.nodeType === 3 && n.textContent.trim()))) l.style.display = 'none'; });
  });
  // Clean header (the user 15 Nov): name + status chips, buttons on the right. Handle + draft ID move into the name's tooltip.
  const st2 = document.createElement('style');
  st2.textContent = 'article.card > header > .num, article.card > header > .did{display:none}' +
    '.la-prof{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:50%;background:#ecfdf3;color:#05603a;border:1px solid #abefc6}' +
    '.la-prof:hover{filter:brightness(.95)}@media (prefers-color-scheme: dark){.la-prof{background:#123124;color:#abefc6;border-color:#1f5a3f}}';
  document.head.appendChild(st2);
  document.querySelectorAll('article.card > header').forEach(head => {
    const h3 = head.querySelector('h3'), num = head.querySelector('.num'), did = head.querySelector('.did');
    if (h3) h3.title = [num && num.textContent, did && did.textContent].filter(Boolean).join(' · ');
  });
  // Saral profile: small circle with a profile icon (link read-only from card data / orders sheet)
  const PERSON = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><circle cx="12" cy="8" r="4" fill="none" stroke="currentColor" stroke-width="2"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" fill="none" stroke="currentColor" stroke-width="2"/></svg>';
  fetch('/api/profiles', { cache: 'no-store' }).then(r => r.json()).then(map => {
    Object.entries(map).forEach(([id, url]) => {
      const card = document.getElementById(id); if (!card) return;
      const head = card.querySelector(':scope > header'); if (!head || head.querySelector('.la-prof')) return;
      let box = head.querySelector('.la-links');
      if (!box) { box = document.createElement('span'); box.className = 'la-links'; head.appendChild(box); }
      const a = document.createElement('a'); a.className = 'la-prof'; a.href = url; a.target = '_blank'; a.rel = 'noopener';
      a.title = 'Open her Saral profile'; a.setAttribute('aria-label', 'Saral profile'); a.innerHTML = PERSON;
      box.appendChild(a);
      card.querySelectorAll('a').forEach(o => { if (/^Saral profile/.test(o.textContent.trim()) && !o.classList.contains('la-prof')) o.style.display = 'none'; });
    });
  }).catch(() => {});
})();

// ---- Reply queue cards go into their real stage tab, with a timestamp line (the user 15 Nov) ----
(function () {
  const TARGET = { 'reached out': 'conv', 'in conversation': 'conv', 'onboarded': 'recent', 'posted': 'recent', 'invited': 'recent', 'active affiliate': 'recent' };
  const fmt = s => { if (!s) return ''; const d = new Date(s); return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST'; };
  window.__laQueuePlaced = fetch('/api/queue_cards', { cache: 'no-store' }).then(r => r.json()).then(map => {
    Object.entries(map).forEach(([cid, v]) => {
      const card = document.getElementById(cid); if (!card || card.closest('#archlist')) return;
      const sec = document.getElementById(TARGET[v.stage] || 'conv'); if (!sec) return;
      sec.appendChild(card);                                       // moved (not copied): its buttons keep working
      card.dataset.stage = v.stage || '';
      const head = card.querySelector(':scope > header');
      if (head && !head.querySelector('.la-stage')) {
        const c = document.createElement('span'); c.className = 'chip none la-stage';
        c.textContent = ((v.stage || '').toLowerCase() === 'invited' ? 'Invited' : v.stage ? v.stage.replace(/\b\w/g, m => m.toUpperCase()) : 'Stage unknown') + ' · Reply queue';
        (head.querySelector('.tags') || head).prepend(c);
      }
      // sub-stage from the live check, not from the card type: who wrote last in her thread
      card.dataset.lsub = !v.her_last && !v.our_last ? 'Not checked' : (v.her_last && (!v.our_last || v.her_last > v.our_last)) ? 'She wrote · reply owed' : 'You replied';
      const old = card.querySelector(':scope > .stamp'); if (old) old.remove();
      const st = document.createElement('div');
      const base = 'Her last message: ' + (fmt(v.her_last) || '?') + (v.our_last ? ' · our last email: ' + fmt(v.our_last) : '') + ' · drafted against: ' + (v.baseline || '?');
      if (v.status === 'changed') { st.className = 'stamp chg'; st.innerHTML = '<b>New activity:</b> '; st.append(v.why + ' · '); card.dataset.laStale = '1';
 }
      else if (v.status === 'current') { st.className = 'stamp ok'; st.innerHTML = '<b>Still current · checked ' + fmt(v.checked_at) + '</b> · '; }
      else { st.className = 'stamp none'; st.innerHTML = '<b>' + (v.why || 'Not checked yet') + '</b> · '; }
      st.append(base);
      (head || card).after(st);
    });
    // tab counts follow the moved cards
    document.querySelectorAll('.ptabs button[data-t="queue"], .ptabs button[data-t="conv"], .ptabs button[data-t="recent"]').forEach(b => {
      const t = b.dataset.t, sec = t === 'queue' ? null : document.getElementById(t);
      const n = t === 'queue' ? document.querySelectorAll('main > article.card[id]').length : (sec ? sec.querySelectorAll(':scope > article.card[id]').length : null);
      if (n !== null) b.textContent = b.textContent.replace(/\(\d+\)\s*$/, '(' + n + ')');
    });
  }).catch(() => {});
})();

// ---- "Updated" / "New" markers that survive a reload (the user 15 Nov: updates vanished after refreshing the page) ----
(function () {
  const KEY = { upd: 'la:upd', new: 'la:new' };
  const get = k => { try { return JSON.parse(localStorage.getItem(KEY[k]) || '{}'); } catch (e) { return {}; } };
  const set = (k, v) => { try { localStorage.setItem(KEY[k], JSON.stringify(v)); } catch (e) {} };
  window.__laMark = (k, ids) => { const m = get(k); const t = Date.now(); ids.forEach(id => { m[id] = t; }); set(k, m); paint(); };
  const seenKey = 'la:seen';
  const seen = () => { try { return JSON.parse(localStorage.getItem(seenKey) || '{}'); } catch (e) { return {}; } };
  const clear = id => {
    ['upd', 'new'].forEach(k => { const m = get(k); if (m[id]) { delete m[id]; set(k, m); } });
    const s = seen(); s[id] = Date.now(); try { localStorage.setItem(seenKey, JSON.stringify(s)); } catch (e) {}
    paint();
  };
  // cards the server knows were drafted / rewritten in the last day (works even after a reload)
  fetch('/api/fresh', { cache: 'no-store' }).then(r => r.json()).then(f => {
    const s = seen(), t = Date.now(), day = 864e5;
    ['new', 'upd'].forEach(k => { const m = get(k); (f[k] || []).forEach(id => { if (!(s[id] && t - s[id] < day) && !m[id]) m[id] = t; }); set(k, m); });
    paint();
  }).catch(() => {});
  function paint() {
    document.querySelectorAll('.la-badge').forEach(b => b.remove());
    document.querySelectorAll('article.la-updated, article.la-new').forEach(c => c.classList.remove('la-updated', 'la-new'));
    const week = Date.now() - 7 * 864e5;
    [['new', 'New', 'la-new'], ['upd', 'Updated', 'la-updated']].forEach(([k, label, cls]) => {
      const m = get(k);
      Object.entries(m).forEach(([id, t]) => {
        if (t < week) { delete m[id]; return; }
        const c = document.getElementById(id); if (!c || c.closest('#archlist') || c.dataset.laDone === '1') return;
        c.classList.add(cls);
        const h = c.querySelector(':scope > header h3') || c.querySelector(':scope > header');
        if (!h || c.querySelector('.la-badge')) return;
        const b = document.createElement('span'); b.className = 'la-badge' + (k === 'new' ? ' new' : '');
        b.textContent = label + ' ✕'; b.title = 'Click to mark as seen';
        b.addEventListener('click', ev => { ev.stopPropagation(); clear(id); });
        h.after(b);
      });
      set(k, m);
    });
    const n = document.querySelectorAll('article.la-updated, article.la-new').length;
    const bar = document.getElementById('localbar');
    if (bar) {
      let s = bar.querySelector('.lb-seen');
      if (!n) { if (s) s.remove(); }
      else {
        if (!s) { s = document.createElement('button'); s.type = 'button'; s.className = 'lb-seen'; bar.insertBefore(s, bar.querySelector('.lb-x'));
          s.addEventListener('click', () => { const c = document.querySelector('article.la-new, article.la-updated'); if (!c) return;
            const sec = c.closest('section[id]'), tb = sec && document.querySelector('.ptabs button[data-t="' + sec.id + '"]'); if (tb) tb.click();
            setTimeout(() => c.scrollIntoView({ block: 'center' }), 150); }); }
        s.textContent = n + ' new / updated';
      }
    }
  }
  document.addEventListener('click', ev => {             // logging a card clears its marker
    const t = ev.target.closest('button.pick'); const c = t && t.closest('article.card'); if (c) setTimeout(() => { if (c.dataset.laDone === '1') clear(c.id); }, 1500);
  });
  setTimeout(paint, 2500);
})();

// ---- Notification bell: stored on the server (survives reloads); click one to jump to its card (the user 15 Nov) ----
(function () {
  const bar = document.getElementById('localbar'); if (!bar) return;
  const st = document.createElement('style');
  st.textContent = '#localbar .lb-chg,#localbar .lb-resort,#localbar .lb-seen{display:none!important}' +
    '#la-bell{position:relative}#la-bell > button{font:inherit;border-radius:999px;border:1px solid #fff;background:none;color:#fff;padding:3px 12px;cursor:pointer}' +
    '#la-bell > button.has{background:#f0b45c;color:#3a2a10;border-color:#f0b45c;font-weight:700}' +
    '#la-npanel{position:absolute;top:calc(100% + 8px);left:0;z-index:60;width:min(440px,92vw);max-height:70vh;overflow:auto;background:#fff;color:#1f1a1c;border:1px solid #ccc;border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.25)}' +
    '#la-npanel .hd{display:flex;align-items:center;gap:8px;padding:8px 12px;border-bottom:1px solid #eee;position:sticky;top:0;background:#fff}' +
    '#la-npanel .hd b{flex:1}#la-npanel .hd button{font:inherit;font-size:12px;border:1px solid #bbb!important;border-radius:999px;background:#f3f1f2!important;color:#1f1a1c!important;padding:2px 10px;cursor:pointer}' +
    '#la-npanel .it{display:block;width:100%;text-align:left;padding:8px 12px;border:0;border-radius:0!important;border-bottom:1px solid #f0eded;background:none;font:inherit;font-size:14px;color:inherit;cursor:pointer;box-shadow:none!important}' +
    '#la-npanel .it .go{margin-left:8px;font-size:12px;font-weight:600;color:#2563eb;white-space:nowrap}#la-npanel .it:hover{background:#f6f1f3}#la-npanel .it.unread{background:#fff7ea}#la-npanel .it small{display:block;color:#777;font-size:12px;margin-top:2px}' +
    '#la-npanel .k{display:inline-block;font-size:11px;font-weight:700;border-radius:999px;padding:1px 8px;margin-right:6px;color:#fff}' +
    '#la-npanel .k.worker_done{background:#0f766e}#la-npanel .k.worker_failed{background:#b42318}#la-npanel .k.new{background:#16a34a}#la-npanel .k.upd{background:#2563eb}#la-npanel .k.activity{background:#d97706}#la-npanel .k.question{background:#7c3aed}' +
    '@media (prefers-color-scheme: dark){#la-npanel,#la-npanel .hd{background:#1f1a1c;color:#eee;border-color:#444}#la-npanel .it.unread{background:#3a2a10}#la-npanel .it:hover{background:#2a2628}}';
  document.head.appendChild(st);
  const w = document.createElement('span'); w.id = 'la-bell';
  w.innerHTML = '<button type="button" aria-haspopup="true" aria-expanded="false">🔔 0</button><div id="la-npanel" hidden><div class="hd"><b>Notifications</b><button type="button" class="all">Mark all read</button></div><div class="ls"></div></div>';
  const lbMsg = bar.querySelector('.lb-msg'); (lbMsg || bar.firstChild).after(w);
  const btn = w.querySelector('button'), panel = w.querySelector('#la-npanel'), ls = panel.querySelector('.ls');
  const KL = { new: 'New', upd: 'Rewritten', activity: 'Activity', question: 'Question', worker_done: 'Done', worker_failed: 'Failed' };
  const fmt = s => { const d = new Date(s); return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST'; };
  async function post(path, body) { try { await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); } catch (e) {} }
  function go(cardId, n) {
    if (!cardId && n && window.__laGoTo) { window.__laGoTo({ text: (n.title || '') + ' ' + (n.text || '') }); return; }   // draft worker: card by email (24 Nov)
    if (!cardId) return;                                   // worker job with no card (e.g. a draft for an email)
    if (String(cardId).startsWith('q-') && window.__laOpenQuestions) { window.__laOpenQuestions(); return; }   // card-less question
    const c = document.getElementById(cardId);
    if (!c || c.classList.contains('la-removed') || c.dataset.laDone === '1') {
      alertNote('That card is already logged (sent or archived). Logged by mistake? Open "Logged today" and press Undo.');
      if (window.__laOpenLogged) window.__laOpenLogged(); return; }
    const sec = c.closest('section[id]');
    const tb = sec ? document.querySelector('.ptabs button[data-t="' + sec.id + '"]') : null;
    if (tb && tb.getAttribute('aria-selected') !== 'true') tb.click();
    c.classList.remove('la-subhide', 'la-filtered');
    if (sec) { const all = sec.querySelector(':scope > .la-sub button'); if (all && c.classList.contains('la-subhide')) all.click(); }
    setTimeout(() => { c.scrollIntoView({ block: 'start' }); c.style.outline = '3px solid #f0b45c'; setTimeout(() => { c.style.outline = ''; }, 3000); }, 200);
  }
  function alertNote(t) { const m = bar.querySelector('.lb-msg'); if (m) { const o = m.textContent; m.textContent = t; setTimeout(() => { m.textContent = o; }, 7000); } }
  let notes = [];
  function render() {
    const unread = notes.filter(n => !n.read).length;
    btn.textContent = '🔔 ' + unread; btn.classList.toggle('has', unread > 0);
    ls.innerHTML = notes.length ? '' : '<div class="it">No notifications yet.</div>';
    notes.forEach(n => {
      const it = document.createElement('button'); it.type = 'button'; it.className = 'it' + (n.read ? '' : ' unread');
      it.innerHTML = '<span class="k ' + n.kind + '"></span><b></b><small></small>';
      it.querySelector('.k').textContent = KL[n.kind] || n.kind; it.querySelector('b').textContent = n.title;
      it.querySelector('small').textContent = n.text + ' · ' + fmt(n.at);
      if (n.card || (window.__laRefOf && window.__laRefOf((n.title || '') + ' ' + (n.text || '')))) {
        const g = document.createElement('span'); g.className = 'go'; g.textContent = 'Go to card →'; it.querySelector('b').after(g); }
      it.addEventListener('click', () => { n.read = true; render(); post('/api/notif_read', { id: n.id }); panel.hidden = true; btn.setAttribute('aria-expanded', 'false'); go(n.card, n); });
      ls.appendChild(it);
    });
  }
  async function load() { try { notes = await (await fetch('/api/notifications', { cache: 'no-store' })).json(); render(); } catch (e) {} }
  btn.addEventListener('click', () => { panel.hidden = !panel.hidden; btn.setAttribute('aria-expanded', String(!panel.hidden)); });
  panel.querySelector('.all').addEventListener('click', () => { notes.forEach(n => n.read = true); render(); post('/api/notif_read', { all: true }); });
  document.addEventListener('click', ev => { if (!w.contains(ev.target)) { panel.hidden = true; btn.setAttribute('aria-expanded', 'false'); } });
  setTimeout(load, 2000); setInterval(load, 15000);
  window.__laNotesLoad = load;
})();

// ---- Log in the black top bar (right): count of new entries; click to see the history (the user 15 Nov) ----
(function () {
  const bar = document.getElementById('localbar'); if (!bar) return;
  const st = document.createElement('style');
  st.textContent = '#la-logw{position:relative}#la-logw > button{font:inherit;border-radius:999px;border:1px solid #fff;background:none;color:#fff;padding:3px 12px;cursor:pointer}' +
    '#la-logw > button.has{background:#7c3aed;border-color:#7c3aed;font-weight:700}' +
    '#la-logp{position:absolute;top:calc(100% + 8px);right:0;z-index:60;width:min(460px,92vw);max-height:70vh;overflow:auto;background:#fff;color:#1f1a1c;border:1px solid #ccc;border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.25)}' +
    '#la-logp .hd{padding:8px 12px;border-bottom:1px solid #eee;font-weight:700;position:sticky;top:0;background:#fff}' +
    '#la-logp .e{padding:7px 12px;border-bottom:1px solid #f0eded;font-size:13.5px}#la-logp .e.unread{background:#f5f3ff}#la-logp .e.cl{color:#5b21b6}' +
    '@media (prefers-color-scheme: dark){#la-logp,#la-logp .hd{background:#1f1a1c;color:#eee;border-color:#444}#la-logp .e.unread{background:#2a1f3d}}';
  document.head.appendChild(st);
  const w = document.createElement('span'); w.id = 'la-logw';
  w.innerHTML = '<button type="button" aria-haspopup="true">📋 Log</button><div id="la-logp" hidden><div class="hd">Check log</div><div class="ls"></div></div>';
  bar.appendChild(w);                          // far right of the black bar (re-appended after the other bar items load)
  setTimeout(() => bar.appendChild(w), 0); setTimeout(() => bar.appendChild(w), 2500);
  const btn = w.querySelector('button'), panel = w.querySelector('#la-logp'), ls = panel.querySelector('.ls');
  const K = 'la:logseen';
  let entries = [];
  const seenAt = () => { try { return localStorage.getItem(K) || ''; } catch (e) { return ''; } };
  function render() {
    const s = seenAt(), n = entries.filter(e => e.at > s).length;
    btn.textContent = n ? '📋 Log · ' + n + ' new' : '📋 Log'; btn.classList.toggle('has', n > 0);
    ls.innerHTML = entries.length ? '' : '<div class="e">No checks yet.</div>';
    entries.forEach(e => {
      const d = document.createElement('div'); d.className = 'e' + (e.at > s ? ' unread' : '') + (e.kind === 'Claude finished' ? ' cl' : '');
      d.textContent = (window.__laLogLine ? window.__laLogLine(e) : e.kind).replace(/^Last check: /, ''); ls.appendChild(d);
    });
  }
  window.__laTopLog = log => { entries = log || []; render(); };
  btn.addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    if (!panel.hidden && entries[0]) { setTimeout(() => { try { localStorage.setItem(K, entries[0].at); } catch (e) {} render(); }, 1500); }
  });
  document.addEventListener('click', ev => { if (!w.contains(ev.target)) panel.hidden = true; });
})();

// ---- "Archived without reply" tab: creators you archived without replying who are still the last to write (the user 15 Nov).
// Shown, never auto-drafted; "Draft a reply" queues one for Claude.
(function () {
  const tabs = document.querySelector('.ptabs'), main = document.querySelector('main'); if (!tabs || !main) return;
  const fmt = s => { if (!s) return '?'; const d = new Date(s); return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST'; };
  const st = document.createElement('style');
  st.textContent = '.anr-row{border:1px solid var(--line,#ddd);border-radius:12px;padding:10px 14px;margin:8px 0;background:var(--card,#fff)}' +
    '.anr-row .top{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center}.anr-row .top b{font-size:16px}' +
    '.anr-row .meta{font-size:13px;color:#666}.anr-row .sn{font-size:14px;margin:6px 0}' +
    '.anr-row button{font:inherit;font-size:13px;border-radius:999px;border:1px solid #1f1a1c;background:#1f1a1c;color:#fff;padding:4px 12px;cursor:pointer;margin-left:auto}' +
    '.anr-row button:disabled{opacity:.5;cursor:default}';
  document.head.appendChild(st);
  const btn = document.createElement('button'); btn.type = 'button'; btn.setAttribute('role', 'tab'); btn.dataset.t = 'anr'; btn.setAttribute('aria-selected', 'false');
  btn.textContent = 'Archived without reply (…)'; tabs.appendChild(btn);
  const sec = document.createElement('section'); sec.id = 'anr'; sec.hidden = true;
  sec.innerHTML = '<h2 class="sec">Archived without reply · she wrote last</h2><p class="vnote">Creators you archived without replying (Reject, No reply needed, To review "No reply", or skipped), who are still the last to write. Nothing is drafted for them unless you press "Draft a reply". If she writes again, she returns as a normal card.</p><div class="anr-list"></div>';
  main.appendChild(sec);
  function showMine() {
    tabs.querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', String(b === btn)));
    [...main.children].forEach(el => { if (!el.classList.contains('intro') && !el.classList.contains('ptabs')) el.hidden = el !== sec; });
    document.querySelectorAll('nav.index').forEach(n => n.hidden = true);
  }
  tabs.addEventListener('click', ev => {
    const b = ev.target.closest('button'); if (!b) return;
    if (b === btn) { ev.preventDefault(); ev.stopImmediatePropagation(); showMine(); }
    else setTimeout(() => { sec.hidden = true; }, 0);          // the page's own tab code shows the other tab
  }, true);
  async function load() {
    let rows; try { rows = await (await fetch('/api/archived_no_reply', { cache: 'no-store' })).json(); } catch (e) { return; }
    btn.textContent = 'Archived without reply (' + rows.length + ')';
    const list = sec.querySelector('.anr-list'); list.innerHTML = rows.length ? '' : '<p class="vnote">Nobody right now.</p>';
    document.querySelectorAll('.la-anr').forEach(b => b.remove());   // rebuilt on every reload
    rows.forEach(r => {
      const d = document.createElement('div'); d.className = 'anr-row'; d.dataset.her = r.her_last || '';
      d.innerHTML = '<div class="top"><b></b><span class="chip none"></span><a class="la-pill saral" target="_blank" rel="noopener">Saral thread</a><button type="button">Draft a reply</button></div><div class="meta"></div><div class="sn"></div><div class="s meta"></div>';
      d.querySelector('b').textContent = r.name || r.email;
      d.querySelector('.chip').textContent = (r.stage || '').toLowerCase() === 'invited' ? 'Invited' : (r.stage || '');
      d.querySelector('a').href = 'https://app.getsaral.com/dashboard/inbox?threadId=' + r.thread_id;
      d.querySelector('.meta').textContent = 'Archived ' + fmt(r.archived_at) + ' (' + (r.how || '').slice(0, 80) + ') · her last message ' + fmt(r.her_last) + ' · ' + r.email;
      d.querySelector('.sn').textContent = r.snippet ? '“' + r.snippet + '”' : '';
      d.querySelector('button').addEventListener('click', async ev => {
        const b = ev.currentTarget; b.disabled = true; b.textContent = 'Queued…';
        let q; try { q = await (await fetch('/api/queue', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: 'draft_reply_archived', id: r.file, email: r.email, who: r.name, text: 'Draft a reply for archived-without-reply creator; thread ' + r.thread_id }) })).json(); } catch (e) { q = { ok: false }; }
        d.querySelector('.s').textContent = q.ok ? 'Queued: Claude drafts a reply; she will appear as a normal card.' : 'Not queued: local server not reachable.';
        b.textContent = q.ok ? 'Queued ✓' : 'Draft a reply'; if (!q.ok) b.disabled = false;
      });
      if (window.__laPlaceAnr) window.__laPlaceAnr(d, r.stage); else list.appendChild(d);
    });
    if (window.__laAnrPlaced) window.__laAnrPlaced();
  }
  window.__laReloadAnr = load;
  setTimeout(load, 1500); setInterval(load, 60000);
})();

// ---- Saral stage tabs: "Reached out" + "In conversation" mirror Saral exactly; Reply queue tab removed (the user 15 Nov) ----
(function () {
  const tabs = document.querySelector('.ptabs'), main = document.querySelector('main'), conv = document.getElementById('conv');
  if (!tabs || !main || !conv) return;
  const fmt = s => { if (!s) return '—'; const d = new Date(s); return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST'; };
  const st = document.createElement('style');
  st.textContent = '.ptabs button[data-t="queue"]{display:none}' +
    '.la-wait{margin:22px 0 8px}.la-wait h3{font-size:16px;margin:0 0 4px}.la-wait table{border-collapse:collapse;width:100%;font-size:14px}' +
    '.la-wait td,.la-wait th{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line,#ddd);vertical-align:top}.la-wait th{font-weight:600}' +
    '.la-wait .sn{color:#666;font-size:13px;max-width:420px}.la-wait .her{color:#b42318;font-weight:600}';
  document.head.appendChild(st);
  // "Reached out" tab + section (own tab handling: the page's tab code doesn't know it)
  const btn = document.createElement('button'); btn.type = 'button'; btn.setAttribute('role', 'tab'); btn.dataset.t = 'reached'; btn.setAttribute('aria-selected', 'false');
  const convBtn = tabs.querySelector('button[data-t="conv"]');
  if (convBtn) convBtn.before(btn); else tabs.appendChild(btn);
  const sec = document.createElement('section'); sec.id = 'reached'; sec.hidden = true;
  sec.innerHTML = '<h2 class="sec">Reached out</h2><p class="vnote">Everyone Saral has in "Reached out". Cards = she wrote and a reply is owed. The list below = we wrote last, waiting on her.</p>';
  main.appendChild(sec);
  tabs.addEventListener('click', ev => {
    const b = ev.target.closest('button'); if (!b) return;
    if (b === btn) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      tabs.querySelectorAll('button').forEach(x => x.setAttribute('aria-selected', String(x === btn)));
      [...main.children].forEach(el => { if (!el.classList.contains('intro') && !el.classList.contains('ptabs')) el.hidden = el !== sec; });
      document.querySelectorAll('nav.index').forEach(n => n.hidden = true);
      if (window.__laSideNav) window.__laSideNav('reached');
      if (window.__laFollowPick) window.__laFollowPick('reached');
      try { localStorage.setItem('la:tab', 'reached'); } catch (e) {}
    } else setTimeout(() => { sec.hidden = true; }, 0);
  }, true);
  const h2 = conv.querySelector(':scope > h2.sec'); if (h2) h2.textContent = 'In conversation';
  function waitList(where, rows, title) {
    where.querySelectorAll(':scope > .la-wait').forEach(o => o.remove());
    const hers = rows.filter(r => r.who_last === 'her'), ours = rows.filter(r => r.who_last !== 'her');
    if (hers.length) one(hers, 'She wrote last · no card (archived, skipped, or not drafted yet)', 'She wrote, no card');
    one(ours, title, 'Waiting on her');
   function one(rows, title, sub) {
    const box = document.createElement('div'); box.className = 'la-wait'; box.dataset.sub = sub;
    box.innerHTML = '<h3></h3><table><thead><tr><th>Creator</th><th>Last from her</th><th>Last from us</th><th>Preview</th><th></th></tr></thead><tbody></tbody></table>';
    box.querySelector('h3').textContent = title + ' (' + rows.length + ')';
    const tb = box.querySelector('tbody');
    rows.forEach(r => {
      const tr = document.createElement('tr');
      tr.innerHTML = '<td><b></b><br><small></small></td><td></td><td></td><td class="sn"></td><td><a class="la-pill saral" target="_blank" rel="noopener">Saral thread</a></td>';
      tr.querySelector('b').textContent = r.name || r.email; tr.querySelector('small').textContent = r.email;
      tr.children[1].textContent = fmt(r.her_last); tr.children[2].textContent = fmt(r.our_last); tr.dataset.her = r.her_last || '';
      if (r.who_last === 'her') { tr.children[1].className = 'her'; tr.children[1].title = 'She wrote last: no card (archived, skipped, or not drafted yet)'; }
      const dec = document.createElement('textarea'); dec.innerHTML = r.snippet || '';   // Saral snippets carry &#39; etc.
      tr.querySelector('.sn').textContent = dec.value;
      tr.querySelector('a').href = 'https://app.getsaral.com/dashboard/inbox?threadId=' + r.thread_id;
      tb.appendChild(tr);
    });
    where.appendChild(box);
   }
  }
  window.__laStagesDone = new Promise(res => { window.__laStagesRes = res; });
  async function apply() {
    try { await window.__laQueuePlaced; } catch (e) {}
    let d; try { d = await (await fetch('/api/stages', { cache: 'no-store' })).json(); } catch (e) { return; }
    Object.entries(d.cards).forEach(([cid, stage]) => {
      const c = document.getElementById(cid);
      if (c && stage === 'reached out' && c.closest('#conv')) sec.insertBefore(c, sec.querySelector(':scope > .la-wait'));
    });
    waitList(sec, d.nocard['reached out'] || [], 'Waiting on her · we wrote last, no card');
    waitList(conv, d.nocard['in conversation'] || [], 'Waiting on her · we wrote last, no card');
    const nR = sec.querySelectorAll(':scope > article.card').length, nC = conv.querySelectorAll(':scope > article.card').length;
    btn.textContent = 'Reached out (' + nR + ' + ' + (d.nocard['reached out'] || []).filter(r => r.who_last !== 'her').length + ' waiting)';
    if (convBtn) convBtn.textContent = 'In conversation (' + nC + ' + ' + (d.nocard['in conversation'] || []).filter(r => r.who_last !== 'her').length + ' waiting)';
    window.__laStageMap = d.cards; window.__laHer = d.her || {};
    window.__laNocard = d.nocard; window.__laWaitList = waitList;
    if (window.__laStagesRes) window.__laStagesRes();
  }
  apply();
})();

// ---- Stage tabs like Saral: Onboarded (sub: she wrote / delivered 4+ days), Posted, Affiliate (the user 15 Nov) ----
(function () {
  const tabs = document.querySelector('.ptabs'), main = document.querySelector('main'); if (!tabs || !main) return;
  const st = document.createElement('style');
  st.textContent = '.ptabs button[data-t="posted"],.ptabs button[data-t="followup"],.ptabs button[data-t="recent"],.ptabs button[data-t="amb"],.ptabs button[data-t="review"],.ptabs button[data-t="anr"]{display:none}' +
    '.la-anr{margin:22px 0 8px}.la-anr h3{font-size:16px;margin:0 0 4px}.la-subhide{display:none!important}' +
    '.la-sub{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 12px}.la-sub button{font:inherit;font-size:13px;border-radius:999px;border:1px solid var(--line,#ccc);background:none;color:inherit;padding:3px 11px;cursor:pointer}' +
    '.la-sub button[aria-pressed=true]{background:#1f1a1c;color:#fff;border-color:#1f1a1c}article.card.la-subhide{display:none}' +
    'section[id^="st-"] > .la-chips{display:none}';
  document.head.appendChild(st);
  const DEFS = [
    { id: 'st-onb', label: 'Onboarded', note: 'Saral stage "Onboarded". Sub-stages: she wrote (reply owed) and delivered 4+ days with no post (follow-up).' },
    { id: 'st-posted', label: 'Posted', note: 'Posted about Gloot. Invites to send, and posted creators who wrote (reply owed).' },
    { id: 'st-inv', label: 'Invited', note: 'Posted, got a discount code and the ambassador invite, not active yet: Saral stage "Invited" (else our records: affiliate_invited). Cards = she wrote and a reply is owed. The list below = no open card (waiting on her).' },
    { id: 'st-amb', label: 'Affiliate', note: 'Affiliates past the invite (Saral stage "Active affiliate", or joined / active in our records). Cards = she wrote and a reply is owed. The list below = no open card (waiting on her).' },
  ];
  const anchor = tabs.querySelector('button[data-t="review"]');
  const secs = {}, btns = {};
  DEFS.forEach(dfn => {
    const b = document.createElement('button'); b.type = 'button'; b.setAttribute('role', 'tab'); b.dataset.t = dfn.id; b.setAttribute('aria-selected', 'false'); b.textContent = dfn.label;
    if (anchor) anchor.before(b); else tabs.appendChild(b);
    const s = document.createElement('section'); s.id = dfn.id; s.hidden = true;
    s.innerHTML = '<h2 class="sec"></h2><p class="vnote"></p><div class="la-sub"></div>';
    s.querySelector('h2').textContent = dfn.label; s.querySelector('.vnote').textContent = dfn.note;
    main.appendChild(s); secs[dfn.id] = s; btns[dfn.id] = b;
  });
  tabs.addEventListener('click', ev => {
    const b = ev.target.closest('button'); if (!b) return;
    const mine = Object.values(btns).includes(b);
    if (mine) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      tabs.querySelectorAll('button').forEach(x => x.setAttribute('aria-selected', String(x === b)));
      [...main.children].forEach(el => { if (!el.classList.contains('intro') && !el.classList.contains('ptabs')) el.hidden = el !== secs[b.dataset.t]; });
      document.querySelectorAll('nav.index').forEach(n => n.hidden = true);
      try { localStorage.setItem('la:tab', b.dataset.t); } catch (e) {}
    } else {
      setTimeout(() => Object.values(secs).forEach(s => s.hidden = true), 0);
      try { localStorage.setItem('la:tab', b.dataset.t || ''); } catch (e) {}
    }
    // exactly one tab highlighted, whichever code handled the click; side list follows the open tab
    setTimeout(() => {
      tabs.querySelectorAll('button').forEach(x => x.setAttribute('aria-selected', String(x === b)));
      sideNav(b.dataset.t);
      if (window.__laFollowPick) window.__laFollowPick(b.dataset.t);
    }, 0);
  }, true);
  // side list of creator names for the stage tabs (the page's own lists only cover its original tabs)
  const nav = document.createElement('nav'); nav.className = 'index tabnav'; nav.id = 'la-nav'; nav.hidden = true; nav.setAttribute('aria-label', 'Creators in this stage');
  const mainEl = document.querySelector('.wrap > main'); if (mainEl) mainEl.before(nav);
  function sideNav(t) {
    const own = ['reached', 'conv', 'st-onb', 'st-posted', 'st-inv', 'st-amb', 'anr'].includes(t);
    nav.hidden = !own;
    if (!own) return;
    document.querySelectorAll('nav.index:not(#la-nav)').forEach(n => n.hidden = true);
    const s = document.getElementById(t); nav.innerHTML = '';
    if (!s) return;
    s.querySelectorAll(':scope > article.card[id]').forEach(c => {
      const a = document.createElement('a'); a.href = '#' + c.id;
      a.textContent = ((c.querySelector('h3') || {}).textContent || c.id).trim();
      a.addEventListener('click', ev => { ev.preventDefault(); c.scrollIntoView({ block: 'start' }); });
      nav.appendChild(a);
    });
  }
  window.__laSideNav = sideNav;
  const put = (card, secId, sub) => { if (!card) return; card.dataset.sub = card.dataset.lsub || sub; secs[secId].appendChild(card); card.classList.remove('la-filtered'); };
  // all stage sections share one sub-stage chip bar: cards + blocks (waiting list, archived list) carry data-sub
  const stageSec = sg => ({ 'reached out': 'reached', 'in conversation': 'conv', 'onboarded': 'st-onb', 'posted': 'st-posted', 'invited': 'st-inv', 'active affiliate': 'st-amb' })[(sg || '').toLowerCase()] || 'conv';
  const secEl = id => secs[id] || document.getElementById(id);
  function ensureBar(s) {
    let box = s.querySelector(':scope > .la-sub');
    if (!box) { box = document.createElement('div'); box.className = 'la-sub'; const a = s.querySelector(':scope > .vnote') || s.querySelector(':scope > h2'); if (a) a.after(box); else s.prepend(box); }
    return box;
  }
  function count(el) { return el.tagName === 'ARTICLE' ? 1 : el.querySelectorAll('tbody tr, .anr-row, .la-conf .row').length; }
  function subChips(s) {
    const box = ensureBar(s), items = [...s.querySelectorAll(':scope > [data-sub]')];
    const order = ['To confirm', 'Reply owed', 'She wrote · reply owed', 'She wrote, no card', 'You replied', 'Not checked', 'Invite to send', 'Invite · post not on sheet', 'She posted', 'Delivered · no post', 'Not delivered yet', 'Delivered · 4+ days, no post', 'To review', 'Waiting on her', 'Archived without reply'];
    const groups = new Map(); items.forEach(c => groups.set(c.dataset.sub, (groups.get(c.dataset.sub) || 0) + count(c)));
    box.innerHTML = '';
    if (!items.length) return;
    const keys = [...groups.keys()].sort((a, b) => (order.indexOf(a) + 99) % 99 - (order.indexOf(b) + 99) % 99);
    const total = items.filter(c => c.tagName === 'ARTICLE').length;
    // "Ready to ship" (the user 19 Nov, In conversation only): cards tagged from /api/ready_ship; a filter across the sub-stages
    const SHIP = '\u0001ship', nShip = s.id === 'conv' ? items.filter(c => c.classList.contains('la-ship')).length : 0;
    const chips = [['All cards', null, total], ...(nShip ? [['Ready to ship (details complete)', SHIP, nShip]] : []), ...keys.map(k => [k, k, groups.get(k)])];
    const sel = s.dataset.subSel || null, keep = chips.some(x => x[1] === sel) ? sel : null;
    chips.forEach(([k, val, n]) => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = k + ' (' + n + ')'; b.setAttribute('aria-pressed', String(val === keep));
      if (val === SHIP) { b.className = 'la-ship-chip'; b.title = 'She sent address with postal code and cell; nothing shipped yet'; }
      const apply = () => items.forEach(c => c.classList.toggle('la-subhide', val !== null && (val === SHIP ? !c.classList.contains('la-ship') : c.dataset.sub !== val)));
      b.addEventListener('click', () => {
        box.querySelectorAll('button').forEach(o => o.setAttribute('aria-pressed', String(o === b)));
        if (val === null) delete s.dataset.subSel; else s.dataset.subSel = val;
        apply();
      });
      box.appendChild(b);
      if (val === keep) apply();
    });
  }
  window.__laPlaceAnr = (row, stage) => {
    const s = secEl(stageSec(stage)); if (!s) return;
    let blk = s.querySelector(':scope > .la-anr');
    if (!blk) { blk = document.createElement('div'); blk.className = 'la-anr'; blk.id = 'anr-' + s.id; blk.dataset.sub = 'Archived without reply'; blk.innerHTML = '<h3>Archived without reply · she wrote last</h3>'; s.appendChild(blk); }
    blk.appendChild(row);
  };
  // Ready to ship (the user 19 Nov): fetched in parallel with the stage map; tags In conversation cards + a label on each
  const shipP = window.__rqShipP || fetch('/api/ready_ship', { cache: 'no-store' }).then(r => r.ok ? r.json() : {}).catch(() => ({}));
  const shipSt = document.createElement('style');
  shipSt.textContent = '.la-ship-tag{display:inline-flex;align-items:center;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;background:#e7f6ec;color:#166534;border:1px solid #b7e2c4}' +
    '.la-sub button.la-ship-chip{border-color:#86c99b;color:#166534}.la-sub button.la-ship-chip[aria-pressed=true]{background:#166534;color:#fff;border-color:#166534}' +
    '@media (prefers-color-scheme: dark){.la-ship-tag{background:#173a24;color:#b7e2c4;border-color:#2c5e3c}.la-sub button.la-ship-chip{color:#b7e2c4}}';
  document.head.appendChild(shipSt);
  function tagShip(ship) {
    const conv = secEl('conv'); if (!conv) return;
    const ready = [];
    conv.querySelectorAll(':scope > article.card[id]').forEach(c => {
      const v = ship[c.id];
      if (!v) return;
      c.classList.add('la-ship'); ready.push(c);
      const head = c.querySelector(':scope > header');
      if (head && !head.querySelector('.la-ship-tag')) {
        const t = document.createElement('span'); t.className = 'la-ship-tag'; t.textContent = 'Ready to ship';
        t.title = 'Address with postal code + cell are in, nothing shipped yet (' + (v.why || '') + ')';
        const h3 = head.querySelector('h3'); if (h3) h3.after(t); else head.prepend(t);
      }
    });
    // easy to answer first: ready cards go to the top of In conversation (once, at load)
    const first = conv.querySelector(':scope > article.card');
    if (first && ready.length) { const mark = document.createComment('ship'); first.before(mark); ready.forEach(c => mark.before(c)); mark.remove(); }
  }
  let tabsReady; window.__laStageTabsReady = new Promise(r => { tabsReady = r; });
  window.__laAnrPlaced = () => { ['reached', 'conv', 'st-onb', 'st-posted', 'st-inv', 'st-amb'].forEach(id => { const s = secEl(id); if (s) subChips(s); }); };
  (async () => {
    try { await window.__laStagesDone; } catch (e) {}
    const map = window.__laStageMap || {};
    // follow-ups (delivered 4+ days) -> Onboarded
    document.querySelectorAll('#followup > article.card').forEach(c => put(c, 'st-onb', 'Delivered · 4+ days, no post'));
    // invites to send -> Posted
    document.querySelectorAll('#posted > article.card').forEach(c => put(c, 'st-posted', 'Invite to send'));
    // "she wrote" cards -> by their Saral stage
    document.querySelectorAll('#recent > article.card').forEach(c => {
      const sg = (map[c.id] || '').toLowerCase();
      if (sg === 'posted') { put(c, 'st-posted', 'She wrote · reply owed'); if (window.ciPostedOn) window.ciPostedOn(c); }   // Creative Ideas line picker, Posted rules (the user 19 Nov)
      else if (sg === 'invited') put(c, 'st-inv', 'She wrote · reply owed');   // own Invited tab (24 Nov)
      else if (sg === 'active affiliate') put(c, 'st-amb', 'She wrote · reply owed');
      else if (sg === 'in conversation' || sg === 'reached out') { const t = document.getElementById(sg === 'reached out' ? 'reached' : 'conv'); if (t) t.appendChild(c); }
      else put(c, 'st-onb', 'She wrote · reply owed');
    });
    // Saral "posted" / "active affiliate" cards that sit elsewhere (e.g. old queue cards)
    document.querySelectorAll('#conv > article.card').forEach(c => {
      const sg = (map[c.id] || '').toLowerCase();
      if (sg === 'posted') { put(c, 'st-posted', 'She wrote · reply owed'); if (window.ciPostedOn) window.ciPostedOn(c); }
      else if (sg === 'invited') put(c, 'st-inv', 'She wrote · reply owed');   // own Invited tab (24 Nov)
      else if (sg === 'active affiliate') put(c, 'st-amb', 'She wrote · reply owed');
      else if (sg === 'onboarded') { put(c, 'st-onb', 'She wrote · reply owed'); const ib = c.querySelector(':scope > .popts.poinvonly[hidden]'); if (ib) ib.hidden = false; }   // invite tick on every Onboarded card (the user 19 Nov)
    });
    // To review cards -> sub-stage "To review" in their Saral stage
    document.querySelectorAll('#review > article.card').forEach(c => {
      const s = secEl(stageSec(map[c.id])); if (!s) return; c.dataset.sub = 'To review'; s.appendChild(c);
    });
    // remaining cards in Reached out / In conversation = reply owed; their "no card" lists = waiting on her
    ['reached', 'conv'].forEach(id => {
      const s = secEl(id); if (!s) return;
      s.querySelectorAll(':scope > article.card').forEach(c => { if (!c.dataset.sub) c.dataset.sub = c.dataset.lsub || 'Reply owed'; });
      s.querySelectorAll(':scope > .la-wait').forEach(w => { if (!w.dataset.sub) w.dataset.sub = 'Waiting on her'; s.appendChild(w); });
      const hb = document.querySelector('.ptabs button[data-t="' + id + '"]');
      if (hb) hb.textContent = (id === 'reached' ? 'Reached out' : 'In conversation') + ' (' + s.querySelectorAll(':scope > article.card').length + ')';
    });
    // Affiliate tab works like the other stages: reply cards + "waiting on her" list (the one-off ideas email is gone, the user 15 Nov)
    const affWait = (window.__laNocard || {})['active affiliate'] || [];
    const invWait = (window.__laNocard || {})['invited'] || [];
    if (window.__laWaitList) {
      window.__laWaitList(secs['st-inv'], invWait, 'Waiting on her · invited, no open card, we wrote last');
      secs['st-inv'].querySelectorAll(':scope > .la-wait').forEach(w => { if (!w.dataset.sub) w.dataset.sub = 'Waiting on her'; });
      window.__laWaitList(secs['st-amb'], affWait, 'Waiting on her · affiliates with no open card, we wrote last');
      secs['st-amb'].querySelectorAll(':scope > .la-wait').forEach(w => { if (!w.dataset.sub) w.dataset.sub = 'Waiting on her'; });
    }
    tagShip(await shipP);
    ['reached', 'conv', 'st-onb', 'st-posted', 'st-inv', 'st-amb'].forEach(id => { const s = secEl(id); if (s) subChips(s); });
    // the old per-tab filter rows are replaced by the sub-stage chips
    document.querySelectorAll('.la-chips').forEach(x => x.remove());
    document.querySelectorAll('article.card.la-filtered').forEach(c => c.classList.remove('la-filtered'));
    // "Check Saral" picker: the stage tabs, following the open tab
    const pick = document.querySelector('#la-check select');
    if (pick) {
      pick.innerHTML = '';
      [['all', 'All stages'], ['reached', 'Reached out'], ['conv', 'In conversation'], ['st-onb', 'Onboarded'], ['st-posted', 'Posted'], ['st-inv', 'Invited'], ['st-amb', 'Affiliate']]
        .forEach(([v, l]) => { const o = document.createElement('option'); o.value = v; o.textContent = l; pick.appendChild(o); });
      const follow = t => { if ([...pick.options].some(o => o.value === t)) pick.value = t; };
      window.__laFollowPick = follow;
      tabs.addEventListener('click', ev => { const b = ev.target.closest('button'); if (b) setTimeout(() => follow(b.dataset.t), 0); });
      const cur0 = tabs.querySelector('button[aria-selected=true]'); if (cur0) follow(cur0.dataset.t);
    }
    // intro line: real count of open cards
    const introP = document.querySelector('.intro > p');
    if (introP) {
      const total = ['reached', 'conv', 'st-onb', 'st-posted', 'st-inv', 'st-amb'].reduce((n, id) => n + ((secEl(id) || document.createElement('i')).querySelectorAll(':scope > article.card[id]').length), 0);
      introP.textContent = total + ' cards open across all stages. Nothing here has been sent or saved in Saral. Fix anything highlighted, copy the draft and send it from Saral.';
    }
    Object.entries(secs).forEach(([id, s]) => {
      const n = s.querySelectorAll(':scope > article.card[id]').length;
      btns[id].textContent = DEFS.find(x => x.id === id).label + ' (' + n + ')';
    });
    btns['st-inv'].textContent = 'Invited (' + secs['st-inv'].querySelectorAll(':scope > article.card[id]').length + ' + ' + invWait.length + ' waiting)';
    btns['st-amb'].textContent = 'Affiliate (' + secs['st-amb'].querySelectorAll(':scope > article.card[id]').length + ' + ' + affWait.length + ' waiting)';
    // the old tabs are empty now; if one was open, show Onboarded instead
    let last = ''; try { last = localStorage.getItem('la:tab') || ''; } catch (e) {}
    const cur = tabs.querySelector('button[aria-selected=true]');
    const reachedBtn = tabs.querySelector('button[data-t="reached"]');
    if (btns[last]) btns[last].click();
    else if (last === 'reached' && reachedBtn) reachedBtn.click();
    else if (cur && ['posted', 'followup', 'recent', 'amb', 'queue', 'review', 'anr'].includes(cur.dataset.t)) btns['st-onb'].click();
    else if (cur) sideNav(cur.dataset.t);
    tabsReady();
  })();
})();

// ---- Sort by her last email in every stage (19 Nov: latest response on top) ----
// One choice for all stages, kept per viewer (localStorage). Sorts cards, the "no card" tables and the archived rows,
// each within its own block. Time = her newest email across her threads (/api/stages "her", from live_stamps.json).
// Default = the page's own order (incl. Ready to ship on top). No date = last.
(function () {
  const KEY = 'la:sort', SECS = ['reached', 'conv', 'st-onb', 'st-posted', 'st-inv', 'st-amb'];
  const OPTS = [['default', 'Default order'], ['latest', 'Latest reply first'], ['oldest', 'Oldest reply first']];
  let mode = 'default'; try { mode = localStorage.getItem(KEY) || 'default'; } catch (e) {}
  if (!OPTS.some(o => o[0] === mode)) mode = 'default';
  const st = document.createElement('style');
  st.textContent = '.la-sortbar{display:flex;align-items:center;gap:6px;font-size:13px;margin:-4px 0 12px}' +
    '.la-sortbar select{font:inherit;font-size:13px;border-radius:999px;border:1px solid var(--line,#ccc);background:none;color:inherit;padding:2px 8px;cursor:pointer}' +
    '.la-herlast{display:inline-flex;align-items:center;padding:3px 10px;border-radius:999px;font-size:12px;border:1px solid var(--line,#ccc);color:#555}' +
    '@media (prefers-color-scheme: dark){.la-herlast{color:#ccc}.la-sortbar select option{background:#1f1a1c}}';
  document.head.appendChild(st);
  const ms = s => { const n = s ? Date.parse(s) : NaN; return isNaN(n) ? null : n; };
  const fmt = s => new Date(s).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST';
  let seq = 0, ready = false;
  function sortEls(els) {
    els.forEach(e => { if (!e.dataset.laOrd) e.dataset.laOrd = String(++seq); });     // first seen = default position
    if (els.length < 2) return;
    const o = e => +e.dataset.laOrd;
    const sorted = [...els].sort((a, b) => {
      if (mode === 'default') return o(a) - o(b);
      const x = ms(a.dataset.her), y = ms(b.dataset.her);
      if (x === null || y === null) return (x === null) - (y === null) || o(a) - o(b);
      return (mode === 'latest' ? y - x : x - y) || o(a) - o(b);
    });
    if (sorted.every((e, i) => e === els[i])) return;                                  // nothing moves (keeps focus / typing)
    const slots = els.map(e => { const m = document.createComment('la-sort'); e.before(m); return m; });
    sorted.forEach((e, i) => slots[i].replaceWith(e));
  }
  function label(c) {
    const head = c.querySelector(':scope > header'); if (!head || head.querySelector('.la-herlast')) return;
    const stp = c.querySelector(':scope > .stamp');
    if (stp && /Her last message:/.test(stp.textContent)) return;                     // already shown on the card
    const t = document.createElement('span'); t.className = 'la-herlast';
    t.textContent = 'Her last email: ' + (c.dataset.her && ms(c.dataset.her) !== null ? fmt(c.dataset.her) : 'none found');
    t.title = 'Newest email received from her (any of her threads), from the last inbox check';
    const tags = head.querySelector('.tags'); if (tags) tags.appendChild(t); else head.appendChild(t);
  }
  function bar(s) {
    if (s.querySelector(':scope > .la-sortbar')) return;
    const b = document.createElement('div'); b.className = 'la-sortbar';
    b.innerHTML = '<label>Sort: <select></select></label>';
    const sel = b.querySelector('select');
    OPTS.forEach(([v, l]) => { const o = document.createElement('option'); o.value = v; o.textContent = l; sel.appendChild(o); });
    sel.value = mode;
    sel.addEventListener('change', () => {
      mode = sel.value; try { localStorage.setItem(KEY, mode); } catch (e) {}
      document.querySelectorAll('.la-sortbar select').forEach(x => { x.value = mode; });
      applyAll();
    });
    const a = s.querySelector(':scope > .la-sub') || s.querySelector(':scope > .vnote') || s.querySelector(':scope > h2');
    if (a) a.after(b); else s.prepend(b);
  }
  function applyAll() {
    if (!ready) return;
    const her = window.__laHer || {};
    SECS.forEach(id => {
      const s = document.getElementById(id); if (!s) return;
      const cards = [...s.querySelectorAll(':scope > article.card[id]')];
      cards.forEach(c => { if (c.dataset.her === undefined) c.dataset.her = her[c.id] || ''; label(c); });
      sortEls(cards);
      s.querySelectorAll(':scope > .la-wait tbody').forEach(tb => sortEls([...tb.children]));
      s.querySelectorAll(':scope > .la-anr').forEach(blk => sortEls([...blk.querySelectorAll(':scope > .anr-row')]));
      bar(s);
    });
    const cur = document.querySelector('.ptabs button[aria-selected=true]');
    if (cur && window.__laSideNav) window.__laSideNav(cur.dataset.t);                  // side list follows the new order
  }
  window.__laSort = { apply: applyAll, mode: () => mode };
  (async () => {
    try { await window.__laStageTabsReady; } catch (e) {}
    const orig = window.__laAnrPlaced;                                                 // chip-bar redraw (archived rows, every 60 s)
    if (orig) window.__laAnrPlaced = function () { orig.apply(this, arguments); applyAll(); };
    ready = true; applyAll();
  })();
})();

// ---- Claude's questions on cards: typed answers only (mic removed, the user 15 Nov) ----
(function () {
  const st = document.createElement('style');
  st.textContent = '.la-ask{margin:8px 0 10px;padding:10px 12px;border:2px solid #7c3aed;border-radius:12px;background:#f5f3ff;color:#2e1065}' +
    '.la-ask b{display:block;margin-bottom:4px}.la-ask .q{margin:6px 0;font-size:15px}.la-ask .q.done{opacity:.6}' +
    '.la-ask .ar{display:flex;gap:6px;align-items:flex-start;margin-top:4px}.la-ask textarea{flex:1;font:inherit;font-size:14px;border:1px solid #c4b5fd;border-radius:8px;padding:6px 8px;min-height:38px;background:#fff;color:#111}' +
    '.la-ask button{font:inherit;font-size:13px;border-radius:999px;border:1px solid #7c3aed;background:#fff;color:#5b21b6;padding:5px 12px;cursor:pointer;white-space:nowrap}' +
    '.la-ask button.send{background:#7c3aed;color:#fff}.la-ask button.send:disabled{opacity:.45;cursor:default}' +
    '.la-ask .s{font-size:13px;margin-top:4px;min-height:1em}' +
    '#localbar .lb-ask{background:#7c3aed;border-radius:999px;padding:2px 10px;font-weight:600;cursor:pointer}' +
    '#la-qpanel{position:fixed;top:56px;right:16px;z-index:70;width:min(600px,94vw);max-height:78vh;overflow:auto;margin:0;box-shadow:0 8px 28px rgba(0,0,0,.25);font:14px system-ui,sans-serif}' +
    '#la-qpanel .hd{display:flex;align-items:center;gap:8px;padding:2px 0 6px}#la-qpanel .hd b{flex:1;margin:0}' +
    '#la-qpanel .qr{padding:7px 0;border-top:1px solid #ddd6fe}#la-qpanel .qr.done{opacity:.55}#la-qpanel .who{font-weight:700;font-size:13px}' +
    '#la-qpanel .q{margin:3px 0;font-size:14px}#la-qpanel .lk{display:inline-block;font-size:12px;font-weight:400;border:1px solid #7c3aed;border-radius:999px;padding:1px 9px;margin:0 0 0 6px;color:#5b21b6;text-decoration:none;background:#fff}' +
    '@media (prefers-color-scheme: dark){.la-ask{background:#1e1636;color:#e9e3ff;border-color:#8b5cf6}.la-ask textarea{background:#120d22;color:#eee}#la-qpanel .lk{background:#120d22;color:#c4b5fd}}';
  document.head.appendChild(st);
  let shown = '';
  // Card-less questions (key q-<creator_id>, ask.py --creator/--bulk): one floating panel, opened from the top-bar pill (the user 23 Nov)
  const qp = document.createElement('div'); qp.id = 'la-qpanel'; qp.className = 'la-ask'; qp.hidden = true;
  qp.innerHTML = '<div class="hd"><b>Questions for you (0)</b><button type="button" class="x">Close</button></div><div class="ls"></div>';
  document.body.appendChild(qp);
  qp.querySelector('.x').addEventListener('click', () => { qp.hidden = true; });
  window.__laOpenQuestions = () => { qp.hidden = false; const t = qp.querySelector('textarea'); if (t) t.focus(); };
  const pill = (href, label) => {
    if (!/^https?:[/][/]/i.test(href || '')) return null;
    const a = document.createElement('a'); a.className = 'lk'; a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = label; return a;
  };
  function answerRow(parent, cid, q, who) {        // textarea + Send answer (same /api/answer flow for card and card-less questions)
    const row = document.createElement('div'); row.className = 'ar';
    row.innerHTML = '<textarea rows="2" placeholder="Type your answer…"></textarea><button type="button" class="send" disabled>Send answer</button>';
    const s = document.createElement('div'); s.className = 's';
    parent.appendChild(row); parent.appendChild(s);
    const ta = row.querySelector('textarea'), sendBtn = row.querySelector('.send');
    ta.addEventListener('input', () => { sendBtn.disabled = !ta.value.trim(); });   // can't send an empty answer
    sendBtn.addEventListener('click', async ev => {
      const btn = ev.currentTarget; if (btn.disabled || !ta.value.trim()) return; btn.disabled = true; btn.textContent = 'Sending…';
      let r; try { r = await (await fetch('/api/answer', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: cid, qid: q.id, answer: ta.value, who: who() }) })).json(); } catch (e) { r = { ok: false, error: 'Local server not reachable.' }; }
      s.textContent = r.ok ? r.msg : r.error;
      if (r.ok) { ta.value = ''; btn.textContent = 'Sent ✓'; ta.blur(); shown = ''; setTimeout(render, 300); }   // box emptied; needs new text to send again
      else { btn.disabled = !ta.value.trim(); btn.textContent = 'Send answer'; }
    });
  }
  function renderPanel(qs) {                         // returns the number of open (unanswered) card-less questions
    const items = [];
    Object.entries(qs).forEach(([cid, lst]) => { if (cid.startsWith('q-')) (lst || []).filter(q => !q.closed).forEach(q => items.push([cid, q])); });
    const open = items.filter(([, q]) => !q.answer).length;
    if (qp.contains(document.activeElement) && document.activeElement.tagName === 'TEXTAREA') { shown = ''; return open; }   // never redraw while he's typing (retry next tick)
    qp.querySelector('.hd b').textContent = 'Questions for you (' + open + ')';
    const ls = qp.querySelector('.ls'); ls.innerHTML = '';
    if (!items.length) { ls.textContent = 'No open questions.'; return 0; }
    items.sort((a, b) => (!!a[1].answer - !!b[1].answer) || String(a[1].asked_at).localeCompare(String(b[1].asked_at)));
    items.forEach(([cid, q]) => {
      const r = document.createElement('div'); r.className = 'qr' + (q.answer ? ' done' : '');
      const w = document.createElement('div'); w.className = 'who';
      w.textContent = (q.name || '?') + ' · ' + (q.creator_id || cid.slice(2));
      [pill(q.thread, 'Saral thread'), pill(q.ig, 'Instagram')].forEach(a => { if (a) w.appendChild(a); });
      const t = document.createElement('div'); t.className = 'q';
      t.textContent = q.answer ? '✓ ' + q.q + '  →  ' + q.answer : q.q;
      r.appendChild(w); r.appendChild(t);
      if (!q.answer) answerRow(r, cid, q, () => '');
      ls.appendChild(r);
    });
    return open;
  }
  async function render() {
    let qs; try { qs = await (await fetch('/api/questions', { cache: 'no-store' })).json(); } catch (e) { return; }
    const sig = JSON.stringify(qs); if (sig === shown) return; shown = sig;
    let open = 0;
    const openNoCard = renderPanel(qs);
    Object.entries(qs).forEach(([cid, lst]) => {
      if (cid.startsWith('q-')) return;                               // card-less: shown in the panel above
      const card = document.getElementById(cid); if (!card) return;
      const live = lst.filter(q => !q.closed);
      let box = card.querySelector('.la-ask');
      if (!live.length) { if (box) box.remove(); return; }
      if (box && box.contains(document.activeElement)) return;      // never redraw while he's typing
      if (!box) { box = document.createElement('div'); box.className = 'la-ask'; (card.querySelector(':scope > header') || card).after(box); }
      box.innerHTML = '<b>Claude needs your answer</b>';
      live.forEach(q => {
        const d = document.createElement('div'); d.className = 'q' + (q.answer ? ' done' : '');
        d.textContent = (q.answer ? '✓ ' : '') + q.q + (q.answer ? '  →  ' + q.answer : '');
        box.appendChild(d);
        if (q.answer) return;
        open++;
        answerRow(box, cid, q, () => { const f = card.querySelector('form.fb'); return f ? f.dataset.who : ''; });
      });
    });
    const bar = document.getElementById('localbar');
    if (bar) {
      let b = bar.querySelector('.lb-ask');
      const total = open + openNoCard;
      if (!total) { if (b) b.remove(); }
      else {
        if (!b) {
          b = document.createElement('span'); b.className = 'lb-ask'; bar.insertBefore(b, bar.querySelector('.lb-x'));
          b.addEventListener('click', () => {
            if (qp.querySelector('textarea')) { qp.hidden = !qp.hidden; if (!qp.hidden) { const t = qp.querySelector('textarea'); if (t) t.focus(); } return; }
            const c = document.querySelector('.la-ask:not(#la-qpanel) textarea'); if (!c) return;
            const sec = c.closest('section[id]'), tb = document.querySelector('.ptabs button[data-t="' + (sec ? sec.id : 'queue') + '"]');
            if (tb) tb.click(); setTimeout(() => { c.scrollIntoView({ block: 'center' }); c.focus(); }, 150);
          });
        }
        b.textContent = total + ' question' + (total > 1 ? 's' : '') + ' for you';
      }
    }
  }
  render(); setInterval(render, 15000);
})();

// ---- "Check before sending" boxes: collapsed by default, expand button (the user 15 Nov) ----
(function () {
  const st = document.createElement('style');
  st.textContent = '.checks .la-ck{display:flex;align-items:center;gap:8px;width:100%;font:inherit;background:none;border:0;padding:0;color:inherit;cursor:pointer;text-align:left}' +
    '.checks .la-ck::after{content:"▸ Show";margin-left:auto;font-size:12px;font-weight:600;border:1px solid currentColor;border-radius:999px;padding:1px 9px}' +
    '.checks .la-ck[aria-expanded=true]::after{content:"▾ Hide"}';
  document.head.appendChild(st);
  document.querySelectorAll('.checks').forEach(cb => {
    const ul = cb.querySelector('ul'), lbl = cb.querySelector('.lbl');
    if (!ul || cb.querySelector('.la-ck')) return;
    const n = ul.querySelectorAll('li').length;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'la-ck'; b.setAttribute('aria-expanded', 'false');
    const t = document.createElement('span'); t.className = 'lbl';
    t.textContent = ((lbl && lbl.textContent) || 'Check before sending') + ' (' + n + ')';
    b.appendChild(t);
    if (lbl) lbl.replaceWith(b); else cb.prepend(b);
    ul.hidden = true;
    b.addEventListener('click', () => { const open = b.getAttribute('aria-expanded') !== 'true'; b.setAttribute('aria-expanded', String(open)); ul.hidden = !open; });
  });
})();

// ---- Front-end extras (the user 15 Nov, trial): search, sub-stage chips, hide logged, "No reply needed", today's count ----
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const bar = $('#localbar'); if (!bar) return;
  const today = new Date().toISOString().slice(0, 10), LK = 'la:log:' + today;
  const getN = () => { try { return +(localStorage.getItem(LK) || 0); } catch (e) { return 0; } };
  const st = document.createElement('style');
  st.textContent = '#localbar .lb-x{display:flex;gap:10px;align-items:center;margin-left:auto;flex-wrap:wrap}' +
    '#localbar input[type=search]{font:inherit;border-radius:8px;border:0;padding:4px 10px;width:230px;max-width:60vw}' +
    '#lb-res{position:absolute;top:100%;right:0;background:#fff;color:#1f1a1c;border:1px solid #ccc;border-radius:10px;max-height:60vh;overflow:auto;min-width:300px;box-shadow:0 6px 24px rgba(0,0,0,.2)}' +
    '#lb-res a{display:block;padding:7px 12px;color:inherit;text-decoration:none;border-bottom:1px solid #eee;font-size:14px}#lb-res a:hover{background:#f6f1f3}' +
    '#lb-res small{color:#777}#lb-res a.none{color:#b42318;cursor:default}' +
    '.la-chips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 12px}.la-chips button{font:inherit;font-size:13px;border-radius:999px;border:1px solid var(--line,#ccc);background:none;color:inherit;padding:3px 11px;cursor:pointer}' +
    '.la-chips button[aria-pressed=true]{background:#1f1a1c;color:#fff;border-color:#1f1a1c}' +
    'body.la-hide article.card.la-done{display:none}article.card.la-filtered{display:none}' +
    '.pick.la-noreply{border-style:dashed}';
  document.head.appendChild(st);
  const x = document.createElement('div'); x.className = 'lb-x';
  x.innerHTML = '<span class="lb-n"></span><label><input type="checkbox" class="lb-hide"> Hide logged</label>' +
    '<span style="position:relative"><input type="search" class="lb-q" placeholder="Find creator: name, @handle, email"><div id="lb-res" hidden></div></span>';
  bar.appendChild(x);
  let logged = [];
  const live = () => logged.filter(r => !r.undone);
  const showN = () => { $('.lb-n', x).textContent = 'Logged today: ' + Math.max(getN(), live().length) + ' ▾'; };
  showN();
  const lst = document.createElement('style');
  lst.textContent = '#localbar .lb-n{cursor:pointer;border:1px solid #fff;border-radius:999px;padding:3px 12px}' +
    '#lb-logged{position:fixed;top:44px;right:16px;z-index:60;background:#fff;color:#1f1a1c;border:1px solid #ccc;border-radius:10px;min-width:340px;max-width:92vw;max-height:60vh;overflow:auto;box-shadow:0 6px 24px rgba(0,0,0,.2);font:14px system-ui,sans-serif}' +
    '#lb-logged h4{margin:0;padding:9px 12px;font-size:14px;border-bottom:1px solid #eee}#lb-logged .lg-row{display:flex;gap:8px;align-items:center;padding:7px 12px;border-bottom:1px solid #eee}' +
    '#lb-logged .lg-row span{flex:1}#lb-logged small{color:#777}#lb-logged .lg-row button{font:inherit;font-size:13px;border-radius:999px;border:1px solid #1f1a1c;background:#fff;color:#1f1a1c;padding:2px 12px;cursor:pointer}' +
    '#lb-logged .lg-row button:disabled{opacity:.5;cursor:default}#lb-logged .lg-msg{padding:7px 12px;font-size:13px}#lb-logged .lg-none{padding:10px 12px;color:#777}';
  document.head.appendChild(lst);
  const lp = document.createElement('div'); lp.id = 'lb-logged'; lp.hidden = true; document.body.appendChild(lp);
  const hhmm = s => { try { return new Date(s).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }); } catch (e) { return ''; } };
  function drawLogged() {
    lp.innerHTML = '<h4>Logged today in this app</h4>';
    if (!logged.length) { const n = document.createElement('div'); n.className = 'lg-none'; n.textContent = 'Nothing logged in the app yet today (cards logged by Claude are not listed).'; lp.appendChild(n); return; }
    logged.forEach(r => {
      const row = document.createElement('div'); row.className = 'lg-row'; row.dataset.id = r.id;
      const sp = document.createElement('span'); const b = document.createElement('b'); b.textContent = r.name; sp.appendChild(b);
      const vl = { same: ' · sent text checked in Saral ✓', edited: ' · edited in Saral: real text saved', own: ' · real text saved from Saral', no_new_email: ' · not verified in Saral', read_failed: ' · not verified in Saral' };
      const sm = document.createElement('small'); sm.textContent = ' · ' + r.how + ' · ' + hhmm(r.at) + (r.undone ? '' : (vl[r.verify] || '')); sp.appendChild(sm); row.appendChild(sp);
      const u = document.createElement('button'); u.type = 'button'; u.textContent = r.undone ? 'Undone' : 'Undo'; u.disabled = !!r.undone; row.appendChild(u);
      u.addEventListener('click', async () => {
        u.disabled = true;
        let m = row.nextElementSibling; if (!m || !m.classList.contains('lg-msg')) { m = document.createElement('div'); m.className = 'lg-msg'; row.after(m); }
        const ok = await window.__laUndoLog(r.id, r.name, (t, good) => { m.textContent = t; m.style.color = good ? '#1a7f37' : '#b42318'; });
        if (!ok) u.disabled = false;
      });
      lp.appendChild(row);
    });
  }
  async function loadLogged() {
    try { const d = await (await fetch('/api/logged', { cache: 'no-store' })).json(); logged = Array.isArray(d) ? d : []; } catch (e) { logged = []; }
    showN(); if (!lp.hidden) drawLogged();
  }
  window.__laLoggedRefresh = loadLogged;
  let openedAt = 0;      // the click that opens the list (e.g. on a notification) must not close it again
  window.__laOpenLogged = () => { openedAt = Date.now(); lp.hidden = false; drawLogged(); loadLogged(); };
  $('.lb-n', x).title = 'Show today\'s logs · undo one logged by mistake';
  $('.lb-n', x).addEventListener('click', ev => { ev.stopPropagation(); if (lp.hidden) window.__laOpenLogged(); else lp.hidden = true; });
  document.addEventListener('click', ev => { if (!lp.hidden && Date.now() - openedAt > 300 && !lp.contains(ev.target) && !ev.target.closest('.lb-n')) lp.hidden = true; });
  loadLogged();
  new MutationObserver(ms => ms.forEach(m => {
    const t = m.target;
    if (m.attributeName === 'class' && t.classList && t.classList.contains('la-done') && t.dataset.laDone === '1' && !t.dataset.laCounted) {
      t.dataset.laCounted = '1'; try { localStorage.setItem(LK, String(getN() + 1)); } catch (e) {} showN();
    }
  })).observe(document.body, { subtree: true, attributes: true, attributeFilter: ['class'] });
  const hide = $('.lb-hide', x);
  try { hide.checked = localStorage.getItem('la:hide') === '1'; } catch (e) {}
  const applyHide = () => { document.body.classList.toggle('la-hide', hide.checked); try { localStorage.setItem('la:hide', hide.checked ? '1' : '0'); } catch (e) {} };
  hide.addEventListener('change', applyHide); applyHide();
  const q = $('.lb-q', x), res = $('#lb-res', x);
  const cardInfo = c => {
    const name = ($('h3', c) || {}).textContent || '', handle = ($('.num', c) || {}).textContent || '';
    const sec = c.closest('section[id]');
    const tab = sec && document.querySelector('.ptabs button[data-t="' + sec.id + '"]') ? sec.id : 'queue';
    return { name, handle, tab, text: (name + ' ' + handle + ' ' + (c.dataset.h || '') + ' ' + c.textContent.slice(0, 600)).toLowerCase() };
  };
  // Card search (24 Nov): search by email in the search bar jumps to that card;
  // email, @handle, name or Creator ID (C123), case-insensitive, partial OK. Enter = go to the best match.
  q.placeholder = 'Find card: email, @handle, name, C123';
  let hits = [];
  function draw() {
    const raw = q.value.trim();
    if (raw.length < 2) { res.hidden = true; hits = []; return; }
    hits = window.__laFindCards ? window.__laFindCards(raw) : [];
    res.innerHTML = '';
    if (!hits.length) { const a = document.createElement('a'); a.className = 'none'; a.textContent = 'No card for ' + raw; res.appendChild(a); }
    hits.slice(0, 20).forEach(c => {
      const i = window.__laCardInfo(c);
      const a = document.createElement('a'); a.href = '#'; a.innerHTML = '<b></b> <span></span> <small></small>';
      a.children[0].textContent = i.name || i.handle || c.id; a.children[1].textContent = '· ' + (i.handle || '');
      a.children[2].textContent = '· ' + i.tabName + (i.email ? ' · ' + i.email : '');
      a.addEventListener('click', ev => { ev.preventDefault(); res.hidden = true; window.__laJumpCard(c); });
      res.appendChild(a);
    });
    if (hits.length > 20) { const a = document.createElement('a'); a.className = 'none'; a.textContent = '+' + (hits.length - 20) + ' more: type more of the email'; res.appendChild(a); }
    res.hidden = false;
  }
  q.addEventListener('input', draw);
  q.addEventListener('focus', () => { if (q.value.trim().length >= 2) draw(); });
  q.addEventListener('keydown', ev => {
    if (ev.key === 'Escape') { res.hidden = true; return; }
    if (ev.key !== 'Enter') return;
    ev.preventDefault(); draw();
    if (hits.length) { res.hidden = true; window.__laJumpCard(hits[0]); }
  });
  document.addEventListener('click', ev => { if (!x.contains(ev.target)) res.hidden = true; });
  const firstChip = c => (($('header .tags .chip', c) || {}).textContent || 'Other').trim();
  $$('section[id]').forEach(sec => {
    const cards = $$(':scope > article.card[id]', sec);
    if (cards.length < 3) return;
    const groups = new Map();
    cards.forEach(c => { const k = firstChip(c); groups.set(k, (groups.get(k) || 0) + 1); });
    const filters = [['All', () => true, cards.length]];
    [...groups.entries()].sort((a, b) => b[1] - a[1]).forEach(e => filters.push([e[0], c => firstChip(c) === e[0], e[1]]));
    [['New activity', c => !!$('.stamp.chg', c) || c.dataset.laStale === '1'],
     ['Has checks', c => !!$('header .chip.warn', c) || !!$('.checks', c)]].forEach(e => {
      const n = cards.filter(e[1]).length; if (n) filters.push([e[0], e[1], n]);
    });
    if (filters.length < 3) return;
    const box = document.createElement('div'); box.className = 'la-chips';
    filters.forEach((f, i) => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = f[0] + ' (' + f[2] + ')'; b.setAttribute('aria-pressed', i ? 'false' : 'true');
      b.addEventListener('click', () => {
        $$('button', box).forEach(o => o.setAttribute('aria-pressed', o === b ? 'true' : 'false'));
        cards.forEach(c => c.classList.toggle('la-filtered', !f[1](c)));
      });
      box.appendChild(b);
    });
    const anchor = $(':scope > .stbar', sec) || $(':scope > .vnote', sec) || $(':scope > h2', sec);
    if (anchor) anchor.after(box); else sec.prepend(box);
  });
  $$('article.card[id]').forEach(c => {
    if (c.closest('#archlist')) return;          // 27 Nov (the user): on EVERY open card, not only "reply owed"
    const picks = $('form.fb .picks', c); if (!picks || $('.la-noreply', picks)) return;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'la-noreply-btn'; b.textContent = 'No reply needed';
    b.className = 'pick la-noreply';
    b.addEventListener('click', async ev => {
      ev.preventDefault(); ev.stopImmediatePropagation();
      const f = c.querySelector('form.fb'), B = window.__laBtn;
      if (B && !B.begin(b, c, 'Sending…')) return;          // feedback on the button + no double send
      const Q = window.__laQuick; if (Q) Q.collapse(c, 'No reply needed · archiving…');
      let r;
      try { r = await (await fetch('/api/queue', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'no_reply_needed', id: c.id, who: f ? f.dataset.who : '', text: 'No reply needed (e.g. thank-you only)' }) })).json(); }
      catch (e) { r = { ok: false }; }
      if (r.ok && r.archived) {                             // archived by the server right away (the user 17 Nov): goes like after Sent
        if (B) B.finish(b, c, true, 'Archived ✓', 'all');
        if (window.__laArchiveAway) window.__laArchiveAway(c, r.msg || 'No reply needed: archived.', false); else c.classList.add('la-done');
        return;
      }
      if (Q) { if (r.ok) { const l = c.querySelector(':scope > .la-line'); if (l) l.textContent = '✓ No reply needed · queued for Claude'; } else Q.reopen(c); }
      if (B) B.finish(b, c, !!r.ok, r.ok ? 'Sent to Claude ✓' : 'Not sent · try again', r.ok ? 'picks' : '');
      let n = c.querySelector('.la-note'); if (!n) { n = document.createElement('span'); n.className = 'la-note'; (c.querySelector('form.fb .fbrow') || c).appendChild(n); }
      n.textContent = r.ok ? 'Queued: Claude archives it as "no reply needed".' : 'Not queued: ' + (r.error || r.msg || 'local server not reachable.'); n.className = 'la-note ' + (r.ok ? 'ok' : 'bad');
      if (r.ok) c.classList.add('la-done');
    }, true);
    picks.appendChild(b);
  });
})();

// ---- Affiliate tab: "To confirm" (the user 15 Nov). After Onboarded, Saral stages aren't reliable: Claude guesses each
// creator's affiliate status from the conversation and asks here when it differs from our records. Answers update creators.csv.
(function () {
  const st = document.createElement('style');
  st.textContent = '.la-conf{margin:10px 0 18px;padding:12px 14px;border:2px solid #7c3aed;border-radius:12px;background:#f5f3ff;color:#2e1065}' +
    '.la-conf h3{font-size:16px;margin:0 0 4px}.la-conf .lead{font-size:13px;margin:0 0 8px}' +
    '.la-conf .row{padding:10px 0;border-top:1px solid #ddd6fe}.la-conf .nm{font-weight:700}.la-conf .meta{font-size:13px;color:#5b21b6}' +
    '.la-conf .qq{margin:4px 0}.la-conf .her{font-size:13px;font-style:italic;color:#4c1d95;margin:2px 0 6px}' +
    '.la-conf .btns{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.la-conf button{font:inherit;font-size:13px;border-radius:999px;border:1px solid #7c3aed;background:#fff;color:#5b21b6;padding:4px 11px;cursor:pointer}' +
    '.la-conf button.g{background:#7c3aed;color:#fff}.la-conf input{font:inherit;font-size:13px;border:1px solid #c4b5fd;border-radius:8px;padding:4px 8px;min-width:200px;flex:1}' +
    '.la-conf .s{font-size:13px;margin-top:4px}.la-conf a{color:#5b21b6}' +
    '@media (prefers-color-scheme: dark){.la-conf{background:#1e1636;color:#e9e3ff;border-color:#8b5cf6}.la-conf .meta,.la-conf .her{color:#c4b5fd}.la-conf input{background:#120d22;color:#eee}}';
  document.head.appendChild(st);
  const OPTS = [['joined', 'Yes, she joined', 'g'], ['invited', 'Invited, not accepted yet', ''], ['active', 'Active (selling)', ''], ['declined', 'Declined', ''], ['not_invited', 'Not invited', '']];
  async function render() {
    try { await window.__laStageTabsReady; } catch (e) {}
    const sec = document.getElementById('st-amb'); if (!sec) return;
    let d; try { d = await (await fetch('/api/affiliate_questions', { cache: 'no-store' })).json(); } catch (e) { return; }
    let box = sec.querySelector(':scope > .la-conf'); if (box) box.remove();
    const items = d.items || [];
    const btn = document.querySelector('.ptabs button[data-t="st-amb"]');
    if (btn) btn.textContent = btn.textContent.replace(/ · \d+ to confirm$/, '') + (items.length ? ' · ' + items.length + ' to confirm' : '');
    if (!items.length) { if (window.__laAnrPlaced) window.__laAnrPlaced(); return; }
    box = document.createElement('div'); box.className = 'la-conf'; box.dataset.sub = 'To confirm';
    box.innerHTML = '<h3></h3><p class="lead">After Onboarded, Saral stages are often wrong, so I read each conversation and guessed. Where my guess differs from our records, please confirm. Your answer updates our creator list (nothing changes in Saral).</p>';
    box.querySelector('h3').textContent = 'To confirm: affiliate status (' + items.length + ')';
    items.forEach(x => {
      const r = document.createElement('div'); r.className = 'row';
      r.innerHTML = '<div><span class="nm"></span> <span class="meta"></span></div><div class="qq"></div><div class="her"></div>' +
        '<div class="btns"></div><div class="s"></div>';
      r.querySelector('.nm').textContent = x.name + (x.handle ? ' (@' + x.handle + ')' : '');
      r.querySelector('.meta').textContent = '· ours: ' + (x.csv_status || '—') + ' · Saral: ' + (x.saral_stage || '—') + (x.stale ? ' · conversation may be out of date' : '');
      r.querySelector('.qq').textContent = x.q;
      if (x.quote) r.querySelector('.her').textContent = 'Her reply: "' + x.quote + '"'; else r.querySelector('.her').remove();
      const bs = r.querySelector('.btns');
      const note = document.createElement('input'); note.placeholder = 'Note for Claude (optional)';
      OPTS.forEach(([v, l, cls]) => {
        const b = document.createElement('button'); b.type = 'button'; b.textContent = l; if (cls) b.className = cls;
        b.addEventListener('click', async () => {
          bs.querySelectorAll('button').forEach(o => o.disabled = true);
          let res; try { res = await (await fetch('/api/affiliate_answer', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: x.email, answer: v, note: note.value }) })).json(); } catch (e) { res = { ok: false, msg: 'Local server not reachable.' }; }
          r.querySelector('.s').textContent = res.msg || (res.ok ? 'Saved' : 'Failed');
          if (res.ok) setTimeout(render, 1500); else bs.querySelectorAll('button').forEach(o => o.disabled = false);
        });
        bs.appendChild(b);
      });
      if (x.thread_id) { const a = document.createElement('a'); a.href = 'https://app.getsaral.com/dashboard/inbox?threadId=' + x.thread_id; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'Saral thread'; bs.appendChild(a); }
      bs.appendChild(note);
      box.appendChild(r);
    });
    const anchor = sec.querySelector(':scope > .la-sub'); if (anchor) anchor.after(box); else sec.appendChild(box);
    if (window.__laAnrPlaced) window.__laAnrPlaced();
  }
  window.__laAffConfirm = render;
  render();
})();

// "Check this one" progress styles
(function () { const st = document.createElement('style');
  st.textContent = '.stamp .stone.la-busy{background:#7c3aed;color:#fff;border-color:#7c3aed;cursor:progress;animation:laPulse 1.2s ease-in-out infinite}' +
    '@keyframes laPulse{50%{opacity:.6}}.la-onest{font-size:13px;font-weight:600;color:#5b21b6}.la-onest.ok{color:#1a7f37}.la-onest.chg{color:#b42318}.la-onest.bad{color:#b42318}' +
    '.stamp .stone:disabled{cursor:default}';
  document.head.appendChild(st); })();

// "Write personalization" (the user 16 Nov): asks the Personalization window for personal-line options for THIS creator.
// The request goes to queue/personalize_requests.jsonl (never the main chat's queue), by creator ID, never a handle.
(function () {
  'use strict';
  const st = document.createElement('style');
  st.textContent = '.la-pers{margin:8px 0;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;font-size:13px}' +
    '.la-pers button{font:inherit;font-weight:600;border-radius:999px;border:1px solid #7c3aed;background:#fff;color:#5b21b6;padding:3px 12px;cursor:pointer}' +
    '.la-pers button:disabled{cursor:default}.la-pers button.la-busy{background:#1f1a1c;color:#fff;border-color:#1f1a1c;cursor:progress}' +
    '.la-pers button.la-ok{background:#1a7f37;color:#fff;border-color:#1a7f37}.la-pers button.la-bad{background:#b42318;color:#fff;border-color:#b42318}' +
    '.la-pers .la-pst{font-weight:600;color:#5b21b6}.la-pers .la-pst.bad{color:#b42318}.la-pers .la-pst.ok{color:#1a7f37}';
  document.head.appendChild(st);
  const LABEL = 'Write personalization';
  const hhmm = at => String(at || '').slice(11, 16);
  let pending = {}, seen = new Set();
  const cards = () => [...document.querySelectorAll('article.card[id][data-cid]')].filter(c => !c.closest('#archlist'));
  function row(card) {
    let r = card.querySelector(':scope > .la-pers');
    if (r) return r;
    r = document.createElement('div'); r.className = 'la-pers';
    r.innerHTML = '<button type="button" class="la-persbtn"></button><span class="la-pst" role="status"></span>';
    r.querySelector('button').textContent = LABEL;
    const at = card.querySelector(':scope > .popts') || card.querySelector(':scope > .links') || card.querySelector(':scope > header');
    at.after(r);
    return r;
  }
  function show(card) {
    const r = row(card), b = r.querySelector('button'), s = r.querySelector('.la-pst'), at = pending[card.dataset.cid];
    if (b.classList.contains('la-busy')) return;
    if (at) {
      seen.add(card.dataset.cid);
      b.disabled = true; b.textContent = 'Sent to Personalization ✓'; b.className = 'la-persbtn la-ok';
      s.textContent = 'Personalization requested ' + hhmm(at); s.className = 'la-pst';
    } else if (seen.has(card.dataset.cid)) {                 // it was pending on this page and now isn't: options arrived
      b.disabled = false; b.textContent = 'Load them'; b.className = 'la-persbtn'; b.dataset.load = '1';
      s.textContent = 'Personal-line options are ready'; s.className = 'la-pst ok';
    } else if (!b.dataset.load) {
      b.disabled = false; b.textContent = LABEL; b.className = 'la-persbtn';
      if (!s.classList.contains('bad')) s.textContent = '';
    }
  }
  async function load() {
    try { pending = await (await fetch('/api/personalize_pending', { cache: 'no-store' })).json() || {}; } catch (e) { return; }
    cards().forEach(show);
  }
  cards().forEach(c => row(c));
  document.addEventListener('click', async ev => {
    const b = ev.target.closest('.la-pers button'); if (!b) return;
    ev.preventDefault(); ev.stopPropagation();
    const card = b.closest('article.card'); if (!card) return;
    if (b.dataset.load) { try { sessionStorage.setItem('la:a', card.id); sessionStorage.setItem('la:y', String(scrollY)); } catch (e) {} location.reload(); return; }
    if (b.disabled || b.classList.contains('la-busy')) return;
    const s = b.parentNode.querySelector('.la-pst');
    b.disabled = true; b.className = 'la-persbtn la-busy'; b.textContent = 'Sending…'; s.textContent = ''; s.className = 'la-pst';
    const f = card.querySelector('form.fb');
    let res;
    try {
      const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 30000);
      res = await (await fetch('/api/personalize', { method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: ctl.signal,
        body: JSON.stringify({ creator_id: card.dataset.cid, email: card.dataset.email || '', card_id: card.id, who: f ? f.dataset.who : '' }) })).json();
      clearTimeout(t);
    } catch (e) { res = { ok: false, error: 'App not reachable: nothing was requested. Click again once it is back.' }; }
    b.classList.remove('la-busy');
    if (res.ok) {
      pending[card.dataset.cid] = res.at || new Date().toISOString();
      show(card);
      if (res.already) s.textContent = res.msg;
    } else {
      b.disabled = false; b.className = 'la-persbtn la-bad'; b.textContent = 'Not sent · try again';
      s.textContent = res.error || res.msg || 'No answer from the app'; s.className = 'la-pst bad';
      setTimeout(() => { if (b.classList.contains('la-bad')) { b.className = 'la-persbtn'; b.textContent = LABEL; } }, 6000);
    }
  }, true);
  window.__laPersLoad = load;
  load(); setInterval(load, 15000);
})();

// ---- "Claude is paused" bar (the user 17 Nov): queued work waits silently when the main chat isn't watching ----
// Server: /api/checklog -> pending (requests not marked done) + claude {paused, age_min, watching} from heartbeat.py.
(function () {
  'use strict';
  const st = document.createElement('style');
  st.textContent = '#la-paused{flex-basis:100%;background:#fde047;color:#3a2a00;border-radius:8px;padding:6px 12px;font-weight:600}' +
    '#la-paused-toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:9999;max-width:560px;background:#fde047;color:#3a2a00;' +
    'border:1px solid #ca8a04;border-radius:10px;padding:10px 16px;font:600 14px system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.2)}';
  document.head.appendChild(st);
  const bar = document.createElement('div'); bar.id = 'la-paused'; bar.hidden = true;
  const host = document.getElementById('localbar');
  if (host) host.appendChild(bar); else document.body.prepend(bar);
  const realFetch = window.fetch.bind(window);
  let last = null;                                     // {count, watching}
  const label = r => (window.__laActName ? window.__laActName(r.action) : r.action.replace(/_/g, ' ')) + ((r.names && r.names.length) ? ' · ' + r.names.join(', ') : r.who ? ' · ' + r.who : '');
  async function check() {
    let d; try { d = await (await realFetch('/api/checklog', { cache: 'no-store' })).json(); } catch (e) { return last; }
    const pend = d.pending || [], c = d.claude || {}, watching = !!c.watching;
    if (pend.length && !watching) {
      const why = c.paused ? '' : c.age_min == null ? ' (no heartbeat yet)' : ' (no heartbeat for ' + Math.round(c.age_min) + ' min)';
      bar.textContent = 'Claude is paused' + why + ' — ' + pend.length + ' request' + (pend.length === 1 ? '' : 's') + ' waiting: ' +
        pend.slice(0, 6).map(label).join('; ') + (pend.length > 6 ? '; +' + (pend.length - 6) + ' more' : '');
      bar.title = pend.map(label).join('\n');
      bar.hidden = false;
    } else bar.hidden = true;
    last = { count: pend.length, watching };
    return last;
  }
  let toastTimer;
  function toast(t) {
    let el = document.getElementById('la-paused-toast');
    if (!el) { el = document.createElement('div'); el.id = 'la-paused-toast'; el.setAttribute('role', 'status'); document.body.appendChild(el); }
    el.textContent = t; el.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, 9000);
  }
  // any POST to the local API that adds a request while Claude isn't watching -> say it's waiting for Claude
  window.fetch = async function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const isPost = init && /post/i.test(init.method || '');
    if (!isPost || !/^\/api\//.test(url.replace(location.origin, ''))) return realFetch(input, init);
    const before = last ? last.count : null;
    const res = await realFetch(input, init);
    setTimeout(async () => {
      const now = await check();
      if (now && before != null && now.count > before && !now.watching)
        toast('Queued, but Claude is paused: this waits until the Claude chat is back (' + now.count + ' waiting).');
    }, 300);
    return res;
  };
  window.__laClaudeCheck = check;
  check(); setInterval(check, 15000);
})();

// ---- Fill (the user 19 Nov): a "Fill" button next to every Copy. Takes EXACTLY what Copy would copy (the same click handlers
// run; only the clipboard write is caught), plus her email + Saral thread link, and hands it to the separate
// "Gloot Saral Fill" Chrome extension (memory only). The extension opens her thread, checks the email, clicks Reply and
// fills the empty reply box. Nothing is sent: The user reviews and presses Send in Saral himself. Copy and Sent are unchanged.
(function () {
  'use strict';
  const THREAD = 'a[href^="https://app.getsaral.com/dashboard/inbox?threadId="]';
  const st = document.createElement('style');
  st.textContent = '.draftwrap > .gsfill{position:absolute;top:32px;font:600 13px var(--body,system-ui);background:var(--bg,#fff);color:var(--accent,#1f1a1c);' +
    'border:1.5px solid var(--accent,#1f1a1c);border-radius:7px;padding:5px 10px;cursor:pointer}' +
    '.draftwrap > .gsfill:disabled{opacity:.45;cursor:not-allowed}' +
    '.draftwrap > .gsfill-st{display:block;margin-top:6px;font-size:13px;font-weight:600}.gsfill-st.ok{color:#1a7f37}.gsfill-st.bad{color:#b42318}' +
    '@media (max-width:520px){.draftwrap > .gsfill{position:static;margin:8px 0 0 8px}}';
  document.head.appendChild(st);

  const emailOf = card => { const s = card.querySelector('.stone[data-m]'); return (card.dataset.email || (s ? s.dataset.m : '') || '').trim().toLowerCase(); };
  const threadOf = card => { const a = card.querySelector(':scope > .links ' + THREAD) || card.querySelector(THREAD); return a ? a.getAttribute('href') : ''; };

  // what Copy puts on the clipboard: click the real Copy button with the clipboard calls caught (nothing reaches the clipboard)
  async function copyPayload(cp) {
    let html = '', text = '', hit = false;
    const waits = [], d = document, cb = navigator.clipboard;
    const take = () => { const s = getSelection(); const a = d.activeElement;
      if (a && /^(TEXTAREA|INPUT)$/.test(a.tagName)) { text = a.value.slice(a.selectionStart, a.selectionEnd); return; }
      if (s && s.rangeCount) { const box = d.createElement('div'); box.appendChild(s.getRangeAt(0).cloneContents()); html = box.innerHTML; text = s.toString(); } };
    d.execCommand = function (cmd) { if (String(cmd).toLowerCase() === 'copy') { hit = true; take(); return true; } return Document.prototype.execCommand.apply(d, arguments); };
    if (cb) {
      cb.write = items => { hit = true; for (const it of items || []) {
        if (it.types.includes('text/html')) waits.push(it.getType('text/html').then(b => b.text()).then(h => { html = h; }));
        if (it.types.includes('text/plain')) waits.push(it.getType('text/plain').then(b => b.text()).then(t => { text = t; })); }
        return Promise.resolve(); };
      cb.writeText = t => { hit = true; text = String(t); return Promise.resolve(); };
    }
    const label = cp.textContent;
    window.__gsFillCapture = true;
    try { cp.click(); }
    finally { delete d.execCommand; if (cb) { delete cb.write; delete cb.writeText; } window.__gsFillCapture = false; }
    await Promise.all(waits).catch(() => {});
    setTimeout(() => { cp.textContent = label; }, 0); setTimeout(() => { cp.textContent = label; }, 60);   // no "Copied" when only Filling
    if (!hit) return null;
    if (!text) text = cp.dataset.src || '';
    if (!html) html = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    return { html: normHtml(html), text };
  }
  // line breaks as <br> (the editor in Saral would otherwise join the lines); links and text untouched
  function normHtml(h) {
    const box = document.createElement('div'); box.innerHTML = h;
    const tw = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), nodes = [];
    for (let n = tw.nextNode(); n; n = tw.nextNode()) if (n.nodeValue.includes('\n')) nodes.push(n);
    nodes.forEach(n => { const f = document.createDocumentFragment();
      n.nodeValue.split('\n').forEach((p, i) => { if (i) f.appendChild(document.createElement('br')); if (p) f.appendChild(document.createTextNode(p)); }); n.replaceWith(f); });
    box.querySelectorAll('[style]').forEach(e => e.removeAttribute('style'));
    box.querySelectorAll('a[class]').forEach(a => a.removeAttribute('class'));
    return box.innerHTML;
  }
  window.__gsFillPayload = copyPayload;             // used by the tests

  function say(bx, msg, ok) {
    let s = bx.querySelector(':scope > .gsfill-st');
    if (!s) { s = document.createElement('span'); s.className = 'gsfill-st'; s.setAttribute('role', 'status'); bx.appendChild(s); }
    s.textContent = msg; s.className = 'gsfill-st ' + (ok ? 'ok' : 'bad');
  }
  let seq = 0;
  async function fill(btn) {
    const bx = btn.closest('.draftwrap'), card = btn.closest('article.card'), cp = bx && bx.querySelector(':scope > .copy');
    if (!cp || !card) return;
    const email = emailOf(card), url = threadOf(card);
    if (!url) return say(bx, 'No Saral thread link on this card: use Copy.', false);
    if (!email) return say(bx, 'No creator email on this card, so the thread can\'t be checked: use Copy.', false);
    if (document.documentElement.dataset.gsFill !== '1')
      return say(bx, 'The "Gloot Saral Fill" extension is not on: chrome://extensions, Load unpacked (or reload it), then reload this page.', false);
    if ((card.querySelector('.stamp.chg') || card.dataset.laStale === '1') && !confirm('She has new activity after this draft was written. Fill it anyway?')) return;
    const p = await copyPayload(cp);
    if (!p || !p.text.trim()) return say(bx, 'Could not read the draft text: use Copy.', false);
    const id = 'f' + (++seq) + '-' + Date.now();
    const who = ((card.querySelector('header h3') || {}).textContent || '').trim();
    const ack = new Promise(r => {
      const on = ev => { if (ev.source === window && ev.data && ev.data.__gsFillAck && ev.data.id === id) { window.removeEventListener('message', on); r(ev.data); } };
      window.addEventListener('message', on); setTimeout(() => { window.removeEventListener('message', on); r(null); }, 4000);
    });
    btn.disabled = true;
    window.postMessage({ __gsFill: 'set', id, p: { html: p.html, text: p.text, email, url, who } }, location.origin);
    const a = await ack;
    btn.disabled = false;
    if (!a) return say(bx, 'The Fill extension did not answer: reload it in chrome://extensions, then reload this page.', false);
    say(bx, a.ok ? (a.msg || 'Opened her Saral thread.') + ' It checks her email, clicks Reply and fills the box. You press Send.' : 'Not filled: ' + a.msg, a.ok);
  }

  function addButtons() {
    document.querySelectorAll('article.card .draftwrap > .copy').forEach(cp => {
      const bx = cp.parentElement; if (bx.querySelector(':scope > .gsfill')) return;
      const b = document.createElement('button'); b.type = 'button'; b.className = 'gsfill'; b.textContent = 'Fill';
      b.title = 'Opens her Saral thread, clicks Reply and puts this exact text in the empty reply box. Never sends: you press Send.';
      const card = cp.closest('article.card');
      if (!threadOf(card)) { b.disabled = true; b.title = 'No Saral thread on this card'; }
      cp.after(b);
      const place = () => { b.style.right = (10 + cp.offsetWidth + 8) + 'px'; };
      place(); if (window.ResizeObserver) new ResizeObserver(place).observe(cp);
      b.addEventListener('click', ev => { ev.preventDefault(); ev.stopPropagation(); fill(b); });
    });
  }
  addButtons();
  setInterval(addButtons, 3000);
})();

// ---- Background draft worker status (24 Nov): "Write reply" and "Quick edit" start draft_worker.py at once.
// Shows its jobs (queue/worker_jobs.jsonl via /api/worker_jobs) under the Draft a reply box: "Drafting for …" /
// "Editing <name> option A…" while waiting/running; when a job ends: a toast (green done / red failed, failed stays until
// closed; the server also puts it in the bell and sends failed jobs to Claude) and the page checks for the new card at
// once (the existing auto-reload keeps his place). Quick edit gets an option picker (A/B/C) on cards with several options.
(function () {
  'use strict';
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const st = document.createElement('style');
  st.textContent = '.la-wk{display:flex;flex-direction:column;gap:3px;font-size:12.5px}.la-wk:empty{display:none}' +
    '.la-wk .j{display:flex;gap:6px;align-items:baseline}.la-wk .j.run b{color:#7c3aed}.la-wk .j.done b{color:#1a7f37}.la-wk .j.failed b,.la-wk .j.stale b{color:#b42318}' +
    '.la-wk .j small{color:#777}.la-wk .dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#7c3aed;animation:lawk 1s infinite alternate}' +
    '@keyframes lawk{from{opacity:.25}to{opacity:1}}' +
    '#la-wtoast{position:fixed;right:18px;bottom:18px;z-index:70;display:flex;flex-direction:column;gap:8px;max-width:min(440px,92vw)}' +
    '#la-wtoast .t{font:600 14px system-ui,sans-serif;padding:10px 14px;border-radius:12px;color:#fff;box-shadow:0 4px 14px rgba(0,0,0,.25);display:flex;gap:10px;align-items:flex-start}' +
    '#la-wtoast .t.done{background:#0f766e}#la-wtoast .t.failed{background:#b42318}#la-wtoast .t span{flex:1;white-space:pre-wrap}' +
    '#la-wtoast .t button{font:inherit;font-size:12px;border:1px solid #fff;border-radius:999px;background:none;color:#fff;padding:1px 9px;cursor:pointer}' +
    '.la-qbox{display:inline-flex;gap:4px;align-items:center;margin-right:6px;padding:2px;border-radius:9px;border:2px solid transparent}' +
    '.la-qbox .la-ql{font-size:12px;color:#777;margin-right:2px}' +
    '.la-qbox button.la-qb{font:600 13px system-ui,sans-serif;min-width:28px;padding:3px 8px;border-radius:7px;border:1px solid var(--line,#ccc);background:none;color:inherit;cursor:pointer}' +
    '.la-qbox button.la-qb[aria-pressed="true"]{background:#7c3aed;border-color:#7c3aed;color:#fff}' +
    '.la-qbox.need{border-color:#b42318}.la-qbox.need .la-ql{color:#b42318;font-weight:600}';
  document.head.appendChild(st);

  // Quick edit: which option to change (only on cards with 2+ options; one option = A, no picker)
  $$('article.card form.fb').forEach(f => {
    const card = f.closest('article.card');
    const letters = [...new Set($$('.draftwrap[data-box]', card).filter(w => w.closest('article.card') === card).map(w => w.dataset.box))];
    const q = f.querySelector('.fbrow button.send:not(.senddet)');
    if (letters.length < 2 || !q || f.querySelector('.la-qbox')) return;
    // toggle buttons A / B / C (24 Nov: separate buttons); chosen one highlighted, click it again = none
    const s = document.createElement('span'); s.className = 'la-qbox'; s.setAttribute('role', 'group'); s.setAttribute('aria-label', 'Option the Quick edit changes');
    s.title = 'Which option the Quick edit changes (Detailed ignores this)'; s.dataset.value = '';
    s.innerHTML = '<span class="la-ql">Option</span>';
    letters.forEach(l => { const b = document.createElement('button'); b.type = 'button'; b.className = 'la-qb'; b.textContent = l; b.dataset.box = l;
      b.setAttribute('aria-pressed', 'false'); b.title = 'Quick edit changes option ' + l; s.appendChild(b); });
    s.addEventListener('click', ev => { const b = ev.target.closest('button.la-qb'); if (!b) return; ev.preventDefault();
      const v = s.dataset.value === b.dataset.box ? '' : b.dataset.box; s.dataset.value = v;
      $$('button.la-qb', s).forEach(x => x.setAttribute('aria-pressed', String(x.dataset.box === v)));
      s.classList.remove('need'); const l = s.querySelector('.la-ql'); if (l) l.textContent = 'Option'; });
    q.before(s);
  });

  const host = document.querySelector('#la-check .la-draft') || document.getElementById('localbar');
  if (!host) return;
  const box = document.createElement('div'); box.className = 'la-wk'; box.setAttribute('role', 'status'); host.appendChild(box);
  const tw = document.createElement('div'); tw.id = 'la-wtoast'; document.body.appendChild(tw);
  const KEY = 'la:wk';
  let mem; try { mem = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (e) {}
  if (!mem || !mem.start) mem = { start: Date.now(), told: [] };
  const save = () => { try { sessionStorage.setItem(KEY, JSON.stringify(mem)); } catch (e) {} };
  save();
  const ms = s => { const t = Date.parse(s); return isNaN(t) ? 0 : t; };
  const secs = s => Math.max(0, Math.round((Date.now() - ms(s)) / 1000));
  function toast(kind, text, ref, job) {
    const t = document.createElement('div'); t.className = 't ' + kind;
    const sp = document.createElement('span'); sp.textContent = text; t.appendChild(sp);
    if (job && window.__laRetry) {     // Round 1: one click re-runs the failed job (nothing goes to the main chat)
      const rb = document.createElement('button'); rb.type = 'button'; rb.className = 'retry'; rb.textContent = 'Retry';
      rb.addEventListener('click', () => { rb.disabled = true; window.__laRetry(job, (ok, msg) => { sp.textContent = text + '\n' + msg; if (ok) setTimeout(() => t.remove(), 4000); else rb.disabled = false; }); });
      t.appendChild(rb); }
    if (ref && window.__laGoTo) {      // the user 24 Nov: jump straight to the drafted / edited card
      const g = document.createElement('button'); g.type = 'button'; g.className = 'go'; g.textContent = 'Go to card';
      g.addEventListener('click', () => { t.remove(); window.__laGoTo(ref); }); t.appendChild(g); }
    const x = document.createElement('button'); x.type = 'button'; x.textContent = 'Close'; x.addEventListener('click', () => t.remove()); t.appendChild(x);
    tw.appendChild(t);
    if (kind === 'done') setTimeout(() => t.remove(), 9000);            // failed stays until he closes it
  }
  let timer = null, fast = 0, last = [];
  async function poll() {
    clearTimeout(timer);
    let d; try { d = await (await fetch('/api/worker_jobs', { cache: 'no-store' })).json(); } catch (e) { timer = setTimeout(poll, 15000); return; }
    const jobs = d.jobs || []; last = jobs;
    const active = jobs.filter(j => j.status === 'waiting' || j.status === 'running');
    const ended = jobs.filter(j => (j.status === 'done' || j.status === 'failed') && ms(j.at) >= mem.start - 2000);
    box.innerHTML = '';
    active.forEach(j => {
      const r = document.createElement('div'); r.className = 'j run';
      r.innerHTML = '<span class="dot"></span><b></b><small></small>';
      r.querySelector('b').textContent = j.label + '…';
      if (j.note) r.title = 'Your notes: ' + j.note;
      const behind = j.status === 'waiting' && active.some(o => o !== j && o.status === 'running');
      r.querySelector('small').textContent = (behind ? 'waiting for the previous job · ' : j.status === 'waiting' ? 'starting · ' : '') + secs(j.start) + ' s';
      box.appendChild(r);
    });
    ended.filter(j => Date.now() - ms(j.at) < 10 * 60000).slice(0, 4).forEach(j => {
      const r = document.createElement('div'); r.className = 'j ' + j.status;
      r.innerHTML = '<b></b><small></small>';
      r.querySelector('b').textContent = (j.status === 'done' ? 'Done: ' : 'Failed: ') + j.label;
      r.querySelector('small').textContent = j.msg || '';
      if (j.status === 'failed' && !j.retried && window.__laRetry) {
        const rb = document.createElement('button'); rb.type = 'button'; rb.className = 'la-wretry'; rb.textContent = 'Retry';
        rb.style.cssText = 'font:600 11.5px system-ui,sans-serif;border:1px solid #b42318;background:#b42318;color:#fff;border-radius:999px;padding:0 8px;cursor:pointer';
        rb.addEventListener('click', () => { rb.disabled = true; window.__laRetry(j, (ok, msg) => { r.querySelector('small').textContent = msg; }); });
        r.appendChild(rb); }
      box.appendChild(r);
    });
    const news = ended.filter(j => !mem.told.includes(j.id));
    if (news.length) {
      news.forEach(j => {
        mem.told.push(j.id);
        const ref = { card: j.card || '', emails: j.kind === 'draft' || j.kind === 'followup' ? (j.args || []) : [], folder: j.kind === 'quick' ? (j.args || [])[0] : '',
          handle: j.kind === 'quick' ? String((j.args || [])[1] || '').split('__')[0] : '', text: (j.label || '') + ' ' + (j.msg || '') };
        if (j.status === 'done') toast('done', 'Done · ' + j.label + '\n' + (j.msg || ''), ref);
        else toast('failed', 'FAILED · ' + j.label + '\n' + (j.msg || 'no reason given') + '\nRetry it here, on the card or in Today.', null, j);
      });
      mem.told = mem.told.slice(-200); save();
      if (window.__laNotesLoad) window.__laNotesLoad();
      if (window.__laPoll) window.__laPoll();                   // page rebuilt by the worker -> in-place check -> auto-reload
    }
    if (fast > 0) fast--;
    timer = setTimeout(poll, active.length || fast ? 2500 : 15000);
  }
  window.__laWorkerPoll = () => { fast = 8; poll(); };
  window.__laWorkerJobs = () => last;
  window.__laWorkerToast = toast;      // test hook
  poll();
})();

// ---- Card finder + "Go to card" (24 Nov): used by the top-bar search, the worker toasts and the bell ----
// Finds open cards by email (data-email), @handle (data-h / header), name (h3) or Creator ID (data-cid / data-kid).
// Jump = open the card's stage tab, show all sub-stages if a chip hides it, scroll to it, highlight for a few seconds.
// A card not on the page yet (just drafted) -> reload once and jump after the reload.
(function () {
  'use strict';
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const norm = v => String(v || '').trim().toLowerCase();
  const hnorm = v => norm(v).replace(/^@/, '').replace(/[^a-z0-9]/g, '');
  const open = () => $$('main article.card[id]').filter(c => !c.closest('#archlist') && !c.classList.contains('la-removed') && c.dataset.laDone !== '1');
  function info(c) {
    const name = ((c.querySelector('header h3') || {}).textContent || '').trim();
    const handle = ((c.querySelector('header .num') || {}).textContent || (c.dataset.h ? '@' + c.dataset.h : '')).trim();
    const sec = c.closest('section[id]'), tb = sec && document.querySelector('.ptabs button[data-t="' + sec.id + '"]');
    const tabName = tb ? tb.textContent.replace(/\s*\(.*$/, '').trim() : (sec ? sec.id : '');
    return { name, handle, email: c.dataset.email || '', cid: c.dataset.cid || '', kid: c.dataset.kid || '', tab: sec ? sec.id : '', tabName };
  }
  window.__laCardInfo = info;
  function find(raw) {
    const v = norm(raw); if (!v) return [];
    const isId = /^[ck]\d+$/.test(v), hv = hnorm(v);
    const out = [];
    open().forEach(c => {
      const i = info(c), em = norm(i.email), cid = norm(i.cid), kid = norm(i.kid), h = hnorm(c.dataset.h || i.handle), nm = norm(i.name);
      let r = 0;
      if (isId) r = (cid === v || kid === v) ? 100 : 0;
      else if (em && em === v) r = 100;
      else if (em && em.includes(v)) r = 80;
      else if (h && hv && h === hv) r = 70;
      else if (h && hv.length >= 2 && h.includes(hv)) r = 60;
      else if (nm && nm.includes(v)) r = 50;
      if (r) out.push([r, c]);
    });
    return out.sort((a, b) => b[0] - a[0]).map(x => x[1]);
  }
  window.__laFindCards = find;
  function jump(c) {
    if (!c) return false;
    const sec = c.closest('section[id]');
    const tb = sec ? document.querySelector('.ptabs button[data-t="' + sec.id + '"]') : null;
    if (tb && tb.getAttribute('aria-selected') !== 'true') tb.click();
    if (sec && c.classList.contains('la-subhide')) { const all = sec.querySelector(':scope > .la-sub button'); if (all) all.click(); }
    c.classList.remove('la-subhide', 'la-filtered');
    setTimeout(() => {
      if (window.__laStick) window.__laStick(); c.scrollIntoView({ block: 'start' });
      c.style.outline = '3px solid #f0b45c'; c.style.outlineOffset = '2px'; c.dataset.laJumped = '1';
      setTimeout(() => { c.style.outline = ''; c.style.outlineOffset = ''; }, 3500);
    }, 200);
    return true;
  }
  window.__laJumpCard = jump;
  // a reference -> card: {card id, emails, folder + handle, text with an email or "(C123)"}
  const EMAIL = /[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,}/gi;
  function refOf(text) {
    const t = String(text || ''), ems = t.match(EMAIL) || [], ids = (t.match(/\b[CK]\d{2,}\b/g) || []);
    return ems.length || ids.length ? { emails: ems, ids } : null;
  }
  window.__laRefOf = refOf;
  const PRE = { recent_replies: 'r', conv_replies: 'v', followups: 'f', invites: 'p', to_review: 't' };
  function resolve(ref) {
    if (!ref) return null;
    if (typeof ref === 'string') ref = { text: ref };
    const all = open();
    if (ref.card) { const c = document.getElementById(ref.card); if (c && all.includes(c)) return c; }
    if (ref.folder && ref.handle) {
      const pre = PRE[ref.folder] || '';
      const c = all.find(x => hnorm(x.dataset.h) === hnorm(ref.handle) && (!pre || x.id.startsWith(pre + '-')));
      if (c) return c;
    }
    const t = refOf(ref.text) || { emails: [], ids: [] };
    for (const e of [...(ref.emails || []), ...t.emails]) { const c = all.find(x => norm(x.dataset.email) === norm(e)); if (c) return c; }
    for (const id of t.ids) { const c = all.find(x => norm(x.dataset.cid) === norm(id) || norm(x.dataset.kid) === norm(id)); if (c) return c; }
    if (ref.handle) { const c = all.find(x => hnorm(x.dataset.h) === hnorm(ref.handle)); if (c) return c; }
    return null;
  }
  window.__laResolveRef = resolve;
  function say(t) { const m = document.querySelector('#localbar .lb-msg'); if (m) { const o = m.textContent; m.textContent = t; setTimeout(() => { m.textContent = o; }, 7000); } }
  // goTo: jump now, or (card not on this page yet) reload once and jump after the reload
  window.__laGoTo = (ref, again) => {
    const c = resolve(ref);
    if (c) return jump(c);
    if (again) { say('No open card found for that notice (sent, archived, or not drafted yet).'); return false; }
    try { sessionStorage.setItem('la:goto', JSON.stringify({ ref, t: Date.now() })); } catch (e) {}
    say('Loading the new card…'); location.reload(); return false;
  };
  (async () => {
    let g = null; try { g = JSON.parse(sessionStorage.getItem('la:goto') || 'null'); sessionStorage.removeItem('la:goto'); } catch (e) {}
    if (!g || Date.now() - g.t > 120000) return;
    try { await window.__laStageTabsReady; } catch (e) {}
    setTimeout(() => window.__laGoTo(g.ref, true), 400);
  })();
})();
// Ready-made emails (24 Nov): one shared email copy (e.g. the apology for thank-you-only replies), shown at the top.
// Pinned, collapsible panel at the top. Text comes live from knowledge/templates/reply-blocks.json ("templates") via
// GET /api/templates, never hard-coded. Copy = same as the card Copy: text/html with the ideas-site URL as a "here" link,
// text/plain unchanged. Nothing is sent, saved or queued.
(function () {
  'use strict';
  const KEY = 'la-tpl-open2';                     // QA 27 Nov: closed by default (new key: the old one saved "open" for everyone); his choice is kept
  const esc = s => (s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const getOpen = () => { try { return localStorage.getItem(KEY) === '1'; } catch (e) { return false; } };
  const setOpen = v => { try { localStorage.setItem(KEY, v ? '1' : '0'); } catch (e) {} };
  const linkify = (h, cls) => window.idLink ? window.idLink(h, cls) : (window.idUrlLink ? window.idUrlLink(h, cls) : h);
  function copyHtml(html, plain) {
    const d = document.createElement('div'); d.contentEditable = 'true';
    d.style.cssText = 'position:fixed;left:-9999px;top:0;white-space:pre-wrap;font:14px Arial,sans-serif;color:#000;background:#fff';
    d.innerHTML = html.replace(/\n/g, '<br>'); document.body.appendChild(d);
    const r = document.createRange(); r.selectNodeContents(d);
    const on = e => { try { e.clipboardData.setData('text/html', '<div style="white-space:pre-wrap">' + html.replace(/\n/g, '<br>') + '</div>'); e.clipboardData.setData('text/plain', plain); e.preventDefault(); } catch (x) {} };
    document.addEventListener('copy', on, true);
    const s = getSelection(); s.removeAllRanges(); s.addRange(r); let ok = false; try { ok = document.execCommand('copy'); } catch (e) {}
    document.removeEventListener('copy', on, true); s.removeAllRanges(); d.remove(); return ok;
  }
  const st = document.createElement('style');
  st.textContent = '#la-tpl{margin:10px 0 12px;border:1px solid #d9cfd3;border-radius:10px;background:#fbf8f9;font:14px system-ui,sans-serif}' +
    '#la-tpl>summary{cursor:pointer;padding:7px 12px;font-weight:700;list-style:revert}#la-tpl .tp-n{font-weight:400;color:#6b5d63;margin-left:6px}' +
    '#la-tpl .tp{margin:0 12px 12px;padding:10px 12px;border:1px solid #e6dde1;border-radius:8px;background:#fff}' +
    '#la-tpl .tp h4{margin:0 0 6px;font-size:14px}#la-tpl .tp-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px}' +
    '#la-tpl .tp-row input{font:inherit;padding:3px 8px;border:1px solid #cbbfc4;border-radius:6px;width:160px}' +
    '#la-tpl .tp-row button{font:inherit;border-radius:999px;border:1px solid #1f1a1c;background:#1f1a1c;color:#fff;padding:3px 14px;cursor:pointer}' +
    '#la-tpl pre{margin:0;white-space:pre-wrap;font:14px/1.45 Arial,sans-serif;max-height:360px;overflow:auto}#la-tpl .tp-err{margin:0 12px 10px;color:#b42318}';
  document.head.appendChild(st);
  const box = document.createElement('details'); box.id = 'la-tpl'; box.open = false;   // the user 27 Nov: collapsed on every load
  box.innerHTML = '<summary>Ready-made emails<span class="tp-n"></span></summary>';
  box.addEventListener('toggle', () => setOpen(box.open));
  const main = document.querySelector('main'); if (!main) return;
  const intro = main.querySelector(':scope > .intro');
  if (intro) intro.appendChild(box); else main.prepend(box);   // inside .intro: the tab switchers hide every other child of <main>
  fetch('/api/templates', { cache: 'no-store' }).then(r => r.json()).then(list => {
    if (!Array.isArray(list)) throw new Error((list && list.error) || 'bad data');
    box.querySelector('.tp-n').textContent = '(' + list.length + ')';
    list.forEach(t => {
      const el = document.createElement('div'); el.className = 'tp'; el.dataset.key = t.key;
      el.innerHTML = '<h4></h4><div class="tp-row"><label>First name <input type="text" placeholder="lovely" autocomplete="off"></label>' +
        '<button type="button" class="tp-copy">Copy</button></div><pre></pre>';
      el.querySelector('h4').textContent = t.title;
      const inp = el.querySelector('input'), pre = el.querySelector('pre'), btn = el.querySelector('.tp-copy');
      const text = () => t.text.split('{first_name}').join(inp.value.trim() || 'lovely');
      const show = () => { pre.innerHTML = linkify(esc(text()), 'idl'); };
      inp.addEventListener('input', show); show();
      btn.addEventListener('click', () => {
        const plain = text(), html = linkify(esc(plain), '');
        btn.textContent = copyHtml(html, plain) ? 'Copied with link' : 'Copy failed';
        setTimeout(() => { btn.textContent = 'Copy'; }, 1800);
      });
      box.appendChild(el);
    });
  }).catch(e => { const p = document.createElement('p'); p.className = 'tp-err'; p.textContent = 'Could not load ready-made emails: ' + e.message; box.appendChild(p); });

  // Scripts (25 Nov): reusable paragraphs to paste into emails, grouped by "group".
  // Live from reply-blocks.json "scripts" via GET /api/scripts, never hard-coded. Same Copy as above. Nothing sent/queued.
  const SKEY = 'la-scr-open';
  const sGetOpen = () => { try { const v = localStorage.getItem(SKEY); return v === null ? true : v === '1'; } catch (e) { return true; } };
  const sSetOpen = v => { try { localStorage.setItem(SKEY, v ? '1' : '0'); } catch (e) {} };
  const st2 = document.createElement('style');
  st2.textContent = '#la-scr{margin:0 0 12px;border:1px solid #cfd6d9;border-radius:10px;background:#f7fafb;font:14px system-ui,sans-serif}' +
    '#la-scr>summary{cursor:pointer;padding:7px 12px;font-weight:700;list-style:revert}#la-scr .tp-n{font-weight:400;color:#5d666b;margin-left:6px}' +
    '#la-scr h3{margin:4px 12px 8px;font-size:13px;text-transform:uppercase;letter-spacing:.03em;color:#4a5358}' +
    '#la-scr .sc{margin:0 12px 10px;padding:8px 12px;border:1px solid #dde4e6;border-radius:8px;background:#fff}' +
    '#la-scr .sc-row{display:flex;gap:8px;align-items:center;justify-content:space-between;margin-bottom:6px}#la-scr .sc-row b{font-size:14px}' +
    '#la-scr .sc-row button{font:inherit;border-radius:999px;border:1px solid #1f1a1c;background:#1f1a1c;color:#fff;padding:3px 14px;cursor:pointer;flex:none}' +
    '#la-scr pre{margin:0;white-space:pre-wrap;font:14px/1.45 Arial,sans-serif;max-height:240px;overflow:auto}#la-scr .tp-err{margin:0 12px 10px;color:#b42318}';
  document.head.appendChild(st2);
  const sbox = document.createElement('details'); sbox.id = 'la-scr'; sbox.open = false;   // the user 27 Nov: collapsed on every load
  sbox.innerHTML = '<summary>Scripts (paragraphs to paste)<span class="tp-n"></span></summary>';
  sbox.addEventListener('toggle', () => sSetOpen(sbox.open));
  box.after(sbox);
  fetch('/api/scripts', { cache: 'no-store' }).then(r => r.json()).then(list => {
    if (!Array.isArray(list)) throw new Error((list && list.error) || 'bad data');
    sbox.querySelector('.tp-n').textContent = '(' + list.length + ')';
    const groups = new Map();
    list.forEach(s => { const g = s.group || 'Other'; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(s); });
    groups.forEach((items, g) => {
      const gw = document.createElement('div'); gw.className = 'sc-group'; gw.dataset.group = g;
      const h = document.createElement('h3'); h.textContent = g; gw.appendChild(h);
      items.forEach(s => {
        const el = document.createElement('div'); el.className = 'sc'; el.dataset.key = s.key;
        el.innerHTML = '<div class="sc-row"><b></b><button type="button" class="sc-copy">Copy</button></div><pre></pre>';
        el.querySelector('b').textContent = s.title;
        el.querySelector('pre').innerHTML = linkify(esc(s.text), 'idl');
        const btn = el.querySelector('.sc-copy');
        btn.addEventListener('click', () => {
          const plain = s.text, html = linkify(esc(plain), '');
          btn.textContent = copyHtml(html, plain) ? 'Copied' : 'Copy failed';
          setTimeout(() => { btn.textContent = 'Copy'; }, 1800);
        });
        gw.appendChild(el);
      });
      sbox.appendChild(gw);
    });
  }).catch(e => { const p = document.createElement('p'); p.className = 'tp-err'; p.textContent = 'Could not load scripts: ' + e.message; sbox.appendChild(p); });
})();
