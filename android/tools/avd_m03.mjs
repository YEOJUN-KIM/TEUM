// ST-M03 on-device checks (debug APK on the AVD; synthetic app-private DB only): portrait bottom nav, deck picker,
// theory swipe (real touch events via CDP Input.dispatchTouchEvent), light/dark, narrow widths.
// usage: node tools/avd_m03.mjs   -> PASS/FAIL lines, exit 0 only if all pass.
import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const ADB = path.join(os.homedir(), 'AppData/Local/Android/Sdk/platform-tools/adb.exe');
const PKG = 'dev.studypoc.tum', ACT = PKG + '/dev.studypoc.m01.StudyActivity';
const OUT = path.resolve(import.meta.dirname, '../out');
const adb = (...a) => execFileSync(ADB, a, { encoding: 'utf8' }).replace(/\r/g, '');
const sleep = ms => new Promise(r => setTimeout(r, ms));
let fails = 0, passes = 0;
const check = (label, ok, extra) => { ok ? passes++ : fails++; console.log((ok ? 'PASS ' : 'FAIL ') + label + (extra !== undefined ? '  ' + JSON.stringify(extra) : '')); };
const pid = () => adb('shell', 'pidof', PKG).trim();

async function target() {
  for (let i = 0; i < 40; i++) {
    try {
      adb('forward', 'tcp:9333', 'localabstract:webview_devtools_remote_' + pid());
      const pg = (await (await fetch('http://localhost:9333/json')).json()).find(p => p.type === 'page');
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
  const s = {
    ws, send,
    async eval(expression) { const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); return r.result?.result?.value; },
    touch: (type, pts) => send('Input.dispatchTouchEvent', { type, touchPoints: pts }),
    // one-finger gesture in CSS px; steps move events, spread over ms
    async swipe(x0, y0, x1, y1, ms = 160, steps = 8) {
      await s.touch('touchStart', [{ x: x0, y: y0 }]);
      for (let i = 1; i <= steps; i++) { await s.touch('touchMove', [{ x: x0 + (x1 - x0) * i / steps, y: y0 + (y1 - y0) * i / steps }]); await sleep(ms / steps); }
      await s.touch('touchEnd', []);
      await sleep(60);
    },
    async tap(x, y) { await s.touch('touchStart', [{ x, y }]); await sleep(40); await s.touch('touchEnd', []); await sleep(60); },
    close() { try { ws.close(); } catch (e) { /* */ } }
  };
  return s;
}
async function waitReady(s) {
  for (let i = 0; i < 60; i++) { try { if ((await s.eval('typeof window.StudyBridge === "object" && document.readyState')) === 'complete') return true; } catch (e) { /* */ } await sleep(250); }
  return false;
}
const waitFor = async (s, expr, ms = 20000) => { for (let t = 0; t < ms / 250; t++) { if (await s.eval(expr)) return true; await sleep(250); } return false; };
const click = (s, sel) => s.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e || e.disabled) return false; e.click(); return true; })()`);
const q = (s, sel, prop = 'textContent') => s.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); return e ? e.${prop} : null; })()`);
const center = (s, sel) => s.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e) return null; const r = e.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height, l: r.left, t: r.top, b: r.bottom, r: r.right}; })()`);
const page = s => s.eval(`(document.querySelector('.theory-reader')||{dataset:{}}).dataset.page || null`);
const shot = file => writeFileSync(path.join(OUT, file), execFileSync(ADB, ['exec-out', 'screencap', '-p'], { maxBuffer: 1 << 26 }));
// count of bridge POST writes to batch/theory since a mark (shim wraps window.fetch; we wrap on top of it)
const install = s => s.eval(`(() => { if (window.__m03log) return true; window.__m03log = []; const f = window.fetch; window.fetch = function (i, o) { window.__m03log.push((o && o.method || 'GET') + ' ' + (typeof i === 'string' ? i : i.url)); return f.apply(this, arguments); }; return true; })()`);
const writes = s => s.eval(`window.__m03log.filter(x => x.startsWith('POST ') && x.includes('batch/theory')).length`);

adb('shell', 'wm', 'size', 'reset'); adb('shell', 'wm', 'density', 'reset');
adb('shell', 'am', 'force-stop', PKG); adb('logcat', '-c');
adb('shell', 'am', 'start', '-W', '-n', ACT);
await sleep(3000);
let s = await session();
check('0 page ready', await waitReady(s));
await s.eval(`localStorage.removeItem('study.deck'); localStorage.removeItem('theme')`);
await install(s);
check('0 overlay loaded (m03 class, __m03 api)', await s.eval(`document.documentElement.classList.contains('m03') && typeof window.__m03.classifySwipe === 'function'`));

// ---- bottom navigation (portrait phone)
check('1 viewport is portrait phone width', await s.eval(`innerWidth < 580 && innerHeight > innerWidth`), await s.eval(`[innerWidth, innerHeight]`));
const nav = await center(s, '#m03-nav');
check('1 bottom bar visible and anchored to the bottom', !!nav && nav.w >= (await s.eval('innerWidth')) - 1 && Math.abs(nav.b - (await s.eval('innerHeight'))) <= 1, nav);
check('1 original sidebar menu hidden', await s.eval(`getComputedStyle(document.querySelector('aside nav')).display === 'none'`));
check('1 bar has 4 menus + more (5 buttons)', await s.eval(`document.querySelectorAll('#m03-nav > button').length === 5`));
check('1 every button >= 44px touch target', await s.eval(`[...document.querySelectorAll('#m03-nav > button')].every(b => { const r = b.getBoundingClientRect(); return r.width >= 44 && r.height >= 44; })`));
check('1 no horizontal page scroll', await s.eval(`document.documentElement.scrollWidth <= innerWidth`));
check('1 study is current', (await q(s, '#m03-nav button[aria-current=page]', 'dataset.m03')) === 'study');
check('1 heading kept for assistive tech only (not visible)', await s.eval(`(() => { const r = document.querySelector('.intro').getBoundingClientRect(); return r.width <= 2 && r.height <= 2; })()`));
// menus reachable by real touch taps
for (const v of ['problems', 'dictionary', 'history', 'study']) {
  const c = await center(s, `#m03-nav button[data-m03="${v}"]`); await s.tap(c.x, c.y);
  check(`1 tap ${v}`, await waitFor(s, `document.querySelector('main').dataset.view === '${v}'`, 6000) && (await q(s, '#m03-nav button[aria-current=page]', 'dataset.m03')) === v);
}
{
  const c = await center(s, '#m03-more-btn'); await s.tap(c.x, c.y);
  check('1 more opens sheet with 3 items', await s.eval(`!document.getElementById('m03-more').hidden && document.querySelectorAll('#m03-more button').length === 3 && document.getElementById('m03-more-btn').getAttribute('aria-expanded') === 'true'`));
  check('1 sheet items notes/backup/settings', JSON.stringify(await s.eval(`[...document.querySelectorAll('#m03-more button')].map(b => b.dataset.m03)`)) === JSON.stringify(['notes', 'backup', 'settings']));
  const sc = await center(s, '#m03-more button[data-m03="settings"]'); await s.tap(sc.x, sc.y);
  check('1 settings reached from more; sheet closed; more marked current', await waitFor(s, `document.querySelector('main').dataset.view === 'settings'`, 6000)
    && await s.eval(`document.getElementById('m03-more').hidden && document.getElementById('m03-more-btn').getAttribute('aria-current') === 'page'`));
  const c2 = await center(s, '#m03-more-btn'); await s.tap(c2.x, c2.y);
  const bk = await center(s, '#m03-more button[data-m03="backup"]'); await s.tap(bk.x, bk.y);
  check('1 backup menu opens (existing mobile note)', await waitFor(s, `document.querySelector('main').dataset.view === 'backup'`, 6000));
  const c3 = await center(s, '#m03-more-btn'); await s.tap(c3.x, c3.y);
  const nt = await center(s, '#m03-more button[data-m03="notes"]'); await s.tap(nt.x, nt.y);
  check('1 notes reached', await waitFor(s, `document.querySelector('main').dataset.view === 'notes'`, 6000));
  const c4 = await center(s, '#m03-more-btn'); await s.tap(c4.x, c4.y);
  await s.tap(200, 300);   // outside tap closes the sheet
  check('1 outside tap closes sheet', await s.eval(`document.getElementById('m03-more').hidden`));
}
{ const c = await center(s, '#m03-nav button[data-m03="study"]'); await s.tap(c.x, c.y); }

