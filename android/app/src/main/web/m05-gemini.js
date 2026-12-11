// ST-M05-G: Android-only glue (desktop assets untouched). Adds a "Gemini 평가" card to the existing settings screen slot where
// pending free-text answers are already listed. The page never sees the API key: key entry is a NATIVE dialog
// (GET /api/gemini/key) and the HTTPS call is made natively (POST /api/gemini/grade, one explicit click = at most one request).
(function () {
  'use strict';
  let busy = false, token = 0;
  const text = (tag, t, cls) => { const e = document.createElement(tag); e.textContent = t; if (cls) e.className = cls; return e; };

  async function call(path, body) {
    const init = body === undefined ? undefined : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const r = await fetch(path, init), j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(typeof j.detail === 'string' ? j.detail : '요청을 처리하지 못했습니다.');
    return j;
  }
  const say = n => { if (typeof notice === 'function') notice(n); };

  async function refreshAll() {
    if (typeof stats === 'function') { try { await stats(); } catch (e) { /* header counters only */ } }
    if (typeof bridge === 'function') { try { await bridge(); } catch (e) { /* the observer re-renders our card */ } }
  }

  async function build(slot, my) {
    const card = text('section', '', 'card m05-gemini'); card.dataset.m05 = '1';
    card.append(text('h2', 'Gemini 연결'));
    let st;
    try { st = await call('/api/gemini/status'); } catch (e) { card.append(text('p', e.message, 'note')); return card; }
    card.append(text('p', st.configured ? 'API 키: 설정됨' : 'API 키: 설정되지 않음', 'note m05-key-status'));
    const keyMsg = text('p', '', 'note'); keyMsg.setAttribute('role', 'status');
    const keyBtn = text('button', st.configured ? 'API 키 변경 · 삭제' : 'API 키 입력', 'secondary'); keyBtn.type = 'button';
    keyBtn.addEventListener('click', async () => {
      if (busy) return;
      busy = true; keyBtn.disabled = true; keyMsg.textContent = '기기의 입력 창에서 입력해 주세요…';
      try {
        const j = await call('/api/gemini/key');
        keyMsg.textContent = j.result === 'saved' ? 'API 키를 저장했습니다.' : j.result === 'cleared' ? 'API 키를 삭제했습니다.'
          : j.result === 'failed' ? 'API 키를 저장하지 못했습니다.' : '변경하지 않았습니다.';
      } catch (e) { keyMsg.textContent = e.message; }
      finally { busy = false; keyBtn.disabled = false; if (slot.isConnected) { const old = slot.querySelector('.m05-gemini'); if (old) old.remove(); schedule(); } }
    });
    card.append(keyBtn, keyMsg);

    let pending = [];
    try { pending = await call('/api/pending'); } catch (e) { card.append(text('p', e.message, 'note')); }
    if (!pending.length) return card;
    for (const p of pending) {
      const row = text('div', '', 'm05-row');
      const ck = document.createElement('input'); ck.type = 'checkbox'; ck.id = 'm05c' + p.attempt_id;
      const lb = text('label', '이 답변 1건을 지금 Gemini(Google)로 보내 평가하는 데 동의합니다. 무료 등급에서는 Google 제품 개선에 사용될 수 있습니다.');
      lb.htmlFor = ck.id;
      const msg = text('p', '', 'note'); msg.setAttribute('role', 'status');
      const go = text('button', 'Gemini로 평가', ''); go.type = 'button';
      go.disabled = !st.configured;
      go.addEventListener('click', async () => {
        if (busy) return;
        if (!ck.checked) { msg.textContent = '먼저 동의 체크를 해 주세요.'; return; }
        if (!st.configured) { msg.textContent = '먼저 API 키를 입력해 주세요.'; return; }
        busy = true; go.disabled = true; ck.disabled = true; msg.textContent = '평가 중… (자동 재시도 없음)';
        try {
          const r = await call('/api/gemini/grade', { attempt_id: p.attempt_id, confirm: true });
          say('평가를 저장했습니다(레벨 ' + r.level + ').');
          busy = false; await refreshAll(); return;
        } catch (e) { msg.textContent = e.message; }
        busy = false; go.disabled = !st.configured; ck.disabled = false;
      });
      row.append(text('h3', p.question), text('p', '내 답변: ' + p.answer, 'note'), ck, lb, go, msg);
      card.append(row);
    }
    return card;
  }

  // AI tutor (existing floating chat, unchanged UI): only the provider wording is corrected, because the desktop texts name ChatGPT.
  function fixTutorText() {
    for (const e of document.querySelectorAll('.tutor-answer small')) if (e.textContent.startsWith('ChatGPT 플랜 · ')) e.textContent = e.textContent.replace('ChatGPT 플랜', 'Gemini 무료');
    for (const e of document.querySelectorAll('.tutor-status')) if (e.textContent.includes('ChatGPT')) e.textContent = '설정에서 Gemini API 키를 입력하면 사용할 수 있어요.';
  }
  let timer = 0;
  function schedule() {
    fixTutorText();
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const slot = document.getElementById('bridge-slot');
      if (!slot || slot.querySelector('.m05-gemini') || slot.dataset.m05b === '1') return;
      slot.dataset.m05b = '1';                                   // one build in flight per slot render
      const my = ++token;
      try {
        const card = await build(slot, my);
        if (my === token && slot.isConnected && !slot.querySelector('.m05-gemini')) slot.prepend(card);
      } finally { delete slot.dataset.m05b; }
    }, 60);
  }
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });
})();
