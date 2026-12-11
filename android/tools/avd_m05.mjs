// ST-M05-G on-device flows (debug APK on the AVD). Synthetic DB + synthetic key + MOCK transport only: no real key, no provider call.
// prerequisite: python tools/m05_avd_fixture.py ; usage: node tools/avd_m05.mjs   -> PASS/FAIL lines, exit 0 only if all pass.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { adb, dump, tap, sleep } from './avd_ui.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FX = path.join(HERE, '..', 'out/m05avd');
const PKG = 'dev.studypoc.tum', ACT = PKG + '/dev.studypoc.m01.StudyActivity';
const KEY = 'AIzaSyTESTONLY_FAKE_KEY_0123456789ab';          // synthetic, never accepted by any server
const KEYHASH = crypto.createHash('sha256').update(KEY).digest('hex').slice(0, 12);
const META = JSON.parse(fs.readFileSync(path.join(FX, 'meta.json'), 'utf8'));
setInterval(() => {}, 1000);
let fails = 0, passes = 0;
const check = (label, ok, extra) => { ok ? passes++ : fails++; console.log((ok ? 'PASS ' : 'FAIL ') + label + (extra !== undefined ? '  ' + JSON.stringify(extra) : '')); };

async function target() {
  for (let i = 0; i < 40; i++) {
    try {
      const p = adb('shell', 'pidof', PKG).trim();
      adb('forward', 'tcp:9333', 'localabstract:webview_devtools_remote_' + p);
      const pg = (await (await fetch('http://localhost:9333/json')).json()).find(x => x.type === 'page');
      if (pg) return pg;
    } catch (e) { /* not ready */ }
    await sleep(500);
  }
  throw new Error('no devtools page');
}
async function rawSession() {
  const pg = await target();
  const ws = new WebSocket(pg.webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.addEventListener('open', r); ws.addEventListener('error', () => j(new Error('ws error'))); setTimeout(() => j(new Error('ws open timeout')), 10000); });
  let n = 0;
  const send = (method, params = {}) => new Promise((res, rej) => {
    const id = ++n; const t = setTimeout(() => rej(new Error('timeout')), 60000);
    const h = ev => { const m = JSON.parse(ev.data); if (m.id === id) { clearTimeout(t); ws.removeEventListener('message', h); res(m); } };
    ws.addEventListener('message', h); ws.send(JSON.stringify({ id, method, params }));
  });
  return { ws, send };
}
let cur;
const ev = async expression => {
  for (let i = 0; i < 3; i++) {
    try { return (await cur.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result?.result?.value; }
    catch (e) { await sleep(1200); try { cur.ws.close(); } catch (x) { /* */ } cur = await rawSession(); }
  }
  throw new Error('devtools unreachable');
};
const waitFor = async (expr, ms = 20000) => { for (let t = 0; t < ms / 250; t++) { if (await ev(expr)) return true; await sleep(250); } return false; };
const click = sel => ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e || e.disabled) return false; e.click(); return true; })()`);
const clickText = (sel, t) => ev(`(() => { const e = [...document.querySelectorAll(${JSON.stringify(sel)})].find(x => x.textContent.includes(${JSON.stringify(t)})); if (!e || e.disabled) return false; e.click(); return true; })()`);
const text = sel => ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); return e ? e.textContent : null; })()`);
const apiGet = p => ev(`fetch('${p}').then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);
const apiPost = (p, b) => ev(`fetch('${p}', {method:'POST', body: ${JSON.stringify(JSON.stringify(b))}}).then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);