// ---- deck picker
check('2 picker shows 3 decks', await waitFor(s, `document.querySelectorAll('.deck-card').length === 3`));
check('2 deck cards fit the width and are tall enough', await s.eval(`[...document.querySelectorAll('.deck-card')].every(b => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.height >= 56; })`));
shot('m03_picker_light.png');
{ const c = await center(s, '.deck-card[data-deck="ai"]'); await s.tap(c.x, c.y); }
check('2 AI deck selected by touch: header shows deck, empty state (expected supply)', await waitFor(s, `!!document.querySelector('.deck-current')`) && (await q(s, '.deck-current')) === 'AI 개발' && (await q(s, '#content .card.empty')) !== null, await q(s, '#content'));
{ const c = await center(s, '.deck-back'); await s.tap(c.x, c.y); }
check('2 back to chooser by touch', await waitFor(s, `document.querySelectorAll('.deck-card').length === 3`));
await sleep(2500);

// ---- theory page: swipe
{ const c = await center(s, '.deck-card[data-deck="theory"]'); await s.tap(c.x, c.y); }
check('3 theory reader open on page 1', await waitFor(s, `!!document.querySelector('.theory-reader')`) && (await page(s)) === '1');
check('3 stats: new theory counter shown', await waitFor(s, `document.querySelectorAll('#stats .stat').length >= 1`), await q(s, '#stats'));
await sleep(1500);
const W = await s.eval('innerWidth'), H = await s.eval('innerHeight');
const total = await s.eval(`Number((document.querySelector('.theory-progress')||{textContent:'0/0'}).textContent.split('/')[1])`);
check('3 batch has multiple pages', total >= 2, total);
const readerRect = await center(s, '.theory-card h2');
const yMid = Math.min(readerRect.y + 60, H - 200);
await install(s);
let w0 = await writes(s);
await s.swipe(60, yMid, 240, yMid);                    // right swipe on first page
check('3 first page: previous swipe is a no-op (no write, same page)', (await page(s)) === '1' && (await writes(s)) === w0);
await s.swipe(W - 60, yMid, W - 240, yMid + 6);        // left swipe -> next (understood)
check('3 left swipe advances to page 2 with exactly one write', await waitFor(s, `document.querySelector('.theory-reader').dataset.page === '2'`, 8000) && (await writes(s)) === w0 + 1, { page: await page(s), writes: (await writes(s)) - w0 });
await sleep(900);
w0 = await writes(s);
await s.swipe(60, yMid, 240, yMid);                    // right swipe -> previous (read-only)
check('3 right swipe returns to page 1 read-only (no write)', await waitFor(s, `document.querySelector('.theory-reader').dataset.page === '1'`, 8000) && (await writes(s)) === w0, { page: await page(s) });
await sleep(900);
// vertical scroll unaffected
await s.swipe(W / 2, H - 260, W / 2 + 10, 300, 200);
check('3 vertical drag does not navigate', (await page(s)) === '1' && (await writes(s)) === w0);
check('3 content scrolled vertically', await s.eval(`scrollY > 0 || document.documentElement.scrollTop > 0 || document.body.scrollTop > 0`), await s.eval('scrollY'));
await s.eval('scrollTo(0,0)'); await sleep(300);
// diagonal / short / slow
await s.swipe(W - 60, yMid, W - 100, yMid);            // 40px: below threshold
check('3 short swipe ignored', (await page(s)) === '1');
await s.swipe(W - 60, yMid, W - 220, yMid + 160, 200); // too diagonal
check('3 diagonal swipe ignored', (await page(s)) === '1');
await s.swipe(W - 60, yMid, W - 240, yMid, 1500, 12);  // too slow
check('3 slow drag ignored', (await page(s)) === '1');
await s.swipe(8, yMid, 200, yMid);                     // system-gesture edge start
check('3 edge-start swipe ignored (right)', (await page(s)) === '1');
await s.swipe(W - 8, yMid, W - 200, yMid);
check('3 edge-start swipe ignored (left)', (await page(s)) === '1' && (await writes(s)) === w0);
// interactive controls / text selection are not intercepted
const nb = await center(s, '.reader-next');
await s.swipe(nb.x, nb.y, nb.x - 150, nb.y);           // starts on the next button
check('3 swipe starting on a control is not treated as a swipe', (await page(s)) === '1' && (await writes(s)) === w0, { page: await page(s) });
await s.eval(`(() => { const p = document.querySelector('.theory-card .feedback p'); const r = document.createRange(); r.selectNodeContents(p); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); })()`);
await s.swipe(W - 60, yMid, W - 240, yMid);
check('3 active text selection blocks swipe', (await page(s)) === '1' && (await writes(s)) === w0);
await s.eval(`getSelection().removeAllRanges()`);
// duplicate swipes: two quick left swipes advance exactly one page (page 1 -> 2 is read-only navigation, so no write)
const w1 = await writes(s);
const sw1 = s.swipe(W - 60, yMid, W - 240, yMid, 80, 4);
await sw1; await s.swipe(W - 60, yMid + 10, W - 240, yMid + 10, 80, 4);
await sleep(1500);
check('3 two rapid left swipes advance only once (page 1 -> 2, no extra write)', (await page(s)) === '2' && (await writes(s)) === w1, { page: await page(s), writes: (await writes(s)) - w1 });
await sleep(900);
// fallback buttons still work
{ const p = await center(s, '.reader-prev'); await s.tap(p.x, p.y); }
check('3 prev button still works (accessible fallback)', await waitFor(s, `document.querySelector('.theory-reader').dataset.page === '1'`, 6000));
await sleep(700);
// walk to the last page via swipes; then left swipe on last page must not finish
let guard = 0;
while ((await page(s)) !== String(total) && guard++ < total + 2) {
  const cur = Number(await page(s));
  await s.swipe(W - 60, yMid, W - 240, yMid);
  await waitFor(s, `document.querySelector('.theory-reader').dataset.page === '${cur + 1}'`, 8000);
  await sleep(800);
}
check('3 reached last page by swipes', (await page(s)) === String(total), await page(s));
check('3 last page shows explicit finish', await s.eval(`!!document.querySelector('.reader-next.reader-finish')`));
const wl = await writes(s);
await s.swipe(W - 60, yMid, W - 240, yMid);
await sleep(900);
check('3 left swipe on last page does not finish (no write, same page)', (await page(s)) === String(total) && (await writes(s)) === wl);
shot('m03_theory_last_light.png');
{ const c = await center(s, '.reader-finish'); await s.tap(c.x, c.y); }
check('3 explicit finish by tap reaches quiz gate', await waitFor(s, `document.getElementById('content').textContent.includes('이론') && !document.querySelector('.theory-reader')`, 10000) && (await writes(s)) === wl + 1, await q(s, '#content'));
shot('m03_gate_light.png');

