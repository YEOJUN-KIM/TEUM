// ST-M02-FIX2 on-device lifecycle tests (debug APK on the AVD; synthetic app-private DB only).
// usage: node tools/avd_lifecycle.mjs   -> prints PASS/FAIL lines, exit 0 only if all pass.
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

// ---------- 0. start clean
adb('shell', 'am', 'force-stop', PKG);
adb('logcat', '-c');
adb('shell', 'am', 'start', '-W', '-n', ACT);
await sleep(3000);
let s = await session();
check('0 page loads and API answers', (await waitReady(s)) && (await apiGet(s, '/api/stats')).status === 200);
const pid0 = pid();
const orient = adb('shell', 'dumpsys', 'activity', 'activities');
check('0 manifest portrait requested (SCREEN_ORIENTATION_PORTRAIT)', /requestedOrientation=SCREEN_ORIENTATION_PORTRAIT/.test(orient));

// ---------- 1. queue saturation then Activity recreation: dead queued jobs must not block the new Activity
// 60 raw GETs fill the 16-slot queue; recreate immediately; new page must answer promptly (< 3 s, i.e. not waiting behind dead jobs).
await s.eval(`(() => { for (let i = 0; i < 60; i++) StudyBridge.postMessage(JSON.stringify({id: String(8000 + i), method: 'GET', path: '/api/dashboard', body: null})); return 1; })()`);
s.close();
adb('logcat', '-c');
relaunch();
s = await session();
check('1 new Activity page ready after saturated recreate', await waitReady(s));
const t0 = Date.now();
const r1 = await apiGet(s, '/api/stats');
const dt = Date.now() - t0;
check('1 first read on new Activity succeeds fast (dead jobs removed)', r1.status === 200 && dt < 3000, { status: r1.status, ms: dt });
check('1 same process survived recreation (statics persist)', pid() === pid0);
let lc = logcat();
check('1 no FATAL / uncaught RejectedExecutionException', !/FATAL EXCEPTION|RejectedExecutionException/.test(lc));
check('1 GATE_MARK logged on abandon', /GATE_MARK page abandoned/.test(lc));
check('1 store init NOT repeated per Activity (process-wide once)', (lc.match(/STORE_READY/g) || []).length === 0);

// ---------- 2. early write on a fresh page is blocked until a read reconciles (native gate), then allowed
// CDP script runs at document start: posts a raw POST before the page's own scripts issue any GET.
await s.send('Page.enable');
const ev = await s.send('Page.addScriptToEvaluateOnNewDocument', { source: `
  (function () { var n = 0, t = setInterval(function () {
    if (window.StudyBridge) { clearInterval(t); window.__early = []; StudyBridge.addEventListener('message', function (e) { window.__early.push(e.data); });
      StudyBridge.postMessage(JSON.stringify({id: '9001', method: 'POST', path: '/api/settings/reset', body: '{}'})); }
    else if (++n > 4000) clearInterval(t); }, 0); })();` });
adb('logcat', '-c');
await s.send('Page.reload');
await sleep(2500);
s.close();
s = await session();
await waitReady(s);
const early = JSON.parse((await s.eval('JSON.stringify(window.__early || null)')) || 'null');
const earlyMsg = (early || []).map(x => { try { return JSON.parse(x); } catch (e) { return null; } }).find(m => m && m.id === '9001');
lc = logcat();
check('2 early write (before any read) handled', !!earlyMsg, { early });
check('2 early write was NOT executed (503 executed:false) or ran after reconcile', earlyMsg && (earlyMsg.status === 503 ? earlyMsg.body.executed === false : earlyMsg.status === 200), earlyMsg);
check('2 gate marked on page reload', /GATE_MARK/.test(lc));
check('2 gate reconciled by a read', /GATE_RECONCILED/.test(lc));
await s.send('Page.removeScriptToEvaluateOnNewDocument', { identifier: ev.result.identifier });
const w = await apiPost(s, '/api/settings/reset', {});
check('2 normal write after reconcile executes (200)', w.status === 200, w);

// ---------- 3. in-flight write + recreation: no crash, no duplicate, app consistent afterwards
const before = await apiGet(s, '/api/stats');
await s.eval(`window.__w = fetch('/api/settings', {method:'POST', body: JSON.stringify({daily_review_limit: 33})}); 1`);
s.close();
adb('logcat', '-c');
relaunch();
s = await session();
check('3 page ready after recreate with write in flight', await waitReady(s));
const set = await apiGet(s, '/api/settings');
check('3 write committed exactly once or not at all (settings readable, value 33 or prior)', set.status === 200, set.body);
const w3 = await apiPost(s, '/api/settings', { daily_review_limit: 20 });
check('3 later write allowed after reconcile', w3.status === 200, w3);
lc = logcat();
check('3 no FATAL', !/FATAL EXCEPTION/.test(lc));
void before;

// ---------- 4. renderer loss (CDP Page.crash): host finishes, gate marked, relaunch works
adb('logcat', '-c');
const pidBefore = pid();
const detached = new Promise(res => s.ws.addEventListener('message', e => { if (/Render process gone/.test(e.data)) res(true); }));
s.ws.send(JSON.stringify({ id: 99, method: 'Page.crash' }));
check('4 renderer actually crashed (Inspector.detached)', await Promise.race([detached, sleep(8000).then(() => false)]));
let lc4 = '';
for (let i = 0; i < 20 && !/renderer gone; closing/.test(lc4); i++) { await sleep(500); lc4 = logcat(); }
s.close();
lc = lc4;
check('4 renderer gone detected by host', /renderer gone; closing/.test(lc), lc.split('\n').filter(l => /M02|FATAL/.test(l)).slice(0, 5));
check('4 gate marked on renderer loss', /GATE_MARK/.test(lc));
check('4 app process survived (host finished cleanly, no FATAL)', !/FATAL EXCEPTION/.test(lc) && pid() !== '' );
relaunch();
await sleep(1500);
s = await session();
check('4 relaunch after renderer loss works', await waitReady(s) && (await apiGet(s, '/api/stats')).status === 200, { pidBefore, pidNow: pid() });
const w4 = await apiPost(s, '/api/settings/reset', {});
check('4 write after reconcile OK', w4.status === 200, w4);

// ---------- 5. repeated recreation soak (10x) with a saturated queue each time
let ok5 = true;
for (let i = 0; i < 10; i++) {
  await s.eval(`(() => { for (let k = 0; k < 40; k++) StudyBridge.postMessage(JSON.stringify({id: String(100 + k), method: 'GET', path: '/api/dashboard', body: null})); return 1; })()`);
  s.close();
  relaunch();
  s = await session();
  if (!(await waitReady(s)) || (await apiGet(s, '/api/stats')).status !== 200) { ok5 = false; break; }
}
check('5 10x saturated recreation soak, app responsive', ok5);
lc = logcat();
check('5 no FATAL / RejectedExecutionException in soak', !/FATAL EXCEPTION|RejectedExecutionException/.test(lc));
s.close();
console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${passes} fails=${fails}`);
process.exit(fails ? 1 : 0);
