// ST-M02: routes the unchanged desktop front-end's fetch('/api/...') calls to the native Python bridge.
// No network is used (the app has no INTERNET permission); anything that is not a valid /api/ call is refused.
// Fail-closed: bounded in-flight count, strictly validated request/response shapes, no retries, and no new
// mutation while an earlier POST has an unresolved outcome: timed out and not yet answered, OR answered with an
// indeterminate error (5xx without executed:false, so the write may or may not have committed). An indeterminate
// outcome is cleared only by a definite answer or by a later successful read-only (GET) request, never by a retry.
// The native host keeps the authoritative copy of this state across page reload / Activity / renderer re-creation.
(function () {
  'use strict';
  const bridge = window.StudyBridge;           // injected by WebViewCompat.addWebMessageListener (origin-restricted)
  const MAX_INFLIGHT = 8;                       // must stay below the native queue capacity (16)
  const WAIT_MS = 60000;                        // native queue deadline is 8 s, so after this only a hung execution is unaccounted for
  // ST-M04: the two native file-dialog actions (GET, read-only) wait for the user, not for the store. Exact strings only.
  const FILE_DIALOG = new Set(['/api/backup/pick', '/api/backup/export?format=zip&scope=full', '/api/gemini/key']);   // ST-M05-G: native key dialog waits for the user
  const FILE_WAIT_MS = 10 * 60000;
  const MAX_BODY_BYTES = 64 * 1024;
  const PATH_RE = /^\/api\/[\x21-\x7e]{1,295}$/;
  const MOBILE_NOTE = '모바일 앱에서는 아직 지원하지 않는 기능입니다.';
  const pending = new Map();                    // id -> {done, method}
  const unknown = new Map();                    // POST id -> {after}: outcome unresolved (after=null: still awaiting its answer)
  let seq = 0;
  const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  const fail = (status, detail, extra) => Promise.resolve(json(status, Object.assign({ detail }, extra || {})));

  // Outcome is definite when it succeeded, was refused/validated (4xx), or says it was not executed.
  const definite = m => m.status < 500 || (m.body !== null && typeof m.body === 'object' && m.body.executed === false);
  // The page's own state-loading calls (POST study/problems: idempotent "return or create today's state") are its read path:
  // they are never blocked by an unresolved write and a success reconciles it (else a reloaded page could never recover).
  const isUserWrite = (method, pathname) => method === 'POST' && pathname !== '/api/study' && pathname !== '/api/problems';
  // A successful read-only request issued AFTER an indeterminate answer proves the store is readable and settled.
  function reconcile(getId) {
    for (const [id, u] of unknown) if (u.after !== null && getId > u.after) unknown.delete(id);
  }

  if (bridge) {
    bridge.onmessage = ev => {
      let m;
      try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (!m || typeof m !== 'object' || typeof m.id !== 'string' || !Number.isInteger(m.status) || m.status < 100 || m.status > 599) return;
      const u = unknown.get(m.id);
      if (u) {                                  // late answer to an already-reported timeout
        if (definite(m)) unknown.delete(m.id);  // committed or definitely not executed: resolved
        else u.after = seq;                     // indeterminate error: stays blocked until a later read succeeds
        return;
      }
      const p = pending.get(m.id);
      if (!p) return;
      pending.delete(m.id);
      if (p.method === 'POST' && !definite(m)) unknown.set(m.id, { after: seq });   // 5xx without executed:false
      else if (p.read && m.status >= 200 && m.status < 300) reconcile(Number(m.id));
      p.done(m);
    };
  }

  // The unsupported-feature screens (e.g. 백업) must not leave the previous view's content on screen.
  function clearStale() {
    setTimeout(() => {
      const c = document.getElementById('content'), s = document.getElementById('stats');
      if (c) c.replaceChildren();
      if (s) { s.replaceChildren(); s.hidden = true; }
    }, 0);
  }

  window.fetch = function (input, init) {
    let url;
    try { url = new URL(typeof input === 'string' ? input : input.url, location.href); } catch (e) { return Promise.reject(new TypeError('Failed to fetch')); }
    if (url.origin !== location.origin || !url.pathname.startsWith('/api/')) return Promise.reject(new TypeError('Failed to fetch'));
    if (!bridge) return fail(503, '앱 브리지를 사용할 수 없습니다.');
    const method = (((init && init.method) || 'GET') + '').toUpperCase();
    if (method !== 'GET' && method !== 'POST') return fail(405, '허용되지 않는 메서드입니다.');
    const body = init && init.body;
    if (body !== undefined && body !== null && typeof body !== 'string') return fail(501, MOBILE_NOTE, { unsupported: true });
    if (method === 'GET' && typeof body === 'string') return fail(400, 'GET 요청에는 본문을 둘 수 없습니다.');
    let path = url.pathname + url.search;
    // ST-M05-G: the existing AI tutor chat reads the desktop ChatGPT status (`siwc/status`) to decide whether its input is usable. On Android it is
    // answered natively from the Gemini key state (key set or not; nothing else). The settings screen keeps its unchanged 501 ChatGPT panel.
    if (method === 'GET' && path === '/api/siwc/status' && typeof view === 'string' && view !== 'settings') path = '/api/tutor/status';
    if (!PATH_RE.test(path)) return fail(400, '잘못된 요청입니다.');
    if (typeof body === 'string' && new TextEncoder().encode(body).length > MAX_BODY_BYTES) return fail(413, '요청이 너무 큽니다.');
    if (isUserWrite(method, url.pathname) && unknown.size) return fail(503, '이전 저장 요청의 결과를 아직 확인하지 못했습니다. 앱을 다시 시작해 상태를 확인해 주세요.', { executed: false });
    if (pending.size >= MAX_INFLIGHT) return fail(429, '요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.', { executed: false });
    const id = String(++seq);
    const waitMs = method === 'GET' && FILE_DIALOG.has(path) ? FILE_WAIT_MS : WAIT_MS;
    const refreshStale = method === 'GET' && url.pathname === '/api/backup';
    return new Promise(resolve => {
      const timer = setTimeout(() => {
        pending.delete(id);
        if (method === 'POST') {
          unknown.set(id, { after: null });     // fail closed: no further mutation until this one is answered
          resolve(json(504, { detail: '처리 결과를 확인하지 못했습니다. 앱을 다시 시작한 뒤 현재 상태를 확인해 주세요. (자동 재시도는 하지 않습니다.)', outcome_unknown: true }));
        } else {
          resolve(json(504, { detail: '앱 응답 시간이 초과되었습니다.' }));
        }
      }, waitMs);
      pending.set(id, { method, read: !isUserWrite(method, url.pathname), done: m => {
        clearTimeout(timer);
        if (refreshStale && m.status === 501) clearStale();
        resolve(json(m.status, m.body === undefined ? {} : m.body));
      } });
      bridge.postMessage(JSON.stringify({ id, method, path, body: typeof body === 'string' ? body : null }));
    });
  };
})();