// ---- question flow regression (existing UI): open the quiz from the gate, answer an MCQ by touch
const startBtn = await s.eval(`(() => { const b = [...document.querySelectorAll('#content button')].find(x => /문제|풀/.test(x.textContent) && !x.disabled); return b ? b.textContent : null; })()`);
check('4 gate has a start-questions control', !!startBtn, startBtn);
await s.eval(`(() => { const b = [...document.querySelectorAll('#content button')].find(x => /문제|풀/.test(x.textContent) && !x.disabled); b.click(); })()`);
check('4 question rendered with options', await waitFor(s, `document.querySelectorAll('.option').length >= 2`, 15000), await q(s, '#content'));
{ const c = await center(s, '.option'); if (c) await s.tap(c.x, c.y); }
check('4 answer feedback shown (graded, FSRS stored)', await waitFor(s, `!!document.querySelector('.feedback, .option.correct, .option.wrong')`, 10000));
const st = await s.eval(`fetch('/api/stats').then(r => r.json())`);
check('4 graded attempt recorded in stats', st && st.graded >= 1, { graded: st && st.graded });
shot('m03_question_light.png');

// ---- dark mode + narrow widths
{ const c = await center(s, '#theme-toggle'); await s.tap(c.x, c.y); }
check('5 dark theme applied', await s.eval(`document.documentElement.dataset.theme === 'dark'`));
check('5 dark bar uses the dark surface', await s.eval(`getComputedStyle(document.getElementById('m03-nav')).backgroundColor !== 'rgb(255, 254, 249)'`), await s.eval(`getComputedStyle(document.getElementById('m03-nav')).backgroundColor`));
{ const c = await center(s, '#m03-nav button[data-m03="study"]'); await s.tap(c.x, c.y); }
await waitFor(s, `document.querySelectorAll('.deck-card').length === 3`);
shot('m03_picker_dark.png');
s.close();
for (const [size, dens, tag] of [['720x1600', '320', '360dp'], ['720x1280', '360', '320dp'], ['1080x2400', '420', '411dp']]) {
  adb('shell', 'wm', 'size', size); adb('shell', 'wm', 'density', dens);
  await sleep(2500);
  s = await session(); await waitReady(s);
  await waitFor(s, `!!document.getElementById('m03-nav')`);
  const m = await s.eval(`({w: innerWidth, sw: document.documentElement.scrollWidth, bw: document.getElementById('m03-nav').getBoundingClientRect().width, clip: [...document.querySelectorAll('#m03-nav button span')].some(x => x.scrollWidth > x.clientWidth + 1), over: [...document.querySelectorAll('main *')].some(x => x.getBoundingClientRect().right > innerWidth + 1 && getComputedStyle(x).position !== 'fixed')})`);
  check(`6 ${tag} no horizontal overflow, bar fits, labels not clipped`, m.sw <= m.w && Math.abs(m.bw - m.w) <= 1 && !m.clip && !m.over, m);
  shot(`m03_${tag}_dark.png`);
  await s.eval(`document.documentElement.dataset.theme = 'light'`); await sleep(300); shot(`m03_${tag}_light.png`);
  await s.eval(`localStorage.removeItem('theme'); document.documentElement.dataset.theme = 'dark'`);
  s.close();
}
adb('shell', 'wm', 'size', 'reset'); adb('shell', 'wm', 'density', 'reset');
await sleep(1500);
s = await session(); await waitReady(s);
await s.eval(`localStorage.removeItem('theme')`); s.close();
check('7 no Python/bridge exception in logcat', !/m02_bridge error|Traceback|FATAL EXCEPTION/.test(adb('logcat', '-d', '-v', 'time')));
console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${passes} fails=${fails}`);
process.exit(fails ? 1 : 0);
