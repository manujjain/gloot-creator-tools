// "Today" panel + daily routine buttons + failed-job Retry (Round 1, the user 27 Nov 2026). Loaded after filters.js.
// TODAY: counts from GET /api/today (read-only, live data via filters_data.py): ready to send, follow-ups due, wrote with
//   no draft, outdated drafts, stories to review, order flags, failed jobs. A click on a count sets the creator filter
//   (window.__laFilters.set) or opens its list.
// DAILY: one button per routine (Track orders, New onboarded orders, Story check, Post check, Deploy stories site). Each
//   is its own background job on the server (POST /api/daily_start), with live progress, a summary when it ends and the
//   last-run time (GET /api/daily). Separate buttons, never one combined run; a running job never blocks the others.
// FAILED JOBS: a failed background drafting job shows on its card and in Today as "failed - Retry"; Retry re-runs it
//   (POST /api/worker_retry). Nothing goes to the main chat.
// GENERATE CODES (the user 29 Nov): the only routine that writes to Saral, so TWO clicks: "Generate codes – preview" (dry run)
//   shows who would get a code / skipped / flags; only then "Confirm: generate N code(s)" (exactly the previewed ids,
//   preview < 15 min old) runs step 1/2 saral_codes --live and step 2/2 sathi_read --apply, then a summary.
// STAGING (the server says staging:true): nothing is posted; each button shows the exact command it would run.
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const ft = s => { const d = new Date(s); return isNaN(d) ? '' : d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST'; };
  const dur = s => s == null ? '' : s >= 60 ? Math.floor(s / 60) + ' min ' + (s % 60) + ' s' : s + ' s';
  const st = document.createElement('style');
  st.textContent = '#la-today{background:var(--surface,#fff);border:1px solid var(--line,#eadfe4);border-radius:12px;padding:10px 14px;margin:12px 0;font-size:14px}' +
    '#la-today h2{font:700 15px var(--display,system-ui);margin:0 8px 0 0;display:inline}#la-today .td-asof{color:var(--muted,#6f6168);font-size:12.5px}' +
    '#la-today .td-daily{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}' +
    '#la-today button{font:600 13.5px var(--body,system-ui);border:1px solid var(--line,#eadfe4);background:var(--surface,#fff);color:var(--fg,#231a1f);padding:5px 11px;border-radius:999px;cursor:pointer}' +
    '#la-today button:focus-visible{outline:2px solid var(--accent,#b8336a);outline-offset:2px}#la-today button:disabled{opacity:.5;cursor:default}' +
    '#la-today .td-c .n{font-family:var(--mono,monospace);margin-left:6px;font-weight:700}' +
    // QA 27 Nov: "Do now" chips larger and filled, "Check" chips smaller; a zero count is quiet ("✓ 0"), no faded text
    '#la-today .td-grp{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;margin-top:8px}#la-today .td-gl{font-size:12.5px;font-weight:700;color:var(--muted,#6f6168);min-width:62px}' +
    '#la-today .td-grp.now .td-c{font-size:15px;padding:7px 14px;background:#1f1a1c;border-color:#1f1a1c;color:#fff}' +
    '#la-today .td-grp.check .td-c{font-size:12.5px;padding:3px 10px}' +
    '#la-today .td-c[data-zero="1"],#la-today .td-grp.now .td-c[data-zero="1"]{background:var(--surface,#fff);border-color:var(--line,#eadfe4);color:var(--muted,#6f6168);font-weight:500}' +
    '#la-today .td-c.warn{border-color:#ecd08f;background:#fdf0d5;color:#7a4d00}#la-today .td-c.bad{border-color:#f1b3ad;background:#fdecea;color:#b42318}' +
    '#la-today .td-c[aria-expanded="true"]{outline:2px solid var(--accent,#b8336a)}' +
    '#la-today .td-list{margin-top:8px;border:1px solid var(--line,#eadfe4);border-radius:8px;max-height:300px;overflow:auto}' +
    '#la-today .td-list div.r{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;padding:5px 10px;border-bottom:1px solid var(--line,#eadfe4);overflow-wrap:anywhere}#la-today .td-list div.r:last-child{border-bottom:0}' +
    '#la-today .td-list small{color:var(--muted,#6f6168)}#la-today .td-list .x{margin-left:auto}' +
    '#la-today .td-dh{margin-top:10px;font-weight:700;font-size:13px;color:var(--muted,#6f6168)}' +
    '#la-today summary.td-dh{cursor:pointer}#la-today .td-job{display:flex;flex-direction:column;gap:2px;flex:1 1 170px;min-width:0;border:1px solid var(--line,#eadfe4);border-radius:10px;padding:6px 8px}' +
    '#la-today .td-job button{align-self:flex-start;background:#1f1a1c;border-color:#1f1a1c;color:#fff}' +
    '#la-today .td-job .s{font-size:12.5px;color:var(--muted,#6f6168);overflow-wrap:anywhere}#la-today .td-job .s b{color:var(--fg,#231a1f)}' +
    '#la-today .td-job .s.run{color:#7c3aed;font-weight:600}#la-today .td-job .s.bad{color:#b42318;font-weight:600}#la-today .td-job .s.ok{color:#17603a}' +
    '#la-today .td-job details{font-size:12.5px}#la-today .td-job details li{overflow-wrap:anywhere}#la-today .td-job .fl{color:#b42318}' +
    '#la-today .td-would{border:1px dashed var(--line,#d9c9d1);border-radius:8px;padding:6px 9px;margin-top:4px;font-size:12.5px;background:var(--accent-soft,#fbf1f5)}' +
    '#la-today .td-would code{font:12px/1.4 var(--mono,monospace);display:block;white-space:pre-wrap;overflow-wrap:anywhere}' +
    '#la-today .td-err{color:#b42318;font-weight:600}' +
    '#la-today .td-pv{border:1px solid #ecd08f;background:#fffaf0;border-radius:8px;padding:6px 9px;margin-top:4px;font-size:12.5px}#la-today .td-pv ul{margin:4px 0 6px;padding-left:18px}#la-today .td-pv li{overflow-wrap:anywhere}' +
    '#la-today .td-job button.td-go{background:#b42318;border-color:#b42318;color:#fff;margin-top:2px}' +
    '#la-today h2 .td-tog{font:inherit;border:0;background:none;padding:0;color:inherit;cursor:pointer;border-radius:4px}' +
    '#la-today.la-slim{padding:0;border-radius:10px;border-color:#d9cfd3;background:#fbf8f9;font:14px system-ui,sans-serif}' +
    '#la-today.la-slim h2{font:700 14px system-ui,sans-serif}#la-today.la-slim h2 .td-tog{padding:7px 4px 7px 12px;border-radius:10px}' +
    '#la-today.la-slim .td-asof{font-size:13px;color:#6b5d63}' +
    'article.card .la-wfail{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;background:#fdecea;border:1px solid #f1b3ad;color:#b42318;border-radius:8px;padding:6px 10px;margin:6px 0;font-size:13px;font-weight:600}' +
    'article.card .la-wfail span{flex:1 1 200px;overflow-wrap:anywhere}article.card .la-wfail button{font:600 12.5px system-ui,sans-serif;border:1px solid #b42318;background:#b42318;color:#fff;border-radius:999px;padding:3px 11px;cursor:pointer}' +
    'article.card .la-wfail code{font-size:11.5px;display:block;flex-basis:100%;white-space:pre-wrap;overflow-wrap:anywhere;color:#5a1a14}' +
    '@media (max-width:560px){#la-today{padding:10px}#la-today .td-job{flex-basis:100%}}';
  document.head.appendChild(st);

  const box = document.createElement('section'); box.id = 'la-today'; box.setAttribute('aria-label', 'Today');
  const fx = document.getElementById('la-fx'), intro = $('main .intro'), main = $('main');
  if (fx) fx.before(box); else if (intro) intro.prepend(box); else if (main) main.prepend(box); else document.body.prepend(box);

  // the user 27 Nov: Today and Daily routines start COLLAPSED on every page load (open/close lasts only until the next load)
  let T = null, D = null, terr = '', open = '', would = {}, wmsg = {}, dOpen = false, tOpen = false;
  const post = async (url, body) => {
    try { return await (await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json(); }
    catch (e) { return { ok: false, error: 'Local server not reachable.' }; }
  };
  // the user 29 Nov: a routine start that never reached the server (down / network error / non-2xx / timeout) must say
  // "Not started: <reason>" in its box at once, re-enable the button, and never look like it's running.
  const postStart = async body => {
    const ac = new AbortController(), tm = setTimeout(() => ac.abort(), 15000);
    try {
      const res = await fetch('/api/daily_start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: ac.signal });
      if (!res.ok) return { ok: false, error: 'server answered HTTP ' + res.status };
      try { return await res.json(); } catch (e) { return { ok: false, error: 'unreadable answer from the server' }; }
    } catch (e) {
      return { ok: false, error: e && e.name === 'AbortError' ? 'no answer from the server in 15 s (if it did start, the box shows it running)' : 'server not reachable' };
    } finally { clearTimeout(tm); }
  };
  const startResult = (key, r) => {
    would[key] = { msg: r.ok ? (r.msg || 'Started.') : 'Not started: ' + (r.error || r.msg || 'no answer'), cmd: '', started: !!r.ok, bad: !r.ok };
    render();                 // show it now (and the button enabled again), before the status poll answers
    loadDaily();
  };
  const staging = () => !!((T && T.staging) || (D && D.staging));
  const workerCmd = j => 'python tools/learning/reply_queue/draft_worker.py ' + j.kind + ' ' + (j.args || []).map(a => /[\s|"']/.test(a) ? JSON.stringify(a) : a).join(' ');

  // ---- Retry (shared by Today, the cards and the worker status box) ----
  async function retry(job, onDone) {
    if (staging()) { onDone(false, 'Staging: nothing was run. The real app would re-run: ' + workerCmd(job), true); return; }
    const r = await post('/api/worker_retry', { id: job.id });
    onDone(!!r.ok, r.ok ? (r.msg || 'Retrying.') : 'Not retried: ' + (r.error || r.msg || 'no answer'));
    if (r.ok) { if (window.__laWorkerPoll) window.__laWorkerPoll(); setTimeout(load, 1500); }
  }
  window.__laRetry = retry;

  function render() {
    const cur = box.querySelector('details.td-dd'); if (cur) dOpen = cur.open;     // keep what he has open right now
    const parts = [];
    parts.push('<div><h2><button type="button" class="td-tog" data-a="ttoggle" aria-expanded="' + tOpen + '">' + (tOpen ? '▼' : '▶') + ' Today</button></h2><span class="td-asof">' + (T ? 'live data, ' + esc(T.asof || '') : terr ? '' : 'loading…') + '</span>' + (terr ? ' <span class="td-err">' + esc(terr) + '</span>' : '') + '</div>');
    box.classList.toggle('la-slim', !tOpen);              // 27 Nov: closed = slim bar like "Ready-made emails"
    if (!tOpen) { box.innerHTML = parts.join(''); return; }
    if (T) {
      const chip = it => {
        const cls = it.key === 'failed' && it.n ? ' bad' : (it.key === 'orders' || it.key === 'outdated') && it.n ? ' warn' : '';
        const expands = !it.filter;
        return '<button type="button" class="td-c' + cls + '" data-k="' + esc(it.key) + '" data-zero="' + (it.n ? 0 : 1) + '" title="' + esc(it.hint || '') + '"' +
          (expands ? ' aria-expanded="' + (open === it.key) + '"' : '') + '>' + esc(it.label) + '<span class="n">' + (it.n ? esc(it.ntext || it.n) : '✓ 0') + '</span></button>';
      };
      parts.push('<div class="td-counts" role="group" aria-label="Today counts">' +
        [['now', 'Do now'], ['check', 'Check']].map(([g, gl]) => { const its = T.items.filter(it => (it.group || 'check') === g); return its.length ?
          '<div class="td-grp ' + g + '" role="group" aria-label="' + gl + '"><span class="td-gl">' + gl + '</span>' + its.map(chip).join('') + '</div>' : ''; }).join('') + '</div>');
      const it = T.items.find(x => x.key === open);
      if (it) {
        let rows = '';
        if (it.key === 'failed') rows = (it.jobs || []).map(j => '<div class="r" data-job="' + esc(j.id) + '"><b>' + esc(j.label) + '</b><small>' + esc(ft(j.at)) + ' · ' + esc(j.msg || 'no reason given') + '</small>' +
          '<button type="button" class="x" data-a="retry" data-job="' + esc(j.id) + '">Retry</button>' + (wmsg[j.id] ? '<div class="td-would" style="flex-basis:100%">' + esc(wmsg[j.id]) + '</div>' : '') + '</div>').join('');
        else rows = (it.list || []).map(x => '<div class="r">' + (x.text ? esc(x.text) : '<b>' + esc(x.name) + '</b><small>' + esc(x.id) + (x.n ? ' · ' + x.n + ' pending' : '') + '</small>') + '</div>').join('');
        parts.push('<div class="td-list" data-k="' + esc(it.key) + '">' + (rows || '<div class="r"><small>Nothing here.</small></div>') + '</div>');
      }
    }
    if (D) {
      const nrun = D.jobs.filter(j => j.status === 'running'), nbad = D.jobs.filter(j => j.status === 'failed' || j.status === 'interrupted');
      parts.push('<details class="td-dd"' + (dOpen ? ' open' : '') + '><summary class="td-dh">Daily routines <small style="font-weight:400">(each runs on its own; local files only, except Generate codes, Check for active affiliates, Check stages (Saral) and Publish (online sheet): preview + confirm)' +
        (nrun.length ? ' · <b style="color:#7c3aed">' + esc(nrun.map(j => j.label).join(', ')) + ' running</b>' : '') + (nbad.length ? ' · <b style="color:#b42318">' + nbad.length + ' failed</b>' : '') + '</small></summary><div class="td-daily">' + D.jobs.map(j => {
        const run = j.status === 'running';
        let s;
        const pt = j.prog && j.prog.n ? j.prog.text.charAt(0).toUpperCase() + j.prog.text.slice(1) : (j.step || 'Running');
        if (run) s = '<div class="s run">' + esc(pt) + ' · ' + dur(j.elapsed) + ' (usually ' + esc(j.usual) + ')' + (j.progress ? '<br><small>' + esc(j.progress) + '</small>' : '') + '</div>';
        else if (j.status === 'failed' || j.status === 'interrupted') s = '<div class="s bad">' + (j.status === 'failed' ? 'Failed' : 'Interrupted (the app restarted)') + (j.finished ? ' · ' + esc(ft(j.finished)) : '') + (j.error ? ': ' + esc(j.error) : '') + '</div>';
        else s = '<div class="s">' + (j.last_run ? 'Last run <b>' + esc(ft(j.last_run)) + '</b>' + (j.last_run_from === 'report file' ? ' (from its report)' : '') : 'Not run yet') + '</div>';
        if ((j.key === 'active' || j.key === 'stages') && j.sathi) s += '<div class="s">' + esc(j.sathi) + '</div>';
        if (j.key === 'publish') s += '<div class="s">Last published: <b>' + (j.last_published ? esc(ft(j.last_published)) : 'not recorded yet') + '</b></div>';
        const sm = j.summary && !run ? j.summary : null;
        const det = sm ? '<div class="s ok">' + esc(sm.headline || 'Done') + '</div>' + ((sm.items || []).length || (sm.flags || []).length ?
          '<details><summary>' + (sm.flags || []).length + ' flag(s), ' + (sm.items || []).length + ' item(s)</summary><ul>' +
          (sm.flags || []).map(f => '<li class="fl">' + esc(f) + '</li>').join('') + (sm.items || []).slice(0, 60).map(x => '<li>' + esc(x) + '</li>').join('') + '</ul></details>' : '') : '';
        let pv = '';
        if (j.key === 'publish' && j.preview && !run) {       // Publish: per-tab lines, problems in red, confirm only after a good preview
          const p = j.preview, pr = p.problems || [];
          pv = '<div class="td-pv" role="status"><b>Preview</b> (' + esc(ft(p.at)) + ', dry run, nothing written)' +
            (pr.length ? pr.map(x => '<div class="td-err" style="margin-top:4px">' + esc(x.line) + ((x.details || []).length ? '<ul style="font-weight:400">' + x.details.map(t => '<li>' + esc(t) + '</li>').join('') + '</ul>' : '') + '</div>').join('') : '') +
            ((p.tabs || []).length ? '<ul>' + p.tabs.map(t => '<li>' + esc(t) + '</li>').join('') + '</ul>' : '') +
            (!p.ok ? '<div class="s bad">The preview did not succeed: nothing can be published. Fix the problem and run a new preview.</div>'
              : p.fresh ? '<button type="button" class="td-go" data-a="publish_confirm" data-job="publish"' + (j.busy_with ? ' disabled' : '') + '>Confirm: publish to online sheet</button>'
              : '<div class="s bad">This preview is older than ' + esc(j.max_age_min) + ' min: run a new preview to confirm.</div>') + '</div>';
        } else if (j.two_step && j.preview && !run) {      // Generate codes / Check for active affiliates
          const p = j.preview, pl = p.planned || [], act = j.key === 'active', stg = j.key === 'stages';
          const go = act ? 'Confirm: move ' + pl.length + ' to Active affiliate' : stg ? 'Confirm: move ' + pl.length : 'Confirm: generate ' + pl.length + ' code' + (pl.length === 1 ? '' : 's');
          pv = '<div class="td-pv" role="status"><b>Preview</b> (' + esc(ft(p.at)) + ', dry run, nothing written)' +
            (p.stopped ? '<div class="td-err" style="margin-top:4px">Stopped: ' + esc(p.stop_reason || 'see the log') + '</div><div class="s bad">No confirm: run a new preview.</div>' : pl.length ?
            ': ' + (act ? 'would move to Active affiliate' : stg ? 'would move' : 'would get a code') + '<ul>' + pl.map(x => '<li>' + esc(x.creator_id + ' ' + x.name + ': ' + x.action) + '</li>').join('') + '</ul>' +
            (p.fresh ? '<button type="button" class="td-go" data-a="codes_confirm" data-job="' + esc(j.key) + '"' + (j.busy_with ? ' disabled' : '') + '>' + esc(go) + '</button>'
              : '<div class="s bad">This preview is older than ' + esc(j.max_age_min) + ' min: run a new preview to confirm.</div>')
            : ': <b>' + (act ? 'Nobody to move right now.' : stg ? 'Everyone is in the right stage.' : 'Nobody needs a code right now.') + '</b>') + '</div>';
        }
        return '<div class="td-job" data-job="' + esc(j.key) + '"><button type="button" data-a="daily" data-job="' + esc(j.key) + '" title="' + esc(j.what + ' · ' + j.cmd) + '"' +
          (run || j.busy_with ? ' disabled' : '') + '>' + esc(j.two_step ? (run && j.mode === 'confirm' ? j.label + (j.key === 'codes' ? ' · generating' : (j.key === 'active' || j.key === 'stages') ? ' · moving' : ' · publishing') : j.label + ' – preview' + (run ? ' · running' : '')) : j.label + (run ? ' · running' : '')) + '</button>' +
          (j.busy_with ? '<div class="s bad" data-busy="1">' + esc(j.busy_msg || (j.busy_with + ' is running.')) + '</div>' : '') + s + det + pv +
          (would[j.key] && !(j.two_step && would[j.key].started && !run) ? '<div class="td-would' + (would[j.key].bad ? ' td-err' : '') + '" role="status">' + esc(would[j.key].msg) + (would[j.key].cmd ? '<code>' + esc(would[j.key].cmd) + '</code>' : '') + '</div>' : '') + '</div>';
      }).join('') + '</div></details>');
    }
    box.innerHTML = parts.join('');
    const dd = box.querySelector('details.td-dd');
    if (dd) dd.addEventListener('toggle', () => { dOpen = dd.open; });
  }

  box.addEventListener('click', async ev => {
    const b = ev.target.closest('button'); if (!b || !box.contains(b)) return;
    if (b.dataset.a === 'ttoggle') { tOpen = !tOpen; render(); return; }
    if (b.classList.contains('td-c')) {
      const it = T && T.items.find(x => x.key === b.dataset.k); if (!it) return;
      if (it.filter && window.__laFilters && window.__laFilters.set) { open = ''; render(); window.__laFilters.set(it.filter, false); return; }   // QA 27 Nov: a Today click never hides cards
      open = open === it.key ? '' : it.key; render(); return;
    }
    if (b.dataset.a === 'retry') {
      const it = T && T.items.find(x => x.key === 'failed'), j = it && (it.jobs || []).find(x => x.id === b.dataset.job); if (!j) return;
      b.disabled = true;
      await retry(j, (ok, msg) => { wmsg[j.id] = msg; render(); });
      return;
    }
    if (b.dataset.a === 'daily') {
      const j = D && D.jobs.find(x => x.key === b.dataset.job); if (!j) return;
      if (staging()) {
        would[j.key] = j.two_step ? { msg: 'Staging: nothing was run. The real app would run the preview (dry run):', cmd: j.cmd + '\nand only after your Confirm click: ' + j.cmd2 }
          : { msg: 'Staging: nothing was run. The real app would run:', cmd: j.cmd + (j.cmd2 ? '\nthen, if the run flags creators: ' + j.cmd2 : '') };
        render(); return;
      }
      b.disabled = true;
      startResult(j.key, await postStart(j.two_step ? { job: j.key, mode: 'preview' } : { job: j.key }));
    }
    if (b.dataset.a === 'publish_confirm') {
      const j = D && D.jobs.find(x => x.key === 'publish'); if (!j || !j.preview) return;
      if (staging()) { would[j.key] = { msg: 'Staging: nothing was run. The real app would run:', cmd: j.cmd2 }; render(); return; }
      b.disabled = true; b.textContent = 'Starting…';
      startResult(j.key, await postStart({ job: j.key, mode: 'confirm', at: j.preview.at }));
    }
    if (b.dataset.a === 'codes_confirm') {
      const j = D && D.jobs.find(x => x.key === b.dataset.job); if (!j || !j.preview) return;
      const ids = (j.preview.planned || []).map(x => x.creator_id);
      if (staging()) { would[j.key] = { msg: 'Staging: nothing was run. The real app would run:', cmd: j.cmd2 }; render(); return; }
      b.disabled = true; b.textContent = 'Starting…';
      startResult(j.key, await postStart({ job: j.key, mode: 'confirm', ids }));
    }
  });

  // ---- failed jobs on their cards ----
  function cardsFor(j) {
    const out = new Set();
    (j.cards || []).concat(j.card ? [j.card] : []).forEach(id => { const c = document.getElementById(id); if (c) out.add(c); });
    (j.emails || []).forEach(e => $$('main article.card[data-email]').forEach(c => { if ((c.dataset.email || '').toLowerCase() === e) out.add(c); }));
    return [...out].filter(c => !c.closest('#archlist'));
  }
  function markCards(jobs) {
    const want = new Map();
    (jobs || []).forEach(j => cardsFor(j).forEach(c => { if (!want.has(c)) want.set(c, j); }));
    $$('article.card .la-wfail').forEach(el => { const c = el.closest('article.card'); const j = want.get(c); if (!j || el.dataset.job !== j.id) el.remove(); });
    want.forEach((j, c) => {
      if (c.querySelector(':scope > .la-wfail')) return;
      const el = document.createElement('div'); el.className = 'la-wfail'; el.dataset.job = j.id; el.setAttribute('role', 'status');
      el.innerHTML = '<span></span><button type="button">Retry</button>';
      el.querySelector('span').textContent = j.label + ' failed — ' + (j.msg || 'no reason given');
      const bt = el.querySelector('button');
      bt.addEventListener('click', async ev => {
        ev.preventDefault(); ev.stopPropagation(); bt.disabled = true; bt.textContent = 'Retrying…';
        await retry(j, (ok, msg, isStaging) => {
          let m = el.querySelector('code'); if (!m) { m = document.createElement('code'); el.appendChild(m); }
          m.textContent = msg; bt.textContent = ok ? 'Retrying ✓' : isStaging ? 'Retry' : 'Retry'; bt.disabled = !!ok;
        });
      });
      const h = c.querySelector(':scope > header'); if (h) h.after(el); else c.prepend(el);
    });
  }

  let tBusy = false;
  async function load() {
    if (tBusy) return; tBusy = true;
    try {
      const d = await (await fetch('/api/today', { cache: 'no-store' })).json();
      if (!d || d.error || !Array.isArray(d.items)) throw new Error((d && d.error) || 'bad answer');
      T = d; terr = '';
      const f = d.items.find(x => x.key === 'failed'); markCards(f ? f.jobs : []);
    } catch (e) { terr = 'Today not loaded (' + String(e.message || e).slice(0, 80) + ')'; }
    tBusy = false; render();
  }
  let dTimer = null, wasRunning = false;
  async function loadDaily() {
    clearTimeout(dTimer);
    try { D = await (await fetch('/api/daily', { cache: 'no-store' })).json(); } catch (e) {}
    const running = D && D.jobs.some(j => j.status === 'running');
    if (wasRunning && !running) load();          // a routine just ended: its files changed, so the counts may have too
    wasRunning = !!running;
    render();
    dTimer = setTimeout(loadDaily, running ? 3000 : 30000);
  }
  window.__laToday = { load, loadDaily, data: () => T, daily: () => D };
  render(); load(); loadDaily();
  setInterval(() => { if (!document.hidden) load(); }, 30000);
})();
