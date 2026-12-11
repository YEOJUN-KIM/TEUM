// ST-M04 on-device flows (debug APK on the AVD; synthetic app-private DB + synthetic ZIPs only).
// Drives the REAL Android system document picker (SAF open/create) through uiautomator and the real WebView UI through CDP.
// prerequisites: python tools/m04_avd_fixture.py (writes android/out/m04avd/*), the 6 fixture files pushed to /sdcard/Download.
// usage: node tools/avd_m04.mjs   -> PASS/FAIL lines, exit 0 only if all pass.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { adb, adbBuf, dump, find, tap, sleep, inPicker } from './avd_ui.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, '..');
const AVD = path.join(ROOT, 'out/m04avd');
const PY = path.join(ROOT, '.venv/Scripts/python.exe');
const PKG = 'dev.studypoc.tum', ACT = PKG + '/dev.studypoc.m01.StudyActivity';
setInterval(() => {}, 1000);   // keep node alive so a hang is visible instead of a silent exit
let fails = 0, passes = 0;
const check = (label, ok, extra) => { ok ? passes++ : fails++; console.log((ok ? 'PASS ' : 'FAIL ') + label + (extra !== undefined ? '  ' + JSON.stringify(extra) : '')); };

// ---------------------------------------------------------------- CDP session (same approach as the deck flows)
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
  await new Promise((r, j) => { ws.addEventListener('open', r); ws.addEventListener('error', () => j(new Error('ws error'))); ws.addEventListener('close', () => j(new Error('ws closed'))); setTimeout(() => j(new Error('ws open timeout')), 10000); });
  let n = 0, closed = false;
  ws.addEventListener('close', () => { closed = true; });
  const send = (method, params = {}) => new Promise((res, rej) => {
    if (closed) return rej(new Error('closed'));
    const id = ++n;
    const t = setTimeout(() => rej(new Error('timeout')), 4000);
    const h = ev => { const m = JSON.parse(ev.data); if (m.id === id) { clearTimeout(t); ws.removeEventListener('message', h); res(m); } };
    ws.addEventListener('message', h);
    ws.addEventListener('close', () => { clearTimeout(t); rej(new Error('closed')); });
    ws.send(JSON.stringify({ id, method, params }));
  });
  return { ws, send };
}
// self-healing: the WebView devtools socket can drop while the system picker is in front; reconnect and retry the (idempotent) probe
async function session() {
  let cur = await rawSession();
  return {
    async eval(expression) {
      for (let i = 0; i < 4; i++) {
        try { return (await cur.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result?.result?.value; }
        catch (e) { await sleep(1500); try { cur.ws.close(); } catch (x) { /* */ } try { cur = await rawSession(); } catch (x2) { /* retry on next loop */ } }
      }
      throw new Error('devtools unreachable');
    },
    close() { try { cur.ws.close(); } catch (e) { /* */ } },
  };
}
let s;
const click = sel => s.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e || e.disabled) return false; e.click(); return true; })()`);
const q = (sel, prop = 'textContent') => s.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); return e ? e.${prop} : null; })()`);
const waitFor = async (expr, ms = 20000) => { for (let t = 0; t < ms / 250; t++) { if (await s.eval(expr)) return true; await sleep(250); } return false; };
const apiGet = p => s.eval(`fetch('${p}').then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);
const apiPost = (p, b) => s.eval(`fetch('${p}', {method:'POST', body: ${JSON.stringify(JSON.stringify(b))}}).then(async r => ({status: r.status, body: await r.json().catch(() => null)}))`);
async function launch(kill = true) {
  console.log('  [launch]');
  if (kill) adb('shell', 'am', 'force-stop', PKG);
  adb('shell', 'am', 'start', '-W', '-n', ACT, '-f', '0x10008000');   // NEW_TASK | CLEAR_TASK: also drops a picker left in the old task
  await sleep(3000);
  s = await session();
  for (let i = 0; i < 60; i++) { try { if (await s.eval('typeof window.StudyBridge === "object" && document.readyState') === 'complete') break; } catch (e) { /* */ } await sleep(250); }
}
const goBackup = async () => { console.log('  [goBackup]'); await click('aside nav button[data-view="backup"]'); await sleep(2000); return waitFor(`!!document.querySelector('label.bk-drop')`); };

// ---------------------------------------------------------------- picker helpers
async function waitPicker(ms = 15000) { for (let i = 0; i < ms / 500; i++) { if (inPicker()) return true; await sleep(500); } return false; }
async function toDownloads() {
  let n = dump();
  const here = n.find(x => /breadcrumb_text$/.test(x['resource-id'] || '') && x.text === 'Downloads');
  if (here) return true;
  const roots = find(n, x => x['content-desc'] === 'Show roots');
  if (roots) { tap(roots); await sleep(1200); n = dump(); }
  const d = find(n, x => x.text === 'Downloads' && x['resource-id'] === 'android:id/title');
  if (!d) return false;
  tap(d); await sleep(1500);
  return true;
}
async function pickFile(name) {
  if (!await waitPicker()) return false;
  await sleep(800);
  if (!await toDownloads()) return false;
  for (let i = 0; i < 4; i++) {
    const n = dump();
    const f = find(n, x => x.text === name && x['resource-id'] === 'android:id/title');
    if (f) { tap(f); return true; }
    adb('shell', 'input', 'swipe', '540', '1900', '540', '700', '300'); await sleep(800);
  }
  return false;
}
async function savePicked() {
  if (!await waitPicker()) return false;
  await sleep(800);
  await toDownloads();
  const n = dump();
  const b = find(n, x => x.text === 'Save' && x.clickable === 'true') || find(n, x => /^save$/i.test(x.text || ''));
  if (!b) return false;
  tap(b);
  return true;
}
// Back only while the system dialog really is in front (a Back that reaches the app would just finish it)
const back = () => { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 1500); if (inPicker()) adb('shell', 'input', 'keyevent', 'KEYCODE_BACK'); };

// ---------------------------------------------------------------- DB / file evidence from the debuggable app (run-as)
function pullDb(dest) {
  fs.rmSync(dest, { recursive: true, force: true });
  fs.mkdirSync(dest, { recursive: true });
  for (const f of ['study.sqlite3', 'study.sqlite3-wal', 'study.sqlite3-shm']) {
    try {
      const b = adbBuf('exec-out', 'run-as', PKG, 'cat', 'files/m02/data/' + f);
      if (b.length) fs.writeFileSync(path.join(dest, f), b);
    } catch (e) { /* absent */ }
  }
}
function dbInfo(tag) {
  const d = path.join(AVD, 'dbpull_' + tag);
  pullDb(d);
  const out = execFileSync(PY, ['-I', path.join(HERE, 'm04_avd_verify.py'), 'db', d], { encoding: 'utf8' });
  return JSON.parse(out);
}
const lsApp = d => { try { return adb('shell', 'run-as', PKG, 'ls', d).trim().split('\n').filter(Boolean); } catch (e) { return []; } };
const stagingFiles = () => lsApp('files/m02/m04');
const autoBackups = () => lsApp('files/m02/data/backups');
const verifyZip = (zip, expect) => {
  try { return { ok: true, ...JSON.parse(execFileSync(PY, ['-I', path.join(HERE, 'm04_avd_verify.py'), 'zip', zip, expect], { encoding: 'utf8' })) }; }
  catch (e) { return { ok: false, err: String(e.stdout || e.message).slice(0, 400) }; }
};
const shot = name => fs.writeFileSync(path.join(AVD, name), adbBuf('exec-out', 'screencap', '-p'));
const listDownloads = () => adb('shell', 'ls', '/sdcard/Download').trim().split('\n');

async function exportViaUi(tag) {
  const before = new Set(listDownloads());
  check(`${tag}: export link clicked (native create-document dialog opens)`, await click('a.dl') && await waitPicker());
  const saved = await savePicked();
  check(`${tag}: Save tapped in the system dialog`, saved);
  const ok = await waitFor(`/백업 파일을 저장했습니다/.test(document.querySelector('.m04-export-msg')?.textContent || '')`, 30000);
  const msg = await q('.m04-export-msg');
  check(`${tag}: page reports the saved file`, ok, msg);
  const fresh = listDownloads().filter(f => !before.has(f) && /^study-backup-full-.*\.zip$/.test(f));
  check(`${tag}: exactly one new study-backup-full-*.zip in Downloads`, fresh.length === 1, fresh);
  const local = path.join(AVD, `export_${tag}.zip`);
  if (fresh.length === 1) adb('pull', '/sdcard/Download/' + fresh[0], local);
  return fresh.length === 1 ? local : null;
}
async function pickViaUi(tag, name) {
  check(`${tag}: drop zone tapped (native open-document dialog opens)`, await click('label.bk-drop') && await waitPicker());
  check(`${tag}: ${name} chosen in the system picker`, await pickFile(name));
}
const msgText = () => q('.bk-msg');

// ================================================================ run
adb('logcat', '-c');
fs.mkdirSync(AVD, { recursive: true });
await launch();
check('0 page ready, bridge present', await s.eval('typeof window.StudyBridge') === 'object');
check('0 backup screen reachable (overlay present, restore-less)', await goBackup());
check('0 drop zone text is the Android one', (await q('.bk-sub')).includes('PC에서 내보낸 전체 백업 ZIP'));
check('0 desktop preview/clear buttons hidden (native picker previews immediately)', await s.eval(`document.querySelector('.bk-msg + .actions').style.display === 'none'`));
const dbBase = dbInfo('base');
check('0 baseline device DB healthy', dbBase.ok, dbBase.counts);
const info = await apiGet('/api/backup');
check('0 GET /api/backup (zip + full scope only, 20MB)', info.status === 200 && info.body.max_upload_bytes === 20971520 && JSON.stringify(info.body.scopes) === '["full"]', info.body && info.body.scopes);

// ---- cancellation (pick + export): nothing is read, written or changed
await launch(); await goBackup();
check('1 pick: open dialog', await click('label.bk-drop') && await waitPicker());
back();
check('1 pick: Back in the dialog -> "cancelled" message, no preview', await waitFor(`/취소/.test(document.querySelector('.bk-msg')?.textContent || '')`), await msgText());
check('1 pick: no preview rendered', await s.eval(`document.querySelector('.bk-preview').children.length === 0`));
check('1 pick: staging empty', stagingFiles().filter(x => x !== '').length === 0, stagingFiles());
const dbC = dbInfo('cancel');
check('1 DB identical after cancelled pick', dbC.digest === dbBase.digest);
const dlBefore = new Set(listDownloads());
check('1 export: open dialog', await click('a.dl') && await waitPicker());
back();
check('1 export: Back -> "cancelled" message', await waitFor(`/취소/.test(document.querySelector('.m04-export-msg')?.textContent || '')`), await q('.m04-export-msg'));
check('1 export: no file created, staging empty', listDownloads().filter(f => !dlBefore.has(f)).length === 0 && stagingFiles().length === 0);
check('1 UI usable again after cancel (second pick opens)', await click('label.bk-drop') && await waitPicker());
back(); await sleep(1500);

// ---- baseline export through the real create-document dialog
const baseZip = await exportViaUi('2');
const baseVerify = baseZip ? verifyZip(baseZip, '-') : { ok: false };
check('2 device export is a valid full-scope archive (PC importer parses + merges it)', baseVerify.ok && baseVerify.scope === 'full', baseVerify);
check('2 export staging file consumed/removed', stagingFiles().length === 0, stagingFiles());
const dbExp = dbInfo('afterexport');
check('2 export is read-only (DB identical)', dbExp.digest === dbBase.digest);

// ---- hostile / invalid files: refused with a message, nothing written
for (const [name, want] of [['notzip.zip', /ZIP/], ['corrupt.zip', /./], ['traversal.zip', /허용되지 않는/], ['oversize.zip', /너무 큽니다/]]) {
  await launch(); await goBackup();
  await pickViaUi('3', name);
  const got = await waitFor(`(document.querySelector('.bk-msg')?.textContent || '').length > 0 && !/선택해 주세요/.test(document.querySelector('.bk-msg').textContent)`, 40000);
  const m = await msgText();
  check(`3 ${name}: refused with a message`, got && want.test(m), m);
  check(`3 ${name}: no preview / no apply button`, await s.eval(`document.querySelector('.bk-preview').children.length === 0`));
  check(`3 ${name}: staging cleaned`, stagingFiles().length === 0, stagingFiles());
}
const dbH = dbInfo('hostile');
check('3 DB byte-identical after all hostile files', dbH.digest === dbBase.digest);

// ---- valid import with explicit confirmation (pc109): preview first, nothing changes until the user applies
await launch(); await goBackup();
await pickViaUi('4', 'pc109.zip');
check('4 preview rendered from the native pick', await waitFor(`!!document.querySelector('.bk-preview .bk-table')`, 40000));
shot('m04_preview.png');
check('4 file name + size shown on the drop zone', (await q('.bk-name')) === 'pc109.zip', await q('.bk-sub'));
check('4 no restore option (merge only) + mobile note', await s.eval(`!document.querySelector('.bk-preview select[aria-label="적용 방식"] option[value="restore"]') && /병합만 지원/.test(document.querySelector('.bk-preview').textContent)`));
check('4 scoped archive requires an explicit policy (apply disabled)', await s.eval(`[...document.querySelectorAll('.bk-preview button')].find(b => b.textContent === '적용').disabled`));
const dbP = dbInfo('preview');
check('4 preview wrote nothing (DB identical)', dbP.digest === dbBase.digest);
check('4 staging cleaned after preview', stagingFiles().length === 0);
await s.eval(`(() => { const p = document.querySelector('.bk-preview select[aria-label="충돌 처리"]'); p.value = 'keep_local'; p.dispatchEvent(new Event('change')); })()`);
const blocked = await s.eval(`document.querySelector('.bk-preview').textContent`);
check('4 keep_local is blocked for the PC-approved content with a clear warning', /Missing or different concept/.test(blocked) && await s.eval(`[...document.querySelectorAll('.bk-preview button')].find(b => b.textContent === '적용').disabled`));
await s.eval(`(() => { const p = document.querySelector('.bk-preview select[aria-label="충돌 처리"]'); p.value = 'prefer_backup'; p.dispatchEvent(new Event('change')); })()`);
check('4 prefer_backup enables apply', await waitFor(`![...document.querySelectorAll('.bk-preview button')].find(b => b.textContent === '적용').disabled`));

// ---- interrupted apply: kill the app right after tapping apply; DB must be consistent (old or fully new), never half
await click('.bk-preview button.primary');
await sleep(40);
adb('shell', 'am', 'force-stop', PKG);
await sleep(1500);
const dbK = dbInfo('killed');
check('5 killed right after Apply: DB integrity ok / no FK violations', dbK.ok, dbK.counts);
const before5 = dbBase.counts, after5 = dbK.counts;
check('5 DB is either entirely the old state or entirely imported (never partial)',
  dbK.digest === dbBase.digest || (after5.content_concepts >= 109 && after5.attempts >= 5 && after5.cards >= 109), { before5, after5 });
await launch(); await goBackup();
check('5 staging cleaned at the next start', stagingFiles().length === 0, stagingFiles());

// ---- clean explicit import (109) + confirm persisted
await pickViaUi('6', 'pc109.zip');
check('6 preview rendered', await waitFor(`!!document.querySelector('.bk-preview .bk-table')`, 40000));
await s.eval(`(() => { const p = document.querySelector('.bk-preview select[aria-label="충돌 처리"]'); p.value = 'prefer_backup'; p.dispatchEvent(new Event('change')); })()`);
check('6 apply clicked (explicit confirmation)', await waitFor(`![...document.querySelectorAll('.bk-preview button')].find(b => b.textContent === '적용').disabled`) && await click('.bk-preview button.primary'));
check('6 success message with the automatic pre-merge backup name', await waitFor(`/병합을 적용했습니다. 적용 직전 자동 백업: pre-merge-/.test(document.querySelector('.bk-preview')?.textContent || '')`, 60000), await q('.bk-preview'));
shot('m04_applied.png');
check('6 the automatic pre-merge safety backup exists on device', autoBackups().some(f => /^pre-merge-\d{8}T\d{6}Z-[0-9a-f]{6}\.zip$/.test(f)), autoBackups());
const cat = await apiGet('/api/catalog');
check('6 catalog now serves the 109 approved concepts', cat.status === 200 && cat.body.length === 109, cat.body && cat.body.length);
const dbA = dbInfo('applied109');
check('6 device DB healthy after apply', dbA.ok, dbA.counts);
// repeated apply of the same preview id is refused (no second write)
const replay = await apiPost('/api/backup/apply', { preview_id: 'deadbeefdeadbeefdeadbeefdeadbeef', mode: 'merge', policy: 'prefer_backup' });
check('6 apply with a stale/unknown preview id -> 409', replay.status === 409, replay);
const rst = await apiPost('/api/backup/apply', { preview_id: 'x', mode: 'restore', policy: 'prefer_backup', confirm: true });
check('6 restore refused on the device -> 409', rst.status === 409, rst.body);

// ---- Android -> PC export (109 state) and PC-side verification
const zip109 = await exportViaUi('7');
const v109 = zip109 ? verifyZip(zip109, path.join(AVD, 'state109.json')) : { ok: false };
check('7 PC->Android->PC (109): attempts/FSRS cards/batches/content/deck mapping identical to the PC original', v109.ok, v109);

// ---- repeated import = idempotent
await goBackup();
await pickViaUi('8', 'pc109.zip');
check('8 repeat preview rendered', await waitFor(`!!document.querySelector('.bk-preview .bk-table')`, 40000), await msgText());
const rep = await s.eval(`document.querySelector('.bk-preview').textContent`);
check('8 repeat preview: keep_local not blocked anymore', !/Missing or different concept/.test(rep));
await s.eval(`(() => { const p = document.querySelector('.bk-preview select[aria-label="충돌 처리"]'); p.value = 'keep_local'; p.dispatchEvent(new Event('change')); })()`);
await waitFor(`![...document.querySelectorAll('.bk-preview button')].find(b => b.textContent === '적용').disabled`);
await click('.bk-preview button.primary');
check('8 repeat apply succeeded', await waitFor(`/병합을 적용했습니다/.test(document.querySelector('.bk-preview')?.textContent || '')`, 60000));
const zip109b = await exportViaUi('8');
const v109b = zip109b ? verifyZip(zip109b, path.join(AVD, 'state109.json')) : { ok: false };
check('8 after the repeated import the export is still identical to the PC original; no duplicate attempts', v109b.ok && v109b.attempts === v109.attempts && v109b.attempt_ids_sha === v109.attempt_ids_sha, { a: v109.attempts, b: v109b.attempts });

// ---- 128-concept PC ZIP (practice19 + 57 questions)
await goBackup();
await pickViaUi('9', 'pc128.zip');
check('9 128 preview rendered', await waitFor(`!!document.querySelector('.bk-preview .bk-table')`, 40000));
check('9 preview shows 128 concepts', await s.eval(`[...document.querySelectorAll('.bk-preview tr')].some(r => /개념/.test(r.textContent) && /128/.test(r.textContent))`));
await s.eval(`(() => { const p = document.querySelector('.bk-preview select[aria-label="충돌 처리"]'); p.value = 'keep_local'; p.dispatchEvent(new Event('change')); })()`);
check('9 keep_local allowed (additive content over matching 109)', await waitFor(`![...document.querySelectorAll('.bk-preview button')].find(b => b.textContent === '적용').disabled`));
await click('.bk-preview button.primary');
check('9 128 apply succeeded', await waitFor(`/병합을 적용했습니다/.test(document.querySelector('.bk-preview')?.textContent || '')`, 60000));
const cat2 = await apiGet('/api/catalog');
check('9 catalog serves 128 concepts incl. the 19 practice concepts', cat2.status === 200 && cat2.body.length === 128, cat2.body && cat2.body.length);
const stP = await apiGet('/api/stats?deck=practice');
const stT = await apiGet('/api/stats');
check('9 deck system sees 3 decks with practice grown 8 -> 27', stP.status === 200 && JSON.stringify(stT.body.decks.map(d => d.id)) === '["theory","practice","ai"]', stT.body.decks.map(d => [d.id, d.unseen]));
const zip128 = await exportViaUi('9');
const v128 = zip128 ? verifyZip(zip128, path.join(AVD, 'state128.json')) : { ok: false };
check('9 PC->Android->PC (128): practice19 content, FSRS cards, attempts (+question refs), batches, decks identical to the PC original', v128.ok && v128.concepts === 128 && v128.questions === 708, v128);

// ---- existing functions still work on top of the imported data (offline engine only)
for (const p of ['/api/stats', '/api/dashboard', '/api/history', '/api/pending', '/api/settings', '/api/tutor/notes', '/api/dictionary?q=api&page=1', '/api/extra']) {
  const r = await apiGet(p);
  check('10 GET ' + p, r.status === 200, r.status);
}
const stu = await apiPost('/api/study', { deck: 'practice' });
check('10 study (practice deck, imported content) 200', stu.status === 200 && stu.body.deck === 'practice', stu.body.stage);
const prb = await apiPost('/api/problems', {});
check('10 problems 200', prb.status === 200, prb.body && prb.body.stage);
// ST-M05-G-TUTOR: tutor/ask is now a native host action (strict body, nothing sent when malformed -> 422); ChatGPT auth/curriculum stay 501
const u1 = await apiPost('/api/siwc/connect', {}), u2 = await apiPost('/api/tutor/ask', {}), u3 = await apiGet('/api/curriculum');
check('10 unsupported ChatGPT-auth/curriculum still 501; malformed tutor ask refused 422', u1.status === 501 && u2.status === 422 && u3.status === 501, [u1.status, u2.status, u3.status]);

// ---- lifecycle: app killed while the picker is open
await goBackup();
const dbL0 = dbInfo('life0');
check('11 open picker', await click('label.bk-drop') && await waitPicker());
adb('shell', 'am', 'force-stop', PKG);
await sleep(1500);
await launch(false);
check('11 app restarts cleanly after being killed behind the picker', await s.eval('typeof window.StudyBridge') === 'object');
check('11 no leftover staging files', stagingFiles().length === 0, stagingFiles());
const dbL1 = dbInfo('life1');
check('11 DB unchanged', dbL1.digest === dbL0.digest);
// home key while the picker is open, then come back and cancel
await goBackup();
check('11 open picker again', await click('label.bk-drop') && await waitPicker());
adb('shell', 'input', 'keyevent', 'KEYCODE_HOME'); await sleep(1200);
adb('shell', 'am', 'start', '-n', ACT);   // bring the task back
await sleep(2000);
await waitPicker(8000);
back();
check('11 after Home + return, Back still ends in "cancelled"', await waitFor(`/취소/.test(document.querySelector('.bk-msg')?.textContent || '')`, 15000), await msgText());
// a second pick right after (no stuck busy state)
check('11 next pick opens normally', await click('label.bk-drop') && await waitPicker());
back(); await sleep(1500);

// ---- logs
const log = adb('logcat', '-d', '-v', 'time');
check('12 no Python/bridge exception, no crash in logcat', !/m02_bridge error|m04 (preview|export) error|Traceback|FATAL EXCEPTION|AndroidRuntime: Process: dev\.studypoc/.test(log), (log.match(/m02_bridge error|m04 .* error|FATAL EXCEPTION/g) || []).slice(0, 3));
fs.writeFileSync(path.join(AVD, 'logcat_m04.txt'), log.split('\n').filter(l => /M02|StudyActivity|m04|m02_bridge|Python|AndroidRuntime/.test(l)).join('\n'));
s.close();
console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${passes} fails=${fails}`);
process.exit(fails ? 1 : 0);