const runAs = (...a) => adb('shell', 'run-as', PKG, ...a);
function putFile(local, remote) { adb('push', local, '/data/local/tmp/m05_tmp'); runAs('cp', '/data/local/tmp/m05_tmp', remote); adb('shell', 'rm', '/data/local/tmp/m05_tmp'); }
function calls() { try { return runAs('cat', 'files/m05_mock_calls.txt').trim().split('\n').filter(Boolean); } catch (e) { return []; } }
function setMock(name) { if (name) putFile(path.join(FX, `mock_${name}.json`), 'files/m05_mock.json'); else { try { runAs('rm', '-f', 'files/m05_mock.json'); } catch (e) { /* */ } } try { runAs('rm', '-f', 'files/m05_mock_calls.txt'); } catch (e) { /* */ } }
function resetDb() {
  adb('shell', 'am', 'force-stop', PKG);
  for (const f of ['study.sqlite3-wal', 'study.sqlite3-shm', 'study.sqlite3-journal']) { try { runAs('rm', '-f', 'files/m02/data/' + f); } catch (e) { /* */ } }
  putFile(path.join(FX, 'study.sqlite3'), 'files/m02/data/study.sqlite3');
}
async function launch() {
  adb('shell', 'am', 'start', '-W', '-n', ACT, '-f', '0x10008000');
  await sleep(3000);
  cur = await rawSession();
  for (let i = 0; i < 60; i++) { try { if (await ev('typeof window.StudyBridge === "object" && document.readyState') === 'complete') break; } catch (e) { /* */ } await sleep(250); }
}
async function openSettings() {
  await click('aside nav button[data-view="settings"]');
  return waitFor(`!!document.querySelector('.m05-gemini .m05-key-status')`, 15000);
}
const pendingIds = async () => ((await apiGet('/api/pending')).body || []).map(p => p.attempt_id);
const attemptRow = async () => ((await apiGet('/api/history')).body || []).find(h => h.id === META.attempt_id);

// ---- native dialog helpers (uiautomator)
const nodes = () => dump();
async function waitDialog(ms = 10000) { for (let t = 0; t < ms / 400; t++) { const n = nodes(); if (n.find(x => x.text === 'Gemini API 키')) return n; await sleep(400); } return null; }
async function dialogEnter(value, button) {
  let n = await waitDialog(); if (!n) return false;
  const et = n.find(x => x.class === 'android.widget.EditText');
  if (value !== null) { tap(et); await sleep(300); adb('shell', 'input', 'text', value); await sleep(500); }
  n = nodes(); const b = n.find(x => x.text === button && x.class === 'android.widget.Button'); if (!b) return false;
  tap(b); return true;
}
const dialogGone = async () => { for (let t = 0; t < 20; t++) { if (!nodes().find(x => x.text === 'Gemini API 키')) return true; await sleep(300); } return false; };

async function scenario(mock, withKey = true) {
  resetDb(); setMock(mock);
  if (withKey) { /* key is kept in no_backup + Keystore across DB resets */ }
  await launch();
  return openSettings();
}

