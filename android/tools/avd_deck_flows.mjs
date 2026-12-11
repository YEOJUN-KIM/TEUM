// ST-M02-DECK on-device deck flows (debug APK on the AVD; synthetic app-private DB only).
// usage: node tools/avd_deck_flows.mjs   -> prints PASS/FAIL lines, exit 0 only if all pass.
import { execFileSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';

const ADB = path.join(os.homedir(), 'AppData/Local/Android/Sdk/platform-tools/adb.exe');
const PKG = 'dev.studypoc.tum', ACT = PKG + '/dev.studypoc.m01.StudyActivity';
const adb = (...a) => execFileSync(ADB, a, { encoding: 'utf8' }).replace(/\r/g, '');
const sleep = ms => new Promise(r => setTimeout(r, ms));
let fails = 0, passes = 0;
const check = (label, ok, extra) => { ok ? passes++ : fails++; console.log((ok ? 'PASS ' : 'FAIL ') + label + (extra !== undefined ? '  ' + JSON.stringify(extra) : '')); };
const logcat = () => adb('logcat', '-d', '-v', 'time');
const pid = () => adb('shell', 'pidof', PKG).trim();

function forward() {
  const p = pid();
  adb('forward', 'tcp:9333', 'localabstract:webview_devtools_remote_' + p);
  return p;
}
async function target() {
  for (let i = 0; i < 40; i++) {
    try {
      forward();
      const list = await (await fetch('http://localhost:9333/json')).json();
      const pg = list.find(p => p.type === 'page');
      if (pg) return pg;
    } catch (e) { /* not ready */ }
    await sleep(500);
  }
  throw new Error('no devtools page');
}
async function session() {
  const pg = await target();
  const ws = new WebSocket(pg.webSocketDebuggerUrl);
  await new Promise(r => ws.addEventListener('open', r));
  let n = 0;
  const send = (method, params = {}) => new Promise(res => {
    const id = ++n;
    const h = ev => { const m = JSON.parse(ev.data); if (m.id === id) { ws.removeEventListener('message', h); res(m); } };
    ws.addEventListener('message', h);
    ws.send(JSON.stringify({ id, method, params }));
  });
  return {
    ws, send,
    async eval(expression) {
      const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      return r.result?.result?.value;
    },
    close() { try { ws.close(); } catch (e) { /* */ } },
  };
}
// Relaunch = destroy the Activity (process stays alive, statics persist) and create a new one.
const relaunch = () => adb('shell', 'am', 'start', '-W', '-n', ACT, '-f', '0x10008000');   // NEW_TASK | CLEAR_TASK
async function waitReady(s) {
  for (let i = 0; i < 60; i++) {
    try { if ((await s.eval('typeof window.StudyBridge === "object" && document.readyState')) === 'complete') return true; } catch (e) { /* */ }
    await sleep(250);
  }
  return false;
}
const apiGet = (s, p) => s.eval(`fetch('${p}').then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);
const apiPost = (s, p, b) => s.eval(`fetch('${p}', {method:'POST', body: ${JSON.stringify(JSON.stringify(b))}}).then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);


const click = (s, sel) => s.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e || e.disabled) return false; e.click(); return true; })()`);
const q = (s, sel, prop = 'textContent') => s.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); return e ? e.${prop} : null; })()`);
const waitFor = async (s, expr, ms = 20000) => { for (let t = 0; t < ms / 250; t++) { if (await s.eval(expr)) return true; await sleep(250); } return false; };

adb('shell', 'am', 'force-stop', PKG);
adb('logcat', '-c');
adb('shell', 'am', 'start', '-W', '-n', ACT);
await sleep(3000);
let s = await session();
check('0 page ready', await waitReady(s));
await s.eval(`localStorage.removeItem('study.deck')`);
await click(s, 'nav button[data-view="study"]');
check('1 deck picker lists 3 deck cards', await waitFor(s, `document.querySelectorAll('.deck-card').length === 3`), await s.eval(`[...document.querySelectorAll('.deck-card')].map(e => e.dataset.deck + ':' + e.textContent.replace(/\\s+/g,' '))`));

// deck switching through the real picker (settle first: the initial stats() refresh re-renders the chooser)
await sleep(3000);
for (const [d, expectTheory] of [['theory', true], ['practice', true], ['ai', false]]) {
  check(`2 click deck ${d}`, await click(s, `.deck-card[data-deck="${d}"]`));
  const ok = expectTheory ? await waitFor(s, `!!document.querySelector('.theory-reader')`) : await waitFor(s, `!!document.querySelector('#content .card.empty')`);
  check(`2 deck ${d} view`, ok, ok ? (expectTheory ? undefined : await q(s, '#content .card.empty')) : await q(s, '#content'));
  check(`2 deck ${d} header shows deck`, await waitFor(s, `!!document.querySelector('.deck-current')`), await q(s, '.deck-current'));
  const ls = await s.eval(`localStorage.getItem('study.deck')`);
  check(`2 remembered deck ${d}`, d === 'theory' ? ls === null : ls === d, ls);
  check(`2 back to chooser ${d}`, await click(s, '.deck-back') && await waitFor(s, `document.querySelectorAll('.deck-card').length === 3`));
}

