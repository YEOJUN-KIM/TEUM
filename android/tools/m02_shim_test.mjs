// Synthetic node test of app/src/main/web/m02-shim.js against a scripted fake StudyBridge with fake timers.
// No network, no DB. usage: node tools/m02_shim_test.mjs   (exit 0 only if every check passes)
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(here, '../app/src/main/web/m02-shim.js'), 'utf8');
let fails = 0, passes = 0;
const check = (label, ok, extra) => { ok ? passes++ : fails++; console.log((ok ? 'PASS ' : 'FAIL ') + label + (ok ? '' : '  ' + JSON.stringify(extra))); };

// One "page": fresh shim instance + fake bridge + fake clock. Recreation == making a new page.
function newPage() {
  const sent = [];                                   // every envelope the shim posted to native
  const timers = new Map(); let tid = 0;
  const bridge = { postMessage: s => sent.push(JSON.parse(s)), onmessage: null };
  const ctx = {
    StudyBridge: bridge, Response, URL, TextEncoder, JSON, Promise, Map, Set, Number, String, Object,
    location: new URL('https://appassets.androidplatform.net/'),
    document: { getElementById: () => null },
    setTimeout: (fn, ms) => { timers.set(++tid, { fn, ms }); return tid; },
    clearTimeout: id => timers.delete(id),
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  const reply = (id, status, body) => bridge.onmessage({ data: JSON.stringify({ id: String(id), status, body }) });
  const fireTimeout = () => { const [id, t] = [...timers].find(([, t]) => t.ms === 60000) || []; if (t) { timers.delete(id); t.fn(); } return !!t; };
  const replyLast = (status, body) => reply(sent[sent.length - 1].id, status, body);
  const posts = () => sent.filter(m => m.method === 'POST').length;
  const call = (method, p, body) => ctx.fetch('https://appassets.androidplatform.net' + p, { method, body });
  const flush = () => new Promise(r => setImmediate(r));
  return { sent, bridge, reply, replyLast, fireTimeout, posts, call, flush };
}
const st = async r => ({ status: r.status, body: await r.json() });

// 1. normal success
{
  const p = newPage();
  const f = p.call('POST', '/api/settings/reset', '{}'); p.reply(1, 200, { ok: 1 });
  const r = await st(await f);
  check('success resolves 200', r.status === 200 && r.body.ok === 1);
  const f2 = p.call('POST', '/api/settings/reset', '{}'); p.reply(2, 200, {});
  check('second POST allowed after success', (await st(await f2)).status === 200 && p.posts() === 2);
}
// 2. timeout -> blocked; GET still allowed; no duplicate write sent
{
  const p = newPage();
  const f = p.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}');
  check('timer armed', p.fireTimeout());
  const r = await st(await f);
  check('timeout => 504 outcome_unknown', r.status === 504 && r.body.outcome_unknown === true);
  const blocked = await st(await p.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'));
  check('second POST blocked locally (503 executed:false)', blocked.status === 503 && blocked.body.executed === false);
  check('no duplicate/blind-retry write: still exactly 1 POST sent', p.posts() === 1);
  const g = p.call('GET', '/api/stats'); p.reply(2, 200, { s: 1 });
  check('GET still allowed while write unresolved', (await st(await g)).status === 200);
  check('GET 200 does NOT unblock a still-unanswered (hung) write', (await st(await p.call('POST', '/api/settings/reset', '{}'))).status === 503);
  // late SUCCESS resolves
  p.reply(1, 200, { done: 1 });
  const f3 = p.call('POST', '/api/settings/reset', '{}'); await p.flush();
  check('late success resolves: next POST sent', p.posts() === 2);
  p.replyLast(200, {}); await f3;
}
// 3. late definite errors resolve; late indeterminate error does not
{
  const p = newPage();
  let f = p.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); p.fireTimeout(); await f;
  p.reply(1, 409, { detail: 'domain' });
  const f2 = p.call('POST', '/api/settings/reset', '{}'); await p.flush();
  check('late 409 (definite) resolves', p.posts() === 2); p.reply(2, 200, {}); await f2;

  const q = newPage();
  f = q.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); q.fireTimeout(); await f;
  q.reply(1, 503, { detail: 'queue', executed: false });
  const f3 = q.call('POST', '/api/settings/reset', '{}'); await q.flush();
  check('late 503 executed:false resolves', q.posts() === 2); q.reply(2, 200, {}); await f3;

  const x = newPage();
  f = x.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); x.fireTimeout(); await f;
  x.reply(1, 500, { detail: 'internal' });                                  // indeterminate: write may have committed
  check('late 500 (indeterminate) does NOT resolve', (await st(await x.call('POST', '/api/settings/reset', '{}'))).status === 503 && x.posts() === 1);
  check('late 500 + write blocked: POST count still 1 (no retry)', x.posts() === 1);
  const g = x.call('GET', '/api/stats'); x.reply(2, 200, {}); await g;    // read AFTER the indeterminate answer
  const f4 = x.call('POST', '/api/settings/reset', '{}'); await x.flush();
  check('read-only reconciliation after late 500 unblocks', x.posts() === 2); x.replyLast(200, {}); await f4;
}
// 4. read that was issued BEFORE the indeterminate answer cannot reconcile it
{
  const p = newPage();
  let f = p.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); p.fireTimeout(); await f;   // id 1
  const g = p.call('GET', '/api/stats');                                                                // id 2 (issued before the late 500)
  p.reply(1, 500, { detail: 'internal' });
  p.reply(2, 200, {}); await g;
  check('older read does not reconcile', (await st(await p.call('POST', '/api/settings/reset', '{}'))).status === 503);
  const g2 = p.call('GET', '/api/stats'); p.replyLast(200, {}); await g2;                                // id 4 (after)
  const f5 = p.call('POST', '/api/settings/reset', '{}'); await p.flush();
  check('newer read reconciles', p.posts() === 2); p.replyLast(200, {}); await f5;
}
// 5. immediate (non-timeout) indeterminate error
{
  const p = newPage();
  const f = p.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); p.reply(1, 500, { detail: 'internal' });
  const r = await st(await f);
  check('immediate 500 delivered to caller', r.status === 500);
  check('then POST blocked', (await st(await p.call('POST', '/api/settings/reset', '{}'))).status === 503 && p.posts() === 1);
  const g = p.call('GET', '/api/dashboard'); p.reply(2, 200, {}); await g;
  const f2 = p.call('POST', '/api/settings/reset', '{}'); await p.flush();
  check('reconciled by later GET 200', p.posts() === 2); p.replyLast(200, {}); await f2;
  // 4xx / executed:false do not block
  const q = newPage();
  let a = q.call('POST', '/api/answer', '{}'); q.reply(1, 422, { detail: 'bad' }); await a;
  a = q.call('POST', '/api/answer', '{}'); q.reply(2, 429, { detail: 'busy', executed: false }); await a;
  a = q.call('POST', '/api/answer', '{}'); q.reply(3, 503, { detail: 'deadline', executed: false }); await a;
  a = q.call('POST', '/api/answer', '{}'); await q.flush();
  check('422/429/503(executed:false) never block writes', q.posts() === 4); q.replyLast(200, {}); await a;
  // a GET failure does not reconcile
  const r2 = newPage();
  let w = r2.call('POST', '/api/answer', '{}'); r2.reply(1, 500, {}); await w;
  const gg = r2.call('GET', '/api/stats'); r2.reply(2, 500, {}); await gg;
  check('failed GET does not reconcile', (await st(await r2.call('POST', '/api/settings/reset', '{}'))).status === 503);
}
// 6. recreation / renderer loss: a brand-new page has fresh JS state; stale answers from the old page's ids are ignored,
//    and the native gate (JVM-tested) is what keeps writes blocked until a read reconciles.
{
  const old = newPage();
  const f = old.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}');   // in flight when the page dies
  const fresh = newPage();                                                       // recreated page (ids restart at 1)
  fresh.reply(1, 200, { stale: true });                                          // stale reply with colliding id: no pending -> ignored
  const g = fresh.call('GET', '/api/stats'); fresh.reply(1, 200, { ok: true });
  check('fresh page works; colliding stale id before issue ignored', (await st(await g)).body.ok === true);
  check('old page POST was sent exactly once and never re-sent by the new page', old.posts() === 1 && fresh.posts() === 0);
  void f;
}
// 7. unsupported / validation unchanged
{
  const p = newPage();
  check('non-/api rejected', await p.call('GET', '/etc/passwd').then(() => false, () => true));
  check('PUT 405', (await st(await p.call('PUT', '/api/stats'))).status === 405);
  check('GET with body 400', (await st(await p.call('GET', '/api/stats', '{}'))).status === 400);
  check('no bridge traffic for rejected calls', p.sent.length === 0);
}
// 8. the page's own state-loading POSTs (study/problems) are its read path: never blocked, and a 2xx reconciles
{
  const p = newPage();
  let f = p.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); p.reply(1, 500, { detail: 'internal' }); await f;   // indeterminate
  check('user write blocked after indeterminate answer', (await st(await p.call('POST', '/api/answer', '{}'))).status === 503);
  const s1 = p.call('POST', '/api/study', '{}'); await p.flush();
  check('POST /api/study NOT blocked (state-load path)', p.posts() === 2); p.replyLast(200, { stage: 'theory' }); await s1;
  const w = p.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); await p.flush();
  check('successful POST /api/study reconciled the write gate', p.posts() === 3); p.replyLast(200, {}); await w;
  const q = newPage();
  f = q.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); q.fireTimeout(); await f;                            // hung write
  const s2 = q.call('POST', '/api/problems', '{}'); await q.flush(); q.replyLast(200, {}); await s2;
  check('state-load success does NOT resolve a still-unanswered (hung) write', (await st(await q.call('POST', '/api/answer', '{}'))).status === 503);
}
// 9. ST-M04: the two native file dialogs (GET, read-only) wait for the user; everything else keeps the 60 s wait
{
  const p = newPage();
  const pick = p.call('GET', '/api/backup/pick'); await p.flush();
  check('pick is posted to the bridge as a GET without a body', p.sent.length === 1 && p.sent[0].method === 'GET' && p.sent[0].path === '/api/backup/pick' && p.sent[0].body === null);
  check('60 s timeout does NOT fire for a file dialog', p.fireTimeout() === false);
  p.replyLast(200, { file: { name: 'x.zip', bytes: 5 }, preview: { preview_id: 'a' } });
  const r = await st(await pick);
  check('pick answer after a long wait is delivered', r.status === 200 && r.body.file.name === 'x.zip');
  const q = newPage();
  const ex = q.call('GET', '/api/backup/export?format=zip&scope=full'); await q.flush();
  check('export path posted verbatim', q.sent.length === 1 && q.sent[0].path === '/api/backup/export?format=zip&scope=full');
  q.replyLast(200, { cancelled: true });
  check('cancelled export answer delivered', (await st(await ex)).body.cancelled === true);
  const w = newPage();
  const other = w.call('GET', '/api/backup/export?format=zip&scope=learner'); await w.flush();
  check('a different export query keeps the normal 60 s wait (not a file dialog)', w.fireTimeout() === true);
  check('...and is answered 504 (GET: never blocks writes)', (await st(await other)).status === 504);
  const x = newPage();
  const g = x.call('GET', '/api/backup/pick'); await x.flush();
  x.replyLast(500, { detail: 'internal' }); await g;
  check('a failed file-dialog GET never blocks later user writes', (await (async () => { const wr = x.call('POST', '/api/answer', '{"attempt_id":"a","answer":1}'); await x.flush(); return x.posts() === 1; })()));
  const z = newPage();
  const a1 = z.call('GET', '/api/backup/pick'); await z.flush();
  z.replyLast(409, { detail: 'busy' });
  check('busy answer surfaces as 409', (await st(await a1)).status === 409);
}
console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${passes} fails=${fails}`);
process.exit(fails ? 1 : 0);
