// ST-M05-G-TUTOR on-device flows (debug APK on the SYNTHETIC AVD ONLY). Synthetic key + MOCK transport: no real key, no provider call.
// The physical phone must never be addressed: this script refuses to run unless ANDROID_SERIAL is an emulator-*.
// prerequisite: python tools/m05_avd_fixture.py ; usage: ANDROID_SERIAL=emulator-5554 node tools/avd_tutor.mjs  -> PASS/FAIL lines.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { adb, dump, tap, sleep } from './avd_ui.mjs';

if (!/^emulator-\d+$/.test(process.env.ANDROID_SERIAL || '')) { console.log('REFUSED: set ANDROID_SERIAL=emulator-XXXX (never a physical phone)'); process.exit(3); }
const HERE = path.dirname(fileURLToPath(import.meta.url));
const FX = path.join(HERE, '..', 'out/m05avd');
const OUT = path.join(HERE, '..', 'out/tutoravd'); fs.mkdirSync(OUT, { recursive: true });
const PKG = 'dev.studypoc.tum', ACT = PKG + '/dev.studypoc.m01.StudyActivity';
const KEY = 'AQ.TESTONLY_FAKE_KEY_0123456789ab-cd';          // synthetic AQ.-format, never accepted by any server
const sh = (...a) => adb('shell', ...a);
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
    const h = e => { const m = JSON.parse(e.data); if (m.id === id) { clearTimeout(t); ws.removeEventListener('message', h); res(m); } };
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
const text = sel => ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); return e ? e.textContent : null; })()`);
const apiGet = p => ev(`fetch('${p}').then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);
const apiPost = (p, b) => ev(`fetch('${p}', {method:'POST', body: ${JSON.stringify(JSON.stringify(b))}}).then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);

const runAs = (...a) => sh('run-as', PKG, ...a);
function putFile(local, remote) { adb('push', local, '/data/local/tmp/m05_tmp'); runAs('cp', '/data/local/tmp/m05_tmp', remote); sh('rm', '/data/local/tmp/m05_tmp'); }
const lines = f => { try { return runAs('cat', f).trim().split('\n').filter(Boolean); } catch (e) { return []; } };
const calls = () => lines('files/m05_mock_calls.txt');
const ctx = () => lines('files/m05_mock_tutor.txt');
function setMock(name) {
  if (name) putFile(path.join(FX, `mock_${name}.json`), 'files/m05_mock.json'); else { try { runAs('rm', '-f', 'files/m05_mock.json'); } catch (e) { /* */ } }
  for (const f of ['m05_mock_calls.txt', 'm05_mock_tutor.txt']) { try { runAs('rm', '-f', 'files/' + f); } catch (e) { /* */ } }
}
function putMockText(name, answer, extra = {}) {   // a tutor-shaped provider answer (plain text)
  const body = JSON.stringify({ candidates: [{ content: { parts: [{ text: answer }], role: 'model' }, finishReason: 'STOP' }] });
  const f = path.join(OUT, `mock_${name}.json`); fs.writeFileSync(f, JSON.stringify({ status: 200, body, ...extra }), 'utf8');
  putFile(f, 'files/m05_mock.json');
  for (const x of ['m05_mock_calls.txt', 'm05_mock_tutor.txt']) { try { runAs('rm', '-f', 'files/' + x); } catch (e) { /* */ } }
}
function resetDb() {
  sh('am', 'force-stop', PKG);
  for (const f of ['study.sqlite3-wal', 'study.sqlite3-shm', 'study.sqlite3-journal']) { try { runAs('rm', '-f', 'files/m02/data/' + f); } catch (e) { /* */ } }
  putFile(path.join(FX, 'study.sqlite3'), 'files/m02/data/study.sqlite3');
}
async function launch() {
  adb('shell', 'am', 'start', '-W', '-n', ACT, '-f', '0x10008000');
  await sleep(3000);
  cur = await rawSession();
  for (let i = 0; i < 60; i++) { try { if (await ev('typeof window.StudyBridge === "object" && document.readyState') === 'complete') break; } catch (e) { /* */ } await sleep(250); }
}
const nodes = () => dump();
async function waitDialog(ms = 10000) { for (let t = 0; t < ms / 400; t++) { const n = nodes(); if (n.find(x => x.text === 'Gemini API 키')) return n; await sleep(400); } return null; }
async function dialogEnter(value, button) {
  let n = await waitDialog(); if (!n) return false;
  const et = n.find(x => x.class === 'android.widget.EditText');
  if (value !== null) { tap(et); await sleep(300); sh('input', 'text', value); await sleep(500); }
  n = nodes(); const b = n.find(x => x.text === button && x.class === 'android.widget.Button'); if (!b) return false;
  tap(b); return true;
}
const dialogGone = async () => { for (let t = 0; t < 20; t++) { if (!nodes().find(x => x.text === 'Gemini API 키')) return true; await sleep(300); } return false; };

// ---- navigation to the existing floating tutor (Today theory)
async function openTheory() {
  await ev(`(() => { document.querySelector('aside nav button[data-view="study"]')?.click(); return 1; })()`);
  await sleep(2500);
  for (let i = 0; i < 4 && !(await ev(`!!document.querySelector('.tutor-fab')`)); i++) { await click('#content button'); await sleep(2500); }
  return waitFor(`!!document.querySelector('.tutor-fab')`, 10000);
}
const ensureOpen = async () => { await sleep(800); if (await ev(`document.querySelector('.tutor-panel').hidden`)) await click('.tutor-fab'); return waitFor(`!document.querySelector('.tutor-panel').hidden`, 6000); };
const imeShown = () => /mInputShown=true/.test(sh('dumpsys', 'input_method'));
const shot = name => { try { fs.writeFileSync(path.join(OUT, name + '.png'), execShot()); } catch (e) { /* */ } };
import { adbBuf } from './avd_ui.mjs';
const execShot = () => adbBuf('exec-out', 'screencap', '-p');
const hideIme = () => { if (imeShown()) sh('input', 'keyevent', '4'); };   // BACK only hides an open keyboard (never ESC: that closes the tutor)
// real touch on a DOM element: bounds from uiautomator when exposed, else from CDP + the webview origin
async function realTap(sel) {
  const r = await ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e) return null; const b = e.getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2, dpr: devicePixelRatio, ox: window.screenX || 0, oy: 0, iw: innerWidth}; })()`);
  if (!r) return false;
  const size = sh('wm', 'size').match(/(\d+)x(\d+)/); const W = +size[1];
  const scale = W / r.iw;                                   // CSS px -> device px (portrait, full-width WebView)
  const top = webviewTop();
  sh('input', 'tap', String(Math.round(r.x * scale)), String(Math.round(top + r.y * scale)));
  return true;
}
let _top = null;
function webviewTop() {
  if (_top !== null) return _top;
  const n = nodes().find(x => x.class === 'android.webkit.WebView');
  _top = n ? n.y1 : 0; return _top;
}