// API contract through the real shim -> WebView bridge -> Python
const st = {}; for (const d of ['theory', 'practice', 'ai']) st[d] = await apiPost(s, '/api/study', { deck: d });
check('3 study per deck 200 + echo', ['theory', 'practice', 'ai'].every(d => st[d].status === 200 && st[d].body.deck === d), Object.values(st).map(x => x.body.deck + ':' + x.body.stage));
const tb = st.theory.body.batch.id, pb = st.practice.body.batch.id;
check('3 theory/practice distinct single-deck batches', tb !== pb);
for (const d of ['theory', 'practice', 'ai']) {
  const r = await apiGet(s, '/api/stats?deck=' + d); const r2 = await apiGet(s, '/api/dashboard?deck=' + d);
  check(`3 stats/dashboard deck=${d}`, r.status === 200 && r.body.deck === d && r2.status === 200, { t: r.body.daily_theory_total_deck, dn: r.body.daily_theory_done_deck });
}
check('3 unknown deck stats 409', (await apiGet(s, '/api/stats?deck=nope')).status === 409);
check('3 dup deck query 422', (await apiGet(s, '/api/stats?deck=theory&deck=ai')).status === 422);
check('3 extra query key 422', (await apiGet(s, '/api/dashboard?deck=theory&x=1')).status === 422);
check('3 bad deck body 409', (await apiPost(s, '/api/study', { deck: 'nope' })).status === 409);
check('3 extra field body 422', (await apiPost(s, '/api/study', { deck: 'theory', x: 1 })).status === 422);
check('3 extra bad deck 409', (await apiPost(s, '/api/batch/extra', { after_batch_id: pb, deck: 'nope' })).status === 409);
check('3 extra unknown field 422', (await apiPost(s, '/api/batch/extra', { after_batch_id: pb, count: 5 })).status === 422);
const sx = await apiPost(s, '/api/batch/extra', { after_batch_id: 'stale', deck: 'practice' });
check('3 extra stale anchor 200 created=false', sx.status === 200 && sx.body.created === false, sx.body.message);
check('3 extra/ other prefix still 501', (await apiPost(s, '/api/extra/new', {})).status === 501);

// finish the practice deck theory through the real reader UI; the theory deck keeps its open theory (carryover)
check('4 enter practice deck', await click(s, `.deck-card[data-deck="practice"]`) && await waitFor(s, `!!document.querySelector('.theory-reader')`));
check('4 finish practice theory via reader', await waitFor(s, `!!document.querySelector('.reader-finish:not(:disabled)')`) && await click(s, '.reader-finish'));
check('4 practice gate shown', await waitFor(s, `document.getElementById('content').textContent.includes('이론 1개를 모두 확인했어요')`), await q(s, '#content'));
const eb = await s.eval(`(() => { const e = document.getElementById('extra-new'); return e ? {disabled: e.disabled, title: e.title} : null; })()`);
check('4 extra button present, gated by supply (fresh install)', !!eb && eb.disabled === true, eb);
check('4 theory deck theory preserved & unselected', (await apiPost(s, '/api/study', { deck: 'theory' })).body.batch.id === tb);
const qz = await apiPost(s, '/api/batch/quiz', { batch_id: pb });
check('4 practice quiz opens while theory deck theory is open (non-blocking)', qz.status === 200, qz.body && qz.body.stage);
const ex2 = await apiPost(s, '/api/batch/extra', { after_batch_id: pb, deck: 'practice' });
check('4 extra real anchor but no supply: created=false, 200', ex2.status === 200 && ex2.body.created === false, ex2.body.message);
check('4 history deck tab renders 3 deck cards', await click(s, 'nav button[data-view="history"]') && await waitFor(s, `!!document.querySelector('.dash-tab[data-tab="decks"]')`) && await click(s, '.dash-tab[data-tab="decks"]') && await waitFor(s, `document.querySelectorAll('.dash-deckcard').length === 3`));
s.close();

// persistence: process kill + relaunch (synthetic app-private DB persists; deck state load idempotent)
adb('shell', 'am', 'force-stop', PKG);
adb('shell', 'am', 'start', '-W', '-n', ACT);
await sleep(3000);
s = await session();
check('5 page ready after kill', await waitReady(s));
const t2 = await apiPost(s, '/api/study', { deck: 'theory' }), p2 = await apiPost(s, '/api/study', { deck: 'practice' });
check('5 theory batch persisted, same id', t2.body.batch && t2.body.batch.id === tb);
check('5 practice batch persisted (past theory)', p2.body.batch && p2.body.batch.id === pb && p2.body.stage !== 'theory', p2.body.stage);
const t3 = await apiPost(s, '/api/study', { deck: 'theory' });
check('5 repeated state load creates no new batch', t3.body.batch.id === tb);
await s.eval(`localStorage.setItem('study.deck', 'practice')`);
s.close(); relaunch(); s = await session();
check('5 recreated page ready', await waitReady(s));
check('5 picker after recreate', await click(s, 'nav button[data-view="study"]') && await waitFor(s, `document.querySelectorAll('.deck-card').length === 3`));
check('5 remembered deck highlighted', (await q(s, '.deck-card.last', 'dataset.deck')) === 'practice');
await s.eval(`localStorage.removeItem('study.deck')`);
check('6 no Python/bridge exception in logcat', !/m02_bridge error|Traceback|FATAL EXCEPTION/.test(logcat()));
s.close();
console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${passes} fails=${fails}`);
process.exit(fails ? 1 : 0);
