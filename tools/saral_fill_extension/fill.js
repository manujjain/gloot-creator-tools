// Gloot Saral Fill (19 Nov). Separate from the "Gloot Saral helper" extension: own message keys (__gsFill*), own storage key.
// App side (127.0.0.1:8765 / localhost:8765): passes the draft from the card's Fill button to the extension's memory store.
// Saral side: when HER thread opens, checks the thread is with the card's creator email, clicks that thread's Reply button
// (the ONE click the user approved), and puts the draft in the reply box only if the box is empty. It NEVER clicks Send or
// anything else. The user reviews and presses Send himself.
(function () {
  if (window.__gsFillLoaded) return;
  window.__gsFillLoaded = true;
  const onSaral = location.hostname === 'app.getsaral.com';
  const send = m => new Promise(r => { try { chrome.runtime.sendMessage(m, x => { void chrome.runtime.lastError; r(x || {}); }); } catch (e) { r({ ok: false, msg: 'Extension was reloaded: reload this page.' }); } });

  // ---------------- app side ----------------
  if (!onSaral) {
    document.documentElement.dataset.gsFill = '1';            // lets the page know the extension is here
    window.addEventListener('message', async ev => {
      const d = ev.data;
      if (ev.source !== window || ev.origin !== location.origin || !d || d.__gsFill !== 'set') return;
      const res = await send({ type: 'gsfill-set', p: d.p || {} });
      window.postMessage({ __gsFillAck: true, id: d.id, ok: !!res.ok, msg: res.msg || (res.ok ? '' : 'The extension did not answer: reload it in chrome://extensions.') }, location.origin);
    });
    return;
  }

  // ---------------- Saral side ----------------
  const threads = {};                                          // threadId -> addresses in that thread (from fill_hook.js)
  window.addEventListener('message', ev => {
    const d = ev.data;
    if (ev.source !== window || !d || !d.__gsFillThread || !d.tid) return;
    threads[d.tid] = (threads[d.tid] || []).concat(d.addrs || []);
  });
  window.postMessage({ __gsFillReady: true }, location.origin);

  // note box (top centre, own shadow root so Saral's styles can't touch it)
  const host = document.createElement('div');
  host.style.cssText = 'position:fixed;top:14px;left:50%;transform:translateX(-50%);z-index:2147483647;display:none';
  const root = host.attachShadow({ mode: 'open' });
  root.innerHTML = '<style>.n{font:14px Arial,sans-serif;max-width:560px;padding:10px 14px 10px 14px;border-radius:10px;box-shadow:0 6px 20px rgba(0,0,0,.25);background:#1f1a1c;color:#fff;display:flex;gap:12px;align-items:flex-start}' +
    '.n.ok{background:#14532d}.n.bad{background:#7f1d1d}.n.warn{background:#854d0e}.x{background:none;border:0;color:#fff;font-size:18px;line-height:1;cursor:pointer;padding:0 2px}' +
    '.r{display:none;background:#fff;color:#1f1a1c;border:0;border-radius:6px;font:600 13px Arial,sans-serif;padding:4px 9px;cursor:pointer;white-space:nowrap}</style>' +
    '<div class="n" id="n"><span id="t"></span><button class="r" id="r" title="Try to fill the reply box again (never sends)">Try again</button>' +
    '<button class="r" id="u" title="Put back what was in the reply box before this Fill">Undo</button><button class="x" id="x" title="Close">×</button></div>';
  document.documentElement.appendChild(host);
  let hideT = 0;
  root.getElementById('x').onclick = () => { host.style.display = 'none'; };
  let retryP = null, retryT = 0;                               // failed draft kept in this tab's memory only, for "Try again"
  root.getElementById('r').onclick = () => { const p = retryP; if (p && !busy && pageTid() === p.tid && Date.now() - retryT < 10 * 60 * 1000) run(p); };
  // Undo after a replace: what was in the box before, kept in this tab's memory only, for 60 s
  let undo = null, undoT = 0;
  root.getElementById('u').onclick = async () => {
    const u = undo; undo = null; clearTimeout(undoT);
    if (!u || busy || Date.now() - u.t > 60000 || !u.ed.isConnected || pageTid() !== u.tid) return note('Undo is no longer possible (the box changed or closed).', 'bad');
    const r = await viaQuill(u.ed, null, u.ops);
    note(r.ok ? 'Undone: the reply box has its previous text again.' : 'Undo failed: ' + (r.why || 'unknown') + '.', r.ok ? 'ok' : 'bad', r.ok ? 8000 : 0);
  };
  function note(msg, kind, ms) {
    clearTimeout(hideT);
    root.getElementById('r').style.display = 'none';
    root.getElementById('u').style.display = 'none';
    root.getElementById('t').textContent = 'Gloot Fill: ' + msg;
    root.getElementById('n').className = 'n ' + (kind || '');
    host.style.display = 'block';
    if (ms) hideT = setTimeout(() => { host.style.display = 'none'; }, ms);
  }

  const sleep = ms => new Promise(r => setTimeout(r, ms));
  async function waitFor(fn, ms) { const t = Date.now(); while (Date.now() - t < ms) { const x = fn(); if (x) return x; await sleep(200); } return null; }
  const vis = el => !!(el && el.getClientRects().length) && getComputedStyle(el).visibility !== 'hidden';
  const mine = el => host.contains(el) || (el.getRootNode && el.getRootNode() === root);
  const pageTid = () => new URLSearchParams(location.search).get('threadId') || '';
  const lab = el => ((el.getAttribute && (el.getAttribute('aria-label') || el.getAttribute('title'))) || '').trim().toLowerCase();
  const BTN = 'button,[role="button"]';

  // ONLY the thread's own "Reply" button: aria-label / title / text exactly "Reply", or Saral's MUI Reply icon.
  // Never "Reply all", "Forward", "Send" or anything else; never inside the inbox list.
  function replyButtons() {
    const c = new Set();
    const add = el => { if (!el) return; const b = el.matches(BTN) ? el : (el.closest(BTN) || el.querySelector(BTN)); if (b) c.add(b); };
    document.querySelectorAll('[aria-label],[title]').forEach(el => { if (lab(el) === 'reply') add(el); });
    document.querySelectorAll(BTN).forEach(b => { if ((b.innerText || b.textContent || '').trim().toLowerCase() === 'reply') c.add(b); });
    document.querySelectorAll('svg[data-testid="ReplyIcon"]').forEach(s => add(s.closest(BTN)));
    return [...c].filter(b => vis(b) && !mine(b) && !b.closest('.inbox-list-item') && !b.disabled && (() => {
      const all = (lab(b) + ' ' + (b.innerText || b.textContent || '') + ' ' + [...b.querySelectorAll('[aria-label],[title],svg[data-testid]')].map(x => lab(x) + ' ' + (x.getAttribute('data-testid') || '')).join(' ')).toLowerCase();
      return /reply/.test(all) && !/reply\s*all|replyall|forward|send|delete|archive/.test(all);
    })());
  }
  // Saral's reply box (checked on the real page, 19 Nov) is Quill 1.3.7 inside react-quill:
  //   .inbox-reply-card-container ... .quill > .ql-container.ql-snow > div.ql-editor[contenteditable=true]  (the visible box)
  //   plus a hidden, off-screen div.ql-clipboard[contenteditable=true] (Quill's paste buffer) right after it.
  // The first version picked that hidden ql-clipboard div (last new editable) and "filled" it: nothing showed.
  const EDS = '[contenteditable="true"],[contenteditable=""],.ql-editor,.ProseMirror,textarea';
  const REPLY_BOX = '.inbox-reply-card-container,.inbox-email-compose-container,.reply-card-container';
  const shown = el => { if (!vis(el)) return false; const r = el.getBoundingClientRect();
    return r.width >= 40 && r.height >= 14 && r.right > 0 && r.bottom > 0 && r.left < innerWidth + 50; };
  const editors = () => [...document.querySelectorAll(EDS)].filter(e => shown(e) && !mine(e) && !e.closest('.inbox-list-item') &&
    !e.classList.contains('ql-clipboard') && !(e.parentElement && e.parentElement.closest(EDS)));
  // the visible reply editor: Quill's .ql-editor inside the reply card first, then any other visible editable
  function replyEditor(fresh) {
    const all = editors().filter(e => !fresh || !fresh.has(e));
    const rank = e => (e.classList.contains('ql-editor') ? 2 : 0) + (e.closest(REPLY_BOX) ? 1 : 0);
    const best = Math.max(-1, ...all.map(rank));
    const top = all.filter(e => rank(e) === best);
    return top.length ? top.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top).pop() : null;
  }
  const textOf = ed => (ed.tagName === 'TEXTAREA' ? ed.value : (ed.innerText || ed.textContent || '')).replace(/[\u200b\u00a0\ufeff]/g, ' ').trim();
  const norm = s => (s || '').replace(/[\u200b\u00a0\ufeff\s]+/g, ' ').trim();
  const hrefsOf = html => { const d = document.createElement('div'); d.innerHTML = html || '';
    return [...d.querySelectorAll('a[href]')].map(a => a.getAttribute('href').trim()).filter(h => /^(https?:|mailto:)/i.test(h)); };
  // read back what the box really shows: the whole draft text (spacing ignored) and every link
  function verify(ed, p) {
    if (!ed.isConnected || !shown(ed)) return 'the reply box closed or is hidden';
    const got = norm(textOf(ed)), want = norm(p.text);
    if (!got) return 'the reply box is still empty';
    if (!got.includes(want)) {
      let i = 0; while (i < want.length && got[i] === want[i]) i++;
      return 'the reply box shows different text (differs at "' + want.slice(i, i + 30) + '")';
    }
    if (ed.tagName !== 'TEXTAREA') {
      const have = new Set([...ed.querySelectorAll('a[href]')].map(a => a.getAttribute('href').trim()));
      const lost = hrefsOf(p.html).filter(h => !have.has(h));
      if (lost.length) return 'the text is there but ' + lost.length + ' link(s) were lost';
    }
    return '';
  }
  // the reply card's Send button (only READ, never clicked): Saral greys it out while it thinks the body is empty
  const sendBtn = ed => { const box = ed.closest(REPLY_BOX); if (!box) return null;
    return [...box.querySelectorAll('button')].find(b => (b.innerText || b.textContent || '').trim().toLowerCase() === 'send') || null; };
  const greyed = b => !!b && (b.disabled || b.getAttribute('aria-disabled') === 'true' || /disabled/i.test(String(b.className)));

  // 1st choice: Quill's own API, run by fill_hook.js in the page (the same call Saral uses for its templates:
  // clipboard.dangerouslyPasteHTML, source "user", so Saral's React state takes the text and Send works).
  function viaQuill(ed, html, ops) {
    return new Promise(res => {
      const nonce = 'q' + Math.random().toString(36).slice(2) + Date.now();
      ed.setAttribute('data-gsfill-target', nonce);
      let t = 0;
      const done = r => { window.removeEventListener('message', on); clearTimeout(t); ed.removeAttribute('data-gsfill-target'); res(r); };
      const on = ev => { const d = ev.data; if (ev.source === window && d && d.__gsFillPasted && d.nonce === nonce) done(d); };
      t = setTimeout(() => done({ ok: false, why: 'no answer from the page' }), 2000);
      window.addEventListener('message', on);
      window.postMessage(ops ? { __gsFillRestore: 1, nonce, ops } : { __gsFillPaste: 1, nonce, html }, location.origin);
    });
  }
  // 2nd choice (no Quill instance reachable): a paste, as Ctrl+V does it. Quill 1 moves the focus to its
  // ql-clipboard buffer on "paste" and converts what lands there a moment later (links and line breaks kept).
  function viaPaste(ed, html, text) {
    if (ed.tagName === 'TEXTAREA') {
      const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
      set.call(ed, text); ed.dispatchEvent(new Event('input', { bubbles: true })); return;
    }
    const h = html || text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\n/g, '<br>');
    ed.focus();
    const r = document.createRange(); r.selectNodeContents(ed); r.collapse(true);
    const s = getSelection(); s.removeAllRanges(); s.addRange(r);
    const dt = new DataTransfer(); dt.setData('text/html', h); dt.setData('text/plain', text);
    let ev = null;
    try { ev = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }); ed.dispatchEvent(ev); } catch (e) { ev = null; }
    if (ev && ev.defaultPrevented) return;                     // the editor took it from clipboardData itself
    const a = document.activeElement;
    const buf = ed.parentElement && ed.parentElement.querySelector(':scope > .ql-clipboard');
    if (buf && a === buf) { document.execCommand('insertHTML', false, h); return; }   // Quill 1 paste buffer
    if (a !== ed) ed.focus();
    document.execCommand('insertHTML', false, h);
  }

  let busy = false;
  // nothing (or not all of it) reached the box: say why, keep the draft in this tab's memory for "Try again"
  function fail(p, reason) {
    retryP = p; retryT = Date.now();
    note('Fill failed: ' + reason + ' — use Copy (or Try again).', 'bad');
    root.getElementById('r').style.display = 'inline-block';
  }
  async function run(p) {
    busy = true;
    try {
      const want = p.email.toLowerCase();
      note('Checking this thread is with ' + want + '…');
      if (pageTid() !== p.tid) return note('This tab is not her thread any more. Nothing was filled; click Fill again in the app.', 'bad');
      // 1. whose thread is it? (the addresses Saral's own page loaded for this thread)
      const addrs = await waitFor(() => threads[p.tid] && threads[p.tid].length ? threads[p.tid] : null, 20000);
      let okWho = false, why = '';
      if (addrs) {
        const theirs = [...new Set(addrs)].filter(a => !/@(glootinfluencers\.com|glootnu\.com|getsaral\.com)$/.test(a));
        okWho = addrs.includes(want);
        if (!okWho) why = 'this thread is with ' + (theirs.join(', ') || 'someone else') + ', not ' + want + '.';
      } else {
        // fallback: her email shown in the open thread (not in the inbox list on the left)
        const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n = tw.nextNode(); n; n = tw.nextNode()) {
          if ((n.nodeValue || '').toLowerCase().includes(want) && n.parentElement && !n.parentElement.closest('.inbox-list-item') && vis(n.parentElement) && !mine(n.parentElement)) { okWho = true; break; }
        }
        if (!okWho) why = 'could not confirm this thread is with ' + want + ' (Saral had not shown her address).';
      }
      if (!okWho) return note('Nothing filled: ' + why + ' Copy the draft by hand if this is the right thread.', 'bad');
      if (pageTid() !== p.tid) return note('The thread changed while checking. Nothing was filled.', 'bad');
      // 2. the thread's Reply button (the one approved click) - unless her reply box is already open
      let ed = replyEditor(null);
      if (!(ed && ed.closest(REPLY_BOX))) {
        note('Right thread (' + want + '). Opening the reply box…');
        const before = new Set(editors());
        const btns = await waitFor(() => { const b = replyButtons(); return b.length ? b : null; }, 15000);
        if (!btns) return fail(p, 'no Reply button found on this thread');
        const btn = btns[btns.length - 1];                    // the newest message's Reply (bottom-most)
        btn.click();
        // 3. the reply box that opened (the VISIBLE Quill .ql-editor, never its hidden ql-clipboard buffer)
        ed = await waitFor(() => replyEditor(before), 8000) || replyEditor(null);
      }
      if (!ed) return fail(p, 'clicked Reply, but no visible reply box appeared');
      await sleep(500);                                       // let Saral put its own content in first (signature / quote)
      if (pageTid() !== p.tid) return fail(p, 'the thread changed');
      const wasGrey = greyed(sendBtn(ed));
      // a box with text (older draft, Saral's SIA suggestion, typed text) is REPLACED (the user, 19 Nov), only through Quill's
      // API, which hands back what was there for Undo. Without the Quill API a box with text is never touched.
      let how = '', qwhy = '', prev = null;
      if (ed.classList.contains('ql-editor')) {
        const r = await viaQuill(ed, p.html || p.text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\n/g, '<br>'));
        if (r.ok) { how = 'quill'; prev = r.prev || null; }
        else qwhy = r.why || '';
      }
      if (!how) {
        const had = textOf(ed);
        if (had) return fail(p, 'the reply box has text ("' + had.slice(0, 60) + (had.length > 60 ? '…' : '') + '") and it could not be replaced safely' + (qwhy ? ' (' + qwhy + ')' : '') + '. Nothing changed');
        viaPaste(ed, p.html, p.text); how = 'paste';
      }
      const showUndo = () => { if (!prev) return; undo = { ed, tid: p.tid, ops: prev, t: Date.now() };
        root.getElementById('u').style.display = 'inline-block';
        clearTimeout(undoT); undoT = setTimeout(() => { undo = null; root.getElementById('u').style.display = 'none'; }, 60000); };
      // 4. read back what the box shows, now and again after Saral has re-rendered
      let bad = (await waitFor(() => (verify(ed, p) ? null : 'ok'), 3000)) ? '' : verify(ed, p);
      if (!bad) { await sleep(1200); bad = verify(ed, p); if (bad) bad += ' (it was there, then Saral cleared it)'; }
      if (bad) { fail(p, bad + (qwhy ? '; ' + qwhy : '') + (prev ? '. Undo puts back what was there before' : '')); showUndo(); return; }
      retryP = null;
      ed.scrollIntoView({ block: 'center' });
      window.__gsFillLast = how;                              // (isolated world only; for the tests)
      const rep = prev ? ' (replaced previous text)' : '';
      if (wasGrey && greyed(sendBtn(ed))) {
        note('Text is in the reply box' + rep + ' for ' + (p.who || want) + ', but Saral\'s Send button is still grey: click into the box and add a space, or use Copy. Check before sending.', 'warn');
        return showUndo();
      }
      note('Filled' + rep + ' ' + (p.who ? 'for ' + p.who + ' ' : '') + '— check and press Send.', 'ok', prev ? 60000 : 20000);
      showUndo();
    } catch (e) {
      fail(p, String(e && e.message || e));
    } finally { busy = false; }
  }

  let lastHref = '';
  async function check(force) {
    if (busy || (!force && location.href === lastHref)) return;
    lastHref = location.href;
    const tid = pageTid();
    if (!tid) return;
    const r = await send({ type: 'gsfill-take', tid });
    if (r && r.p) run(r.p);
  }
  chrome.runtime.onMessage.addListener((m, s, reply) => { if (m && m.type === 'gsfill-now') { check(true); reply({ ok: true }); } });
  check(true);
  setInterval(() => check(false), 1000);
})();