(async () => {
  adb('shell', 'am', 'start', '-W', '-n', ACT); await sleep(3000);
  // fresh state: no key, no mock (the real transport must never be used in this run)
  for (const d of ['no_backup/gemini_key.v1']) { try { runAs('rm', '-f', d); } catch (e) { /* */ } }
  setMock('ok');                                         // from here on EVERY request is answered by the mock (never the network)

  // ---------------- A: no key
  check('A0 panel rendered in settings (Android overlay)', await scenario('ok'));
  check('A1 status says key not set', (await text('.m05-gemini .m05-key-status')).includes('설정되지 않음'));
  check('A2 grade button disabled without key', await ev(`[...document.querySelectorAll('.m05-gemini button')].find(b => b.textContent.includes('Gemini로 평가')).disabled`));
  const g0 = await apiPost('/api/gemini/grade', { attempt_id: META.attempt_id, confirm: true });
  check('A3 grade without key -> 400 Korean, nothing sent', g0.status === 400 && /키/.test(g0.body.detail) && calls().length === 0, g0);
  check('A4 consent flag required (confirm missing/false -> 422)', (await apiPost('/api/gemini/grade', { attempt_id: META.attempt_id })).status === 422
    && (await apiPost('/api/gemini/grade', { attempt_id: META.attempt_id, confirm: false })).status === 422 && calls().length === 0);
  check('A5 extra field refused', (await apiPost('/api/gemini/grade', { attempt_id: META.attempt_id, confirm: true, url: 'https://x' })).status === 422);
  check('A6 status route', (await apiGet('/api/gemini/status')).body?.configured === false);

  // ---------------- B: native key entry
  await click('.m05-gemini .secondary');                 // "API 키 입력"
  check('B1 native dialog opens with warning text', !!(await waitDialog()) && nodes().some(x => (x.text || '').includes('Billing')));
  check('B2 invalid key rejected in the dialog (stays open)', (await dialogEnter('short', '저장')) && !!nodes().find(x => (x.text || '').includes('키 형식')));
  await dialogEnter(null, '취소');
  check('B3 cancel leaves the key unset', (await dialogGone()) && (await apiGet('/api/gemini/status')).body.configured === false);
  await click('.m05-gemini .secondary'); await waitDialog();
  check('B4 valid key saved natively', (await dialogEnter(KEY, '저장')) && await dialogGone());
  await sleep(1500);
  check('B5 status configured (page never sees the key)', (await apiGet('/api/gemini/status')).body?.configured === true);
  const nb = runAs('ls', 'no_backup').split('\n');
  check('B6 ciphertext lives in no_backup/, not in files/', nb.includes('gemini_key.v1') && !runAs('ls', 'files', 'files/m02').includes('gemini'));
  const leak = adb('shell', `run-as ${PKG} sh -c "grep -rl TESTONLY . 2>/dev/null; echo done"`).trim();
  check('B7 plaintext key appears nowhere in app-private storage', leak === 'done', leak);
  const lg = adb('logcat', '-d');
  check('B8 key never in logcat (apart from adbd echoing this test harness own `input text` command)', !lg.split('\n').some(l => l.includes('TESTONLY') && !/\sadbd\s+:/.test(l)));
  const dbg = await ev(`JSON.stringify(Object.keys(window).filter(k => /gemini|apikey|api_key/i.test(k)))`);
  check('B9 key not reachable from page JS (localStorage/globals)', !(await ev(`JSON.stringify(localStorage)`)).includes('TESTONLY') && dbg === '[]', dbg);

  // ---------------- C/D: consent, success, exactly one call
  check('C0 settings re-rendered with key', await openSettings() && await waitFor(`document.querySelector('.m05-key-status')?.textContent.includes('설정됨')`, 8000));
  await sleep(1500);                                      // let the page finish re-rendering the card after the key change
  await click('.m05-gemini .m05-row button');     // button without consent
  await sleep(700);
  check('C1 no consent checkbox -> no request, Korean hint', calls().length === 0 && (await text('.m05-row .note[role=status]')).includes('동의'));
  await click('.m05-gemini input[type=checkbox]');
  await click('.m05-gemini .m05-row button');
  check('D1 success: graded once (level 3) and attempt left pending list', await waitFor(`!document.querySelector('.m05-gemini .m05-row')`, 20000)
    && !(await pendingIds()).includes(META.attempt_id));
  const row = await attemptRow();
  check('D2 stored via existing path: status graded, level 3, source manual_import_unverified', row?.status === 'graded' && row.level === 3 && row.source === 'manual_import_unverified', row && { s: row.status, l: row.level, src: row.source });
  const c1 = calls();
  check('D3 exactly one mock call; header key hash matches; key not in request body', c1.length === 1 && c1[0].startsWith(KEYHASH + ',') && c1[0].endsWith(',false'), c1);
  const dup = await apiPost('/api/gemini/grade', { attempt_id: META.attempt_id, confirm: true });
  check('D4 re-grade of a graded attempt refused, no new call', dup.status === 409 && calls().length === 1, dup.status);
  check('D5 offline learning still works (stats/problems)', (await apiGet('/api/stats')).status === 200 && (await apiPost('/api/problems', {})).status === 200);

  // ---------------- E: duplicate concurrent click
  await scenario('slow_ok');
  const [r1, r2] = await ev(`Promise.all([1,2].map(() => fetch('/api/gemini/grade', {method:'POST', body: JSON.stringify({attempt_id:'${META.attempt_id}', confirm:true})}).then(async r => [r.status, (await r.json()).detail || (await 0) || null])))`);
  const sts = [r1[0], r2[0]].sort();
  check('E1 concurrent duplicate: one 200 and one 409 (single slot)', sts[0] === 200 && sts[1] === 409, [r1, r2]);
  const rowE = await attemptRow(); const gE = ((await apiGet('/api/history')).body || []).filter(h => h.id === META.attempt_id);
  check('E2 graded exactly once, one provider call', rowE?.status === 'graded' && gE.length === 1 && calls().length === 1);

  // ---------------- F: failures keep the answer pending, clear Korean text, one call, no auto retry
  for (const [mock, frag] of [['401', '401'], ['429', '429'], ['500', '서버 오류'], ['timeout', '시간이 초과'], ['offline', '인터넷'], ['malformed', '점수는 저장하지 않았'], ['blocked', '사용할 수 없습니다']]) {
    await scenario(mock);
    await click('.m05-gemini input[type=checkbox]');
    await click('.m05-gemini .m05-row button');
    const okMsg = await waitFor(`/${frag}/.test(document.querySelector('.m05-row .note[role=status]')?.textContent || '')`, 20000);
    const msg = await text('.m05-row .note[role=status]');
    await sleep(1500);
    check(`F ${mock}: Korean message shown (${frag}), pending kept, exactly one call (no auto retry), app usable`,
      okMsg && (await pendingIds()).includes(META.attempt_id) && calls().length === 1 && (await apiGet('/api/stats')).status === 200, msg);
    if (mock === '429') {                                // the retry is only by an explicit new user click
      setMock('ok');
      await click('.m05-gemini .m05-row button');
      check('F429b explicit second click works and grades once', await waitFor(`!document.querySelector('.m05-gemini .m05-row')`, 20000) && (await attemptRow())?.status === 'graded' && calls().length === 1);
    }
  }

  // ---------------- G: lifecycle
  await scenario('very_slow_ok');
  await click('.m05-gemini input[type=checkbox]');
  await click('.m05-gemini .m05-row button');
  await sleep(1500);
  await launch();                                        // page replaced (CLEAR_TASK relaunch) while the call is in flight
  await sleep(11000);
  check('G1 page replaced mid-call: late result is dropped, attempt still pending, nothing double-graded', (await pendingIds()).includes(META.attempt_id), await pendingIds());
  check('G2 slot released: app usable', (await apiGet('/api/stats')).status === 200 && await openSettings());
  setMock('ok');
  await click('.m05-gemini input[type=checkbox]');
  await click('.m05-gemini .m05-row button');
  check('G3 later explicit grade succeeds exactly once', await waitFor(`!document.querySelector('.m05-gemini .m05-row')`, 20000) && (await attemptRow())?.status === 'graded');
  await scenario('very_slow_ok');
  await click('.m05-gemini input[type=checkbox]');
  await click('.m05-gemini .m05-row button');
  await sleep(1500);
  adb('shell', 'am', 'force-stop', PKG);                 // process killed mid-call
  await sleep(1000); setMock('ok'); await launch(); await openSettings();
  check('G4 process killed mid-call: attempt pending on restart, offline learning intact', (await pendingIds()).includes(META.attempt_id) && (await apiGet('/api/stats')).status === 200);

  // ---------------- H: WebView stays network-closed
  const net = await ev(`fetch('https://generativelanguage.googleapis.com/v1beta/models').then(() => 'reached', () => 'blocked')`);
  check('H1 page cannot fetch any external URL', net === 'blocked', net);
  const loc = await ev(`(() => { try { location.href = 'https://example.com/'; } catch (e) {} return new Promise(r => setTimeout(() => r(location.origin), 1500)); })()`);
  check('H2 top-level navigation to an external site is blocked', loc === 'https://appassets.androidplatform.net', loc);

  // ---------------- I: key delete
  await openSettings(); await waitFor(`document.querySelector('.m05-key-status')?.textContent.includes('설정됨')`, 8000); await sleep(1500);
  await click('.m05-gemini .secondary'); await waitDialog();
  check('I1 native "키 삭제" clears the key', (await dialogEnter(null, '키 삭제')) && await dialogGone());
  await sleep(1500);
  check('I2 status unset and ciphertext file removed', (await apiGet('/api/gemini/status')).body?.configured === false && !runAs('ls', 'no_backup').includes('gemini_key'));
  setMock(null);

  console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${passes} fails=${fails}`);
  process.exit(fails ? 1 : 0);
})().catch(e => { console.log('FATAL', e.stack || e); process.exit(2); });