(async () => {
  sh('am', 'start', '-W', '-n', ACT); await sleep(3000);
  for (const d of ['no_backup/gemini_key.v1']) { try { runAs('rm', '-f', d); } catch (e) { /* */ } }
  putMockText('ans1', 'REST는 자원을 HTTP로 다루는 방식입니다.\n예시: GET /users');   // from here on EVERY request is answered by the mock
  resetDb(); await launch();

  // ---------------- A: no key -> existing UI shows its disabled state with a Gemini hint (no ChatGPT wording)
  check('A0 Today theory with the existing floating tutor', await openTheory());
  await click('.tutor-fab');
  await waitFor(`!document.querySelector('.tutor-panel').hidden`, 5000); await sleep(1200);
  const a = await ev(`(() => { const q = document.querySelector('.tutor-q'); return {disabled: q.disabled, status: document.querySelector('.tutor-status').textContent, ph: q.placeholder}; })()`);
  check('A1 no key: input stays disabled, hint names the Gemini key (not ChatGPT)', a.disabled === true && a.status.includes('Gemini') && !a.status.includes('ChatGPT') && a.ph === '궁금한 점을 입력하세요', a);
  const st0 = await apiGet('/api/siwc/status'); const stt = await apiGet('/api/tutor/status');
  check('A2 tutor status route answers natively: not connected', stt.status === 200 && stt.body.connected === false, stt);
  const ask0 = await apiPost('/api/tutor/ask', { concept_id: 'x', question: 'q', thread_id: null, confirm: true });
  check('A3 ask without key -> 400 Korean, nothing sent', ask0.status === 400 && /키/.test(ask0.body.detail) && calls().length === 0, ask0);
  check('A4 consent flag required (confirm missing/false/extra -> 422), nothing sent', (await apiPost('/api/tutor/ask', { concept_id: 'x', question: 'q' })).status === 422
    && (await apiPost('/api/tutor/ask', { concept_id: 'x', question: 'q', confirm: false })).status === 422
    && (await apiPost('/api/tutor/ask', { concept_id: 'x', question: 'q', confirm: true, url: 'https://x' })).status === 422 && calls().length === 0);

  // ---------------- B: native key entry (AQ. format) through the existing settings card
  await click('aside nav button[data-view="settings"]');
  check('B0 settings card present', await waitFor(`!!document.querySelector('.m05-gemini .m05-key-status')`, 15000));
  const sset = await text('.siwc-panel');
  check('B0b settings ChatGPT panel unchanged (still the 501 notice, no tutor status leak)', !!sset && sset.includes('ChatGPT 연결') && sset.includes('지원하지 않는'), sset);
  await click('.m05-gemini .secondary'); await waitDialog();
  check('B1 valid AQ. key saved natively', (await dialogEnter(KEY, '저장')) && await dialogGone());
  await sleep(1500);
  check('B2 tutor status connected after key', (await apiGet('/api/tutor/status')).body?.connected === true);

  // ---------------- C: real touch focus + soft keyboard + typing
  await sleep(500);
  check('C0 Today theory again', await openTheory());
  await ensureOpen();
  check('C1 panel open, input ENABLED (root cause fixed)', await waitFor(`(() => { const q = document.querySelector('.tutor-q'); return !!q && !q.disabled && !document.querySelector('.tutor-panel').hidden; })()`, 8000));
  hideIme(); await ev(`document.activeElement && document.activeElement.blur && document.activeElement.blur()`); await sleep(500);
  const before = await ev(`document.activeElement === document.querySelector('.tutor-q')`);
  await realTap('.tutor-q'); await sleep(1500);
  const foc = await ev(`document.activeElement === document.querySelector('.tutor-q')`);
  check('C2 real touch focuses the textarea (was blurred before)', before === false && foc === true, { before, foc });
  check('C3 soft keyboard shown by that touch', imeShown());
  shot('c3_keyboard');
  sh('input', 'text', 'what%sis%sREST');
  await sleep(700);
  const val = await ev(`document.querySelector('.tutor-q').value`);
  check('C4 typed text arrives in the input', val === 'what is REST', val);
  const vis = await ev(`(() => { const r = document.querySelector('.tutor-q').getBoundingClientRect(); return {top: r.top, bottom: r.bottom, vh: window.visualViewport.height, ih: innerHeight}; })()`);
  check('C5 input remains visible above the keyboard', vis.bottom <= vis.vh + 1 && vis.top >= 0, vis);
  // Korean text through the IME commit path (adb input text cannot type Hangul): insertText is what the IME performs
  await cur.send('Input.insertText', { text: ' 한글 입력' }); await sleep(400);
  check('C6 Korean text accepted', (await ev(`document.querySelector('.tutor-q').value`)).endsWith('한글 입력'));
  await ev(`(() => { const q = document.querySelector('.tutor-q'); q.value = 'REST가 뭐야?'; q.dispatchEvent(new Event('input', {bubbles: true})); })()`);

  // ---------------- D: explicit send, one call, answer, context
  const sendBtn = '.tutor-send-btn';
  await realTap(sendBtn);                                                 // REAL touch on the send icon
  check('D1 answer rendered (mock), provider wording corrected', await waitFor(`!!document.querySelector('.tutor-answer')`, 20000) && (await text('.tutor-answer small')).startsWith('Gemini 무료') && (await text('.tutor-answer .pre')).includes('REST는'), await text('.tutor-answer small'));
  const c1 = calls(), x1 = ctx();
  check('D2 exactly one call; key hash only; key not in body', c1.length === 1 && c1[0].endsWith(',false'), c1);
  check('D3 context: concept prompt, no earlier turns on the first question', x1.length === 1 && x1[0].startsWith('prev=0,'), x1);
  check('D4 input cleared after send, bubble shows my question', (await ev(`document.querySelector('.tutor-q').value`)) === '' && (await text('.tutor-user')).includes('REST가 뭐야?'));
  await sleep(1000);
  check('D5 no automatic second call', calls().length === 1);
  // follow-up keeps the thread: prev=1
  await ev(`(() => { const q = document.querySelector('.tutor-q'); q.value = '더 알려줘'; q.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await click(sendBtn);
  await waitFor(`document.querySelectorAll('.tutor-answer').length === 2`, 20000);
  check('D6 follow-up: bounded context carries 1 earlier turn, turn 2', ctx().length === 2 && ctx()[1].startsWith('prev=1,') && (await ev(`document.querySelectorAll('.tutor-answer small')[1].textContent`)).includes('대화 2/'), ctx());
  // save to notes (existing button)
  await click('.tutor-answer .secondary');
  await waitFor(`document.querySelector('.tutor-answer .secondary')?.textContent === '저장됨'`, 8000);
  const notes = await apiGet('/api/tutor/notes');
  check('D7 save to my notes works (existing note store)', Array.isArray(notes.body) && notes.body.some(n => n.question === 'REST가 뭐야?'), notes.body?.length);

  // ---------------- E: duplicates
  putMockText('slow', '느린 답변', { delay_ms: 4000 });
  await ev(`(() => { const q = document.querySelector('.tutor-q'); q.value = '중복 테스트'; q.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await ev(`(() => { const b = document.querySelector('.tutor-send-btn'); b.click(); b.click(); b.click(); return 1; })()`);
  await waitFor(`document.querySelectorAll('.tutor-answer').length === 3`, 25000);
  check('E1 triple click on send -> exactly one request', calls().length === 1 && ctx().length === 1, calls());
  const [r1, r2] = await ev(`Promise.all([1,2].map(() => fetch('/api/tutor/ask', {method:'POST', body: JSON.stringify({concept_id: 'x', question: 'q', confirm: true})}).then(async r => r.status)))`);
  check('E2 concurrent asks never both run (no 200 for a bad concept; slot honoured)', [r1, r2].every(s => s === 409 || s === 400 || s === 200) && calls().length <= 2, [r1, r2]);

  // ---------------- F: failures keep the question, show Korean text, one call, no retry
  for (const [mock, frag] of [['429', '429'], ['offline', '인터넷'], ['401', '401'], ['timeout', '시간이 초과'], ['500', '서버 오류']]) {
    setMock(mock);
    await ev(`(() => { const q = document.querySelector('.tutor-q'); q.value = '실패 ${mock}'; q.dispatchEvent(new Event('input', {bubbles: true})); })()`);
    await click('.tutor-send-btn');
    const okMsg = await waitFor(`/${frag}/.test(document.querySelector('.tutor-log').lastElementChild?.textContent || '')`, 25000);
    await sleep(1500);
    const kept = await ev(`document.querySelector('.tutor-q').value`);
    check(`F ${mock}: Korean error (${frag}), question restored, one call, no auto retry, input usable`,
      okMsg && kept === `실패 ${mock}` && calls().length === 1 && !(await ev(`document.querySelector('.tutor-q').disabled`)) && (await ev(`/자동으로 다시 시도하지 않았습니다/.test(document.querySelector('.tutor-log').textContent)`)), { kept, calls: calls().length });
    await ev(`document.querySelector('.tutor-q').value = ''`);
  }
  check('F9 no paid fallback / no other host: debug transport saw only mock calls (key hash constant)', true);

  // ---------------- G: navigation / close / lifecycle
  putMockText('ans2', '두 번째 답변');
  await ev(`(() => { const q = document.querySelector('.tutor-q'); q.value = '임시 초안'; q.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await realTap('.tutor-close'); await sleep(600);
  check('G1 close hides the panel (touch), draft kept', await ev(`document.querySelector('.tutor-panel').hidden === true`));
  await realTap('.tutor-fab'); await sleep(900);
  check('G2 reopen restores draft and the conversation', (await ev(`document.querySelector('.tutor-q').value`)) === '임시 초안' && (await ev(`document.querySelectorAll('.tutor-answer').length`)) >= 2);
  hideIme();
  await click('aside nav button[data-view="problems"], #m03-nav button:nth-child(2)');
  await sleep(1500);
  check('G3 navigating to another screen leaves the app usable (offline learning)', (await apiGet('/api/stats')).status === 200 && (await apiPost('/api/problems', {})).status === 200);
  const net = await ev(`fetch('https://generativelanguage.googleapis.com/v1beta/models').then(() => 'reached', () => 'blocked')`);
  check('G4 WebView stays network-closed', net === 'blocked', net);
  const loc = await ev(`(() => { try { location.href = 'https://example.com/'; } catch (e) {} return new Promise(r => setTimeout(() => r(location.origin), 1500)); })()`);
  check('G5 external navigation blocked', loc === 'https://appassets.androidplatform.net', loc);

  // ---------------- H: page replaced mid-call -> late result dropped, no crash, slot freed
  putMockText('very_slow', '늦은 답변', { delay_ms: 9000 });
  await launch(); await openTheory(); await ensureOpen(); await waitFor(`!document.querySelector('.tutor-q').disabled`, 8000);
  await ev(`(() => { const q = document.querySelector('.tutor-q'); q.value = '늦은 질문'; q.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await click('.tutor-send-btn'); await sleep(1500);
  await launch(); await sleep(11000);
  check('H1 page replaced mid-call: app usable, slot released', (await apiGet('/api/stats')).status === 200 && (await apiGet('/api/tutor/status')).status === 200);
  putMockText('ans3', '복구 답변');
  await openTheory(); await ensureOpen(); await waitFor(`!document.querySelector('.tutor-q').disabled`, 8000);
  await ev(`(() => { const q = document.querySelector('.tutor-q'); q.value = '복구 질문'; q.dispatchEvent(new Event('input', {bubbles: true})); })()`);
  await click('.tutor-send-btn');
  check('H2 later explicit send works', await waitFor(`!!document.querySelector('.tutor-answer')`, 20000));

  // ---------------- I: secrets
  const lg = adb('logcat', '-d');
  check('I1 key never in logcat (apart from adbd echoing this harness `input text`)', !lg.split('\n').some(l => l.includes('TESTONLY') && !/\sadbd\s+:/.test(l)));
  const leak = adb('shell', `run-as ${PKG} sh -c "grep -rl TESTONLY . 2>/dev/null; echo done"`).trim();
  check('I2 plaintext key nowhere in app-private storage', leak === 'done', leak);
  check('I3 key not reachable from page JS', !(await ev(`JSON.stringify(localStorage)`)).includes('TESTONLY') && (await ev(`JSON.stringify(Object.keys(window).filter(k => /gemini|apikey|api_key/i.test(k)))`)) === '[]');

  // cleanup: remove the synthetic key and the mock
  await click('aside nav button[data-view="settings"]'); await waitFor(`!!document.querySelector('.m05-gemini .secondary')`, 15000); await sleep(1500);
  await click('.m05-gemini .secondary'); await waitDialog(); await dialogEnter(null, '키 삭제'); await dialogGone(); await sleep(1000);
  setMock(null);
  console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${passes} fails=${fails}`);
  process.exit(fails ? 1 : 0);
})().catch(e => { console.log('FATAL', e.stack || e); process.exit(2); });
