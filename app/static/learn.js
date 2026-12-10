// ST-11: daily batch flow, merged read-only knowledge view (notes + dictionary), contextual tutor, usage panel.
// Loaded BEFORE app.js (helpers $, el, api, button, run, notice, content, date are shared globals defined there and
// only used at call time). Everything user-visible is set with textContent; no inline styles/handlers (CSP).

// ST-DECK-01: the selected deck is remembered per browser; the server falls back to the first deck.
let studyDeck = null;
try { studyDeck = localStorage.getItem('study.deck'); } catch { /* storage unavailable: server default */ }
async function studyReq() {
  try { return await api('study', studyDeck ? { deck: studyDeck } : {}); }
  catch (e) {  // a saved deck that no longer exists must not strand the screen: forget it and use the server default
    if (!studyDeck) throw e;
    studyDeck = null; try { localStorage.removeItem('study.deck'); } catch { /* ignore */ }
    return api('study', {});
  }
}
function pickDeck(id, first) {
  studyDeck = first ? null : id;  // the first deck is the server default: send nothing (old clients/bridges stay compatible)
  try { if (studyDeck) localStorage.setItem('study.deck', studyDeck); else localStorage.removeItem('study.deck'); } catch { /* ignore */ }
  theoryView = { batchId: null, idx: null, busy: false };
}
// Deck chooser: the Today menu always opens on the chooser (the remembered deck is only highlighted, never auto-entered).
// The chooser uses the read-only stats API, so nothing (batch/POST study) is created before a deck is clicked.
let deckPicked = false;
function renderDecks(s) {  // inside a deck: only a small, clear way back to the chooser
  const box = $('#decks');
  if (!box) return;
  if (view !== 'study' || !deckPicked || !s.decks || !s.decks.length) { box.hidden = true; box.replaceChildren(); return; }
  const cur = s.decks.find(d => d.id === s.deck);
  const back = el('button', '← 덱 선택', 'deck-back secondary');
  back.type = 'button';
  back.addEventListener('click', () => run(async () => { deckPicked = false; theoryView = { batchId: null, idx: null, busy: false }; await study(); await stats(); }));
  const bar = el('div', undefined, 'deck-bar');
  bar.append(back, el('strong', cur ? cur.title : '', 'deck-current'));
  box.hidden = false; box.replaceChildren(bar);
}
async function renderDeckPicker() {
  const s = await api('stats');
  const ds = s.decks || [];
  const box = $('#decks'); if (box) { box.hidden = true; box.replaceChildren(); }
  $('#stats').hidden = true; $('#stats').replaceChildren();
  if (!ds.length) { content.replaceChildren(el('p', '학습할 덱이 없어요.', 'card empty')); return; }
  const wrap = el('section', undefined, 'deck-picker');
  wrap.append(el('p', '학습할 덱을 선택하세요.', 'note'));
  const list = el('div', undefined, 'deck-list');
  list.setAttribute('role', 'group'); list.setAttribute('aria-label', '학습 덱');
  for (const d of ds) {
    const b = el('button', undefined, 'deck-card' + (d.id === (studyDeck || ds[0].id) ? ' last' : ''));
    b.type = 'button'; b.dataset.deck = d.id;
    const left = el('div', undefined, 'deck-meta');
    left.append(el('strong', d.title));
    if (d.id === (studyDeck || ds[0].id)) left.append(el('small', '마지막 선택', 'muted'));
    b.append(left, el('span', `새 이론 ${d.theory_remaining}개 남음`, 'deck-count'));
    b.addEventListener('click', () => run(async () => { pickDeck(d.id, d.id === ds[0].id); deckPicked = true; await study(); await stats(); }));
    list.append(b);
  }
  wrap.append(list);
  content.replaceChildren(wrap);
}
async function study() {
  if (view === 'problems') return nextProblem();
  if (view === 'study' && !deckPicked) return renderDeckPicker();
  renderStudy(await studyReq());
}

function progressBar(b, phase) {
  const wrap = el('div', undefined, 'progress');
  wrap.setAttribute('role', 'progressbar');
  wrap.setAttribute('aria-label', phase === 'theory' ? '오늘 이론 진행' : '문제 진행');
  const total = b.total, done = phase === 'theory' ? b.theory_done : b.quiz_done;
  wrap.setAttribute('aria-valuemin', '0'); wrap.setAttribute('aria-valuemax', String(total)); wrap.setAttribute('aria-valuenow', String(done));
  for (let i = 0; i < total; i++) wrap.append(el('i', undefined, i < done ? 'on' : ''));
  return wrap;
}

function renderStudy(s) {
  if (s.decks && s.decks.length) {
    if (studyDeck && !s.decks.some(d => d.id === studyDeck)) pickDeck(null, true);
    if (s.deck !== (studyDeck || s.decks[0].id)) return;  // stale response of a deck the user has already left
  }
  renderDecks(s);
  if (s.stage === 'theory') return renderBatchTheory(s);
  if (s.stage === 'quiz_gate') return renderQuizGate(s);
  // Today must never fall through to the legacy question renderer.
  content.replaceChildren(el('p', s.message || '문제 풀기 메뉴에서 이어서 풀 수 있어요.', 'card empty'));
}

function theoryBlocks(d, t, keys, cls = '') {
  for (const [label, key] of keys) { if (!t[key]) continue; const s = el('div', undefined, 'feedback' + (cls ? ' ' + cls : '')); s.append(el('strong', label), el('p', t[key])); d.append(s); }
}

// E-book style reader. Only the batch's current (first unfinished) concept can advance; earlier concepts are read-only views.
// Moving forward from the current concept reuses the existing 'understood'/'continue' theory contract (read marker, no FSRS grade,
// no attempt). Moving around already-read concepts is purely client-side: no request, no write.
let theoryView = { batchId: null, idx: null, busy: false };
function renderBatchTheory(s) {
  const b = s.batch, cur = b.pos - 1, total = b.total;
  if (theoryView.batchId !== b.id || theoryView.idx === null || theoryView.idx > cur || theoryView.idx < 0) theoryView = { batchId: b.id, idx: cur, busy: false };
  const idx = theoryView.idx, atCurrent = idx === cur, last = idx === total - 1;
  const render = async () => {
    const mine = {}; theoryView.token = mine;
    let t = s.theory;
    if (!atCurrent) {
      try { t = await api('theory/' + encodeURIComponent(b.concepts[idx].id)); }
      catch (e) { notice(e.message); theoryView.idx = cur; return renderBatchTheory(s); }
      if (theoryView.token !== mine) return;
    }
    const hadFocus = document.activeElement && document.activeElement.classList && document.activeElement.classList.contains('reader-btn') ? [...document.activeElement.classList].find(c => c === 'reader-prev' || c === 'reader-next') : null;
    content.replaceChildren();
    const reader = el('div', undefined, 'theory-reader'); reader.dataset.page = String(idx + 1);
    const d = theoryCard(t, { batch: b, easy: atCurrent && s.easy_shown, floating: true, page: idx + 1 });
    const go = async delta => {
      if (theoryView.busy) return;
      const to = idx + delta;
      if (to < 0 || (to > cur && !(delta > 0 && atCurrent))) return;
      if (delta > 0 && atCurrent) {
        theoryView.busy = true;
        try {
          const next = await api('batch/theory', { batch_id: b.id, concept_id: t.concept_id, action: s.easy_shown ? 'continue' : 'understood' });
          theoryView.idx = null; renderStudy(next); await stats();
        } catch (e) {
          notice(e.message);
          try { theoryView.idx = null; renderStudy(await studyReq()); await stats(); } catch { /* keep the current page */ }
        } finally { theoryView.busy = false; }
        return;
      }
      theoryView.idx = to; renderBatchTheory(s);
    };
    const arrow = (cls, label, icon, delta) => {
      const x = el('button', undefined, 'reader-btn ' + cls); x.type = 'button'; x.setAttribute('aria-label', label); x.title = label;
      x.append(readerIcon(icon)); if (icon === 'check') x.append(el('span', '이론 마무리', 'reader-btn-text'));
      x.addEventListener('click', () => go(delta)); return x;
    };
    const prev = arrow('reader-prev', '이전 개념', 'prev', -1);
    if (idx === 0) { prev.hidden = false; prev.disabled = true; prev.tabIndex = -1; prev.setAttribute('aria-hidden', 'true'); prev.classList.add('reader-ghost'); }
    const next = last && atCurrent ? arrow('reader-next reader-finish', '이론 마무리하고 문제로 이동', 'check', 1) : arrow('reader-next', '다음 개념', 'next', 1);
    reader.append(prev, d, next);
    content.append(reader);
    readerKeys.go = go;
    if (hadFocus) { const f = reader.querySelector('.' + hadFocus + ':not(:disabled)') || reader.querySelector('.reader-next'); if (f) f.focus({ preventScroll: true }); }
  };
  return render();
}
const readerKeys = { go: null, bound: false };
function readerIcon(kind) {
  const svg = document.createElementNS(SVG_NS, 'svg'); svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
  const path = document.createElementNS(SVG_NS, 'path');
  path.setAttribute('d', kind === 'prev' ? 'M14.5 5.5 8 12l6.5 6.5' : kind === 'next' ? 'M9.5 5.5 16 12l-6.5 6.5' : 'M5 12.5l4.5 4.5L19 7.5');
  svg.append(path); return svg;
}
// Left/Right arrows move between concepts, except while typing, composing, in a modal, or inside the tutor chat.
document.addEventListener('keydown', e => {
  if ((e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') || e.defaultPrevented || e.isComposing || e.keyCode === 229 || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
  const reader = document.querySelector('.theory-reader');
  if (!reader || !readerKeys.go) return;
  const a = document.activeElement;
  if (a && (a.closest('input,textarea,select,[contenteditable],[role=textbox],.tutor-panel,dialog') )) return;
  if (document.querySelector('dialog[open]')) return;
  e.preventDefault(); if (!e.repeat) readerKeys.go(e.key === 'ArrowRight' ? 1 : -1);
});

// The same concept card is used by Today and the dictionary dialog.
function theoryCard(t, {batch=null, easy=false, floating=false, page=0}={}) {
  const d = el('article', undefined, 'card theory-card'), top = el('div', undefined, 'card-top');
  top.append(el('span', t.category, 'tag'));
  if (batch) top.append(el('span', `이론 ${page || batch.theory_done}/${batch.total}`, 'muted theory-progress'));
  d.append(top);
  if (batch) d.append(progressBar(batch, 'theory'));
  const p=t.presentation;
  d.append(el('h2', t.title), el('p', t.en || '', 'theory-en'));
  theoryBlocks(d, {definition: p ? p.definition : t.summary}, [['개념','definition']], 'editorial-concept');
  if (!p && t.purpose) d.append(el('p',t.purpose,'note'));
  const chips = el('div', undefined, 'key-terms');
  for (const word of [...new Set([...(t.abbr || []), ...(t.aliases || []), t.en].filter(Boolean))].slice(0,5)) chips.append(el('span', word, 'tag'));
  d.append(chips);
  if (p) {
    for (const section of p.sections) {
      if (!section.text) continue;
      const s=el('div',undefined,'feedback interview-section editorial-section');
      s.append(el('strong',section.heading),el('p',section.text));d.append(s);
    }
    if (p.interview_answer) {
      const answer=el('div',undefined,'feedback interview-answer editorial-answer');
      answer.append(el('strong','면접에서 짧게 말해보기'),el('p',p.interview_answer));d.append(answer);
    }
  } else theoryBlocks(d, t, [['어떻게 쓰나','usage'], ['예시','example'], ['주의할 점','caution']], 'editorial-section');
  if (easy && t.easy) { const e=el('div',undefined,'feedback easy'); e.append(el('strong','쉬운 설명'),el('p',t.easy)); d.append(e); }
  else if (!p && !batch && t.easy) { const e=el('div',undefined,'feedback easy'); e.append(el('strong','쉬운 설명'),el('p',t.easy)); d.append(e); }
  const cid=t.concept_id||t.id;
  if (floating) {
    // Today only: the AI tutor is a nonmodal floating chat. Saved answers keep their storage and are managed in 내 노트 (no duplicate section here).
    d.classList.add('has-tutor-float');
    (async()=>{try{d.append(await tutorFloat(cid,t.title,null));}catch(e){notice(e.message);}})();
    return d;
  }
  const tutor=el('section',undefined,'tutor-wrap');
  d.append(tutor);
  (async()=>{try{const ns=await notesSection(cid); tutor.append(await tutorPanel(cid,ns.reload),ns.box);}catch(e){notice(e.message);}})();
  return d;
}

function renderQuizGate(s) {
  const b = s.batch;
  content.replaceChildren();
  const d = el('article', undefined, 'card empty');
  d.append(el('p', '이론 완료', 'badge'), el('h2', `이론 ${b.total}개를 모두 확인했어요.`), progressBar(b, 'theory'));
  const list = el('ul', undefined, 'concept-list');
  for (const c of b.concepts) list.append(el('li', c.title));
  d.append(list, el('p', b.phase==='done' ? '새 개념의 첫 문제를 마쳤어요.' : '문제 풀기에서 방금 배운 개념을 확인할 수 있어요.', 'note'));
  const actions = el('div', undefined, 'gate-actions');
  const go = button('문제 풀기로 이동', () => switchView('problems'));
  actions.append(go);
  const x = b.extra_new;
  if (x) {
    const more = button('추가 새 학습', async () => { const r = await api('batch/extra', {after_batch_id: b.id, deck: studyDeck}); renderStudy(r); if (r.message) notice(r.message); await stats(); }, 'secondary');
    more.id = 'extra-new'; more.disabled = !x.available; more.title = x.message;
    actions.append(more);
  }
  d.append(actions);
  if (x && !x.available) d.append(el('p', x.message, 'note extra-new-note'));
  content.append(d);
}

async function problems() {
  await nextProblem();
}
function showProblem(s) {
  if(s.stage==='quiz'){current={...s.attempt,_batch:s.batch||null,_kind:s.kind};renderQuestion();}
  else {const d=el('article',undefined,'card empty');d.append(el('h2',s.stage==='waiting'?'다음 학습·재학습 대기':s.stage==='limited'?'오늘 복습 한도 도달':s.extra_allowed?'필수 문제 완료':'예정된 복습 완료'),el('p',s.message,'note'));if(s.next_due)d.append(el('p','다음 예정 · '+reviewDate(s.next_due)+' (한국 시간)','next-due'));if(s.stage==='waiting'||s.stage==='limited')d.append(button('다시 확인',nextProblem),button('설정 열기',()=>switchView('settings'),'secondary'));if(s.extra_allowed)d.append(button('추가 연습 (선택)',async()=>content.replaceChildren(await extraPanel()),'secondary'));content.replaceChildren(d);}
  problemProgress(s.counts);
}
function problemProgress(c){if(!c||view!=='problems')return;content.querySelector('.problem-progress')?.remove();const box=el('div',undefined,'problem-progress');box.setAttribute('role','group');box.setAttribute('aria-label',`새 문제 ${c.new}개, 남은 문제 ${c.remaining}개`);box.append(statCard('새 문제',c.new,'개'),statCard('남은 문제',c.remaining,'개'));content.prepend(box);}
async function nextProblem(){clearInterval(timer);timer=null;showProblem(await api('problems',{}));await stats();}

// ---------------------------------------------------------------- tutor
async function tutorDetails(conceptId) {
  const det = el('details', undefined, 'card tutor-wrap');
  det.append(el('summary', 'AI 튜터에게 물어보기 · 기본 설명 (선택)'));
  let built = false;
  det.addEventListener('toggle', async () => { if (det.open && !built) { built = true; det.append(await tutorPanel(conceptId)); } });
  return det;
}

async function tutorPanel(conceptId, onSaved) {
  const box = el('div', undefined, 'tutor');
  box.append(el('h3', 'AI에게 물어보기'));
  const out = el('div', undefined, 'tutor-out'); out.setAttribute('aria-live', 'polite');
  let st = null; try { st = await api('siwc/status'); } catch { /* shown below as unavailable */ }
  const ready = !!(st && st.connected && st.plan_scope && st.model);
  const q = el('textarea'); q.maxLength = 500; q.placeholder = '궁금한 점을 입력하세요'; q.setAttribute('aria-label', 'AI에게 질문'); q.className = 'tutor-q';
  let thread = null, pending = false, composing = false;
  const reset = el('button', '새 대화', 'secondary'); reset.hidden = true;
  reset.addEventListener('click', () => { thread = null; reset.hidden = true; out.replaceChildren(); q.value = ''; });
  const send = async () => {
    if (!ready || pending || composing) return;
    const question = q.value.trim(); if (!question) { notice('질문을 입력해 주세요.'); return; }
    pending = true; ask.disabled = true; reset.disabled = true; q.disabled = true;
    try {
    out.replaceChildren(el('small', '보내는 중… (자동 재시도 없음)', 'muted'));
    let r;
    try { r = await api('tutor/ask', { concept_id: conceptId, question, thread_id: thread, confirm: true }); }
    catch (e) { const w = el('div', undefined, 'bridge-warning'); w.append(el('p', e.message), el('p', '자동으로 다시 시도하지 않았습니다.', 'muted')); out.replaceChildren(w); return; }
    thread = r.thread_id; reset.hidden = false; q.value = '';
    const a = el('div', undefined, 'feedback');
    a.append(el('small', `ChatGPT 플랜 · ${r.model} · 대화 ${r.turn}/${r.max_turns}`, 'muted'), el('p', '질문: ' + r.question, 'note'), el('p', r.answer, 'pre'));
    const save = button('내 노트에 저장', async () => { await api('tutor/save', { reply_id: r.reply_id }); save.disabled = true; save.textContent = '저장됨'; notice('저장했습니다.'); if (onSaved) await onSaved(); }, 'secondary');
    const act = el('div', undefined, 'actions'); act.append(save); a.append(act); out.replaceChildren(a); await stats();
    } finally { pending = false; ask.disabled = !ready; reset.disabled = false; q.disabled = !ready; }
  };
  const ask = button('보내기', send);
  q.addEventListener('compositionstart', () => { composing = true; });
  q.addEventListener('compositionend', () => { composing = false; });
  q.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229 || composing) return;
    e.preventDefault(); if (!e.repeat) run(send);
  });
  if (!ready) { ask.disabled = true; q.disabled = true; box.append(el('p', '설정에서 ChatGPT를 연결하면 사용할 수 있어요.', 'muted')); }
  const ctl = el('div', undefined, 'actions tutor-send'); ctl.append(ask, reset);
  box.append(q, ctl, out);
  return box;
}

// ---------------------------------------------------------------- floating tutor chat (Today theory only)
// Per-concept chat state lives in this map so a thread survives close/reopen and can never leak into another concept.
// A reply that arrives after the learner moved on is written to its own concept's state and never to another card.
const tutorChats = new Map();
let tutorInflight = null;           // concept id whose request is in flight (one AI request at a time, no auto retry)
let tutorUid = 0;
function tutorChat(cid) {
  if (!tutorChats.has(cid)) {
    if (tutorChats.size >= 30) for (const [k, v] of tutorChats) { if (k !== tutorInflight) { tutorChats.delete(k); break; } }
    tutorChats.set(cid, { thread: null, msgs: [], draft: '', open: false, view: null, reload: null });
  }
  return tutorChats.get(cid);
}
const SVG_NS = 'http://www.w3.org/2000/svg';
function sendIcon() {
  const svg = document.createElementNS(SVG_NS, 'svg'); svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
  const path = document.createElementNS(SVG_NS, 'path'); path.setAttribute('d', 'M12 19V5M5.5 11.5 12 5l6.5 6.5');
  svg.append(path); return svg;
}
function chatIcon() {
  const svg = document.createElementNS(SVG_NS, 'svg'); svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
  const path = document.createElementNS(SVG_NS, 'path'); path.setAttribute('d', 'M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4A2.5 2.5 0 0 1 4 13.5z');
  svg.append(path); return svg;
}

async function tutorFloat(cid, title, onSaved) {
  const S = tutorChat(cid), uid = ++tutorUid;
  S.reload = onSaved;
  const wrap = el('div', undefined, 'tutor-float');
  const fab = el('button', undefined, 'tutor-fab'); fab.type = 'button';
  fab.setAttribute('aria-label', 'AI 튜터 열기'); fab.setAttribute('aria-expanded', 'false'); fab.setAttribute('aria-controls', 'tutor-panel-' + uid); fab.title = 'AI 튜터';
  fab.append(chatIcon());
  const panel = el('section', undefined, 'tutor-panel'); panel.id = 'tutor-panel-' + uid; panel.hidden = true;
  panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-modal', 'false'); panel.setAttribute('aria-labelledby', 'tutor-title-' + uid);
  const head = el('div', undefined, 'tutor-head'), heading = el('div');
  const h = el('h3', 'AI 튜터'); h.id = 'tutor-title-' + uid;
  heading.append(h, el('small', '현재 개념 · ' + title, 'muted tutor-concept'));
  const close = el('button', '×', 'tutor-close'); close.type = 'button'; close.setAttribute('aria-label', '튜터 닫기');
  head.append(heading, close);
  const log = el('div', undefined, 'tutor-log'); log.setAttribute('role', 'log'); log.setAttribute('aria-live', 'polite'); log.tabIndex = 0; log.setAttribute('aria-label', '대화 내용');
  const q = el('textarea'); q.maxLength = 500; q.rows = 1; q.placeholder = '궁금한 점을 입력하세요'; q.setAttribute('aria-label', 'AI에게 질문'); q.className = 'tutor-q'; q.value = S.draft;
  const status = el('p', undefined, 'muted tutor-status'); status.setAttribute('role', 'status');
  const ask = el('button', undefined, 'tutor-send-btn'); ask.type = 'button'; ask.append(sendIcon());
  ask.setAttribute('aria-label', '보내기'); ask.title = '보내기';
  const compose = el('div', undefined, 'tutor-compose'); compose.append(q, ask);
  const reset = el('button', '새 대화', 'secondary'); reset.type = 'button';
  const ctl = el('div', undefined, 'actions tutor-send'); ctl.append(reset);
  const foot = el('div', undefined, 'tutor-foot'); foot.append(compose, status, ctl);
  panel.append(head, log, foot);
  wrap.append(fab, panel);

  let ready = false, composing = false, escListener = null;
  const alive = () => wrap.isConnected;

  // GPT-style autosize: grows upward (the foot is pinned to the panel bottom) up to a viewport-safe cap, then scrolls internally.
  function fit() {
    if (panel.hidden) return;
    const cap = Math.max(120, Math.floor(panel.clientHeight * 0.6));
    q.style.height = 'auto';
    const need = q.scrollHeight, h = Math.min(need, cap);
    q.style.height = h + 'px'; q.style.overflowY = need > cap ? 'auto' : 'hidden';
  }
  function bubble(m) {
    const row = el('div', undefined, 'tutor-msg');
    row.append(el('p', m.q, 'tutor-user'));
    if (m.pending) row.append(el('small', '보내는 중… (자동 재시도 없음)', 'muted tutor-wait'));
    else if (m.error) { const w = el('div', undefined, 'bridge-warning'); w.append(el('p', m.error), el('p', '자동으로 다시 시도하지 않았습니다.', 'muted')); row.append(w); }
    else {
      const a = el('div', undefined, 'feedback tutor-answer');
      a.append(el('small', `ChatGPT 플랜 · ${m.model} · 대화 ${m.turn}/${m.max}`, 'muted'), el('p', m.a, 'pre'));
      const save = el('button', m.saved ? '저장됨' : '내 노트에 저장', 'secondary'); save.type = 'button'; save.disabled = !!m.saved || !!m.saving;
      save.addEventListener('click', () => saveMsg(m));
      const act = el('div', undefined, 'actions'); act.append(save); a.append(act); row.append(a);
    }
    return row;
  }
  function render(scrollTo) {
    if (!alive()) return;
    const welcome = el('div', undefined, 'tutor-msg tutor-welcome');
    welcome.append(el('small', title + ' 개념에 대해 질문하세요.', 'muted'));
    log.replaceChildren(welcome, ...S.msgs.map(bubble));
    const sending = tutorInflight !== null;
    q.disabled = !ready; ask.disabled = !ready || sending; reset.disabled = sending; reset.hidden = !S.msgs.length; ctl.hidden = reset.hidden;
    status.textContent = !ready ? '설정에서 ChatGPT를 연결하면 사용할 수 있어요.' : (sending && tutorInflight !== cid) ? '다른 개념의 답변을 기다리는 중이에요.' : '';
    fit();
    if (scrollTo === 'end') log.scrollTop = log.scrollHeight;
    else if (scrollTo === 'answer') { const last = log.lastElementChild; if (last) log.scrollTop = Math.max(0, last.offsetTop - log.offsetTop - 8); }
  }
  S.view = render;

  async function send() {
    if (!ready || composing || tutorInflight !== null) return;
    const question = q.value.trim();
    if (!question) { status.textContent = '질문을 입력해 주세요.'; return; }
    const m = { q: question, pending: true };
    S.msgs.push(m); S.draft = ''; q.value = ''; tutorInflight = cid; render('end');
    try {
      const r = await api('tutor/ask', { concept_id: cid, question, thread_id: S.thread, confirm: true });
      S.thread = r.thread_id; Object.assign(m, { pending: false, a: r.answer, reply_id: r.reply_id, model: r.model, turn: r.turn, max: r.max_turns });
      stats().catch(() => {});
    } catch (e) {
      Object.assign(m, { pending: false, error: e.message });
      S.draft = question;      // keep the question; the learner resends explicitly (no automatic retry)
    } finally {
      tutorInflight = null;
      for (const c of tutorChats.values()) if (c.view) c.view(c === S ? 'answer' : undefined);
      if (S.view && S.msgs.includes(m) && m.error && alive() && !q.value) { q.value = S.draft; fit(); }
    }
  }
  async function saveMsg(m) {
    if (m.saving || m.saved || !m.reply_id) return;
    m.saving = true; render();
    try { await api('tutor/save', { reply_id: m.reply_id }); m.saved = true; notice('저장했습니다.'); if (S.reload) await S.reload(); }
    catch (e) { notice(e.message); }
    finally { m.saving = false; if (S.view) S.view(); }
  }

  async function refreshReady() {
    let st = null; try { st = await api('siwc/status'); } catch { /* shown as unavailable */ }
    ready = !!(st && st.connected && st.plan_scope && st.model); render();
  }
  function onEsc(e) {
    if (!wrap.isConnected) { document.removeEventListener('keydown', escListener); return; }
    if (e.key === 'Escape' && !e.isComposing && !composing && !panel.hidden) { e.preventDefault(); setOpen(false, true); }
  }
  function setOpen(open, restoreFocus) {
    S.open = open; panel.hidden = !open; fab.setAttribute('aria-expanded', String(open));
    fab.setAttribute('aria-label', open ? 'AI 튜터 닫기' : 'AI 튜터 열기'); wrap.classList.toggle('open', open);
    const card = wrap.closest('.theory-card'); if (card) card.classList.toggle('tutor-open', open);
    const rd = wrap.closest('.theory-reader'); if (rd) rd.classList.toggle('tutor-open', open);
    if (open) {
      if (!escListener) { escListener = onEsc; document.addEventListener('keydown', escListener); }
      refreshReady().then(() => { if (!panel.hidden) { render('end'); (q.disabled ? close : q).focus({ preventScroll: true }); } });
    } else {
      if (escListener) { document.removeEventListener('keydown', escListener); escListener = null; }
      S.draft = q.value; if (restoreFocus) fab.focus({ preventScroll: true });
    }
  }
  fab.addEventListener('click', () => setOpen(panel.hidden, false));
  close.addEventListener('click', () => setOpen(false, true));
  reset.addEventListener('click', () => { if (tutorInflight !== null) return; S.thread = null; S.msgs = []; S.draft = ''; q.value = ''; render(); q.focus({ preventScroll: true }); });
  ask.addEventListener('click', () => send());
  q.addEventListener('input', () => { S.draft = q.value; fit(); });
  window.addEventListener('resize', () => { if (wrap.isConnected) fit(); });
  q.addEventListener('compositionstart', () => { composing = true; });
  q.addEventListener('compositionend', () => { composing = false; });
  q.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229 || composing) return;
    e.preventDefault(); if (!e.repeat) send();
  });
  render();
  if (S.open) setOpen(true, false);
  else refreshReady();
  return wrap;
}

async function notesSection(conceptId) {
  const box = el('div', undefined, 'notes');
  async function reload() {
    const notes = await api('tutor/notes/' + encodeURIComponent(conceptId));
    box.replaceChildren(); box.hidden = !notes.length;
    if (notes.length) box.append(el('h4', '저장한 답변'));
    for (const n of notes) {
      const it = el('div', undefined, 'feedback saved-note');
      it.append(el('strong', n.question), el('p', n.answer, 'pre'), el('small', date(n.created), 'muted'));
      it.append(button('삭제', async () => { await api('tutor/notes/delete', { note_id: n.id }); await reload(); }, 'secondary'));
      box.append(it);
    }
  }
  await reload();
  return { box, reload };
}

// ---------------------------------------------------------------- 내 노트: every saved tutor note, grouped by concept (read-only)
async function allTutorNotes() {
  try { return await api('tutor/notes'); }
  catch (e) {
    // Older running server without the aggregate endpoint: bounded per-concept reads (one per concept, no writes).
    const cat = await api('catalog');
    const lists = await Promise.all(cat.map(c => api('tutor/notes/' + encodeURIComponent(c.id)).then(ns => ns.map(n => ({ ...n, concept_title: c.title, category: c.category })))));
    return lists.flat().sort((a, b) => (a.created < b.created ? 1 : a.created > b.created ? -1 : 0));
  }
}
async function notesView() {
  let notes = await allTutorNotes();
  const box = el('div', undefined, 'my-notes');
  const emptyCard = () => {
    const e = el('article', undefined, 'card empty'); e.setAttribute('tabindex', '-1');
    e.append(el('h2', '아직 저장한 노트가 없어요.'),
      el('p', 'AI 튜터 답변을 “내 노트에 저장”하면 여기에 표시됩니다.', 'note'));
    return e;
  };
  if (!notes.length) { box.append(emptyCard()); content.replaceChildren(box); return; }
  const form = el('div', undefined, 'dict-search'), input = el('input'), count = el('p', undefined, 'muted notes-count');
  input.type = 'search'; input.id = 'notes-q'; input.maxLength = 100; input.placeholder = '개념, 질문, 답변 검색'; input.setAttribute('aria-label', '내 노트 검색');
  count.setAttribute('aria-live', 'polite');
  form.append(input); box.append(form, count);
  const list = el('div', undefined, 'notes-groups'); box.append(list);
  let pending = null;   // note id currently asking for delete confirmation
  const remove = async n => {
    try { await api('tutor/notes/delete', { note_id: n.id }); }
    catch (e) { notice(e.message || '노트를 삭제하지 못했어요.'); pending = null; render(); return; }
    notes = notes.filter(x => x.id !== n.id); pending = null; notice('노트를 삭제했습니다.');
    if (!notes.length) { form.remove(); count.remove(); list.remove(); const e = emptyCard(); box.append(e); e.focus({ preventScroll: true }); return; }
    render(); input.focus({ preventScroll: true });
  };
  const render = () => {
    const q = input.value.trim().toLowerCase(); let shown = 0, g = 0;
    const groups = new Map();
    for (const n of notes) { if (!groups.has(n.concept_id)) groups.set(n.concept_id, { title: n.concept_title, category: n.category, items: [] }); groups.get(n.concept_id).items.push(n); }
    list.replaceChildren();
    for (const grp of groups.values()) {
      const items = q ? grp.items.filter(n => [grp.title, grp.category, n.question, n.answer].join(' ').toLowerCase().includes(q)) : grp.items;
      if (!items.length) continue;
      g++; shown += items.length;
      const card = el('article', undefined, 'card note-group'), top = el('div', undefined, 'card-top');
      top.append(el('h3', grp.title), el('span', grp.category, 'tag'), el('span', items.length + '개', 'muted'));
      card.append(top);
      for (const n of items) {
        const it = el('div', undefined, 'feedback saved-note');
        it.append(el('strong', n.question), el('p', n.answer, 'pre'), el('small', date(n.created), 'muted'));
        const act = el('div', undefined, 'note-actions');
        if (pending === n.id) {
          act.setAttribute('role', 'group'); act.setAttribute('aria-label', '노트 삭제 확인');
          const msg = el('span', '이 노트를 삭제할까요? 되돌릴 수 없어요.', 'note-confirm');
          const yes = el('button', '삭제 확인', 'secondary danger'), no = el('button', '취소', 'secondary');
          yes.type = 'button'; no.type = 'button';
          yes.setAttribute('aria-label', `삭제 확인: ${n.question}`);
          yes.addEventListener('click', async () => { yes.disabled = no.disabled = true; await remove(n); });
          no.addEventListener('click', () => { pending = null; render(); const b = list.querySelector(`[data-note="${CSS.escape(String(n.id))}"]`); if (b) b.focus(); });
          act.append(msg, yes, no);
          queueMicrotask(() => no.isConnected && no.focus({ preventScroll: true }));
        } else {
          const del = el('button', '삭제', 'secondary note-delete'); del.type = 'button'; del.dataset.note = String(n.id);
          del.setAttribute('aria-label', `노트 삭제: ${n.question}`);
          del.addEventListener('click', () => { pending = n.id; render(); });
          act.append(del);
        }
        it.append(act); card.append(it);
      }
      list.append(card);
    }
    count.textContent = shown ? `개념 ${g}개 · 노트 ${shown}개` + (q ? ' (검색 결과)' : '') : '';
    if (!shown) list.append(el('p', '검색 결과가 없습니다.', 'note empty-search'));
  };
  let composing = false;
  input.addEventListener('compositionstart', () => { composing = true; });
  input.addEventListener('compositionend', () => { composing = false; render(); });
  input.addEventListener('input', () => { if (!composing) { pending = null; render(); } });
  render(); content.replaceChildren(box);
}

// ---------------------------------------------------------------- merged knowledge view (read-only, searchable)
const dict = { q: '', sort: 'date', page: 1 };
const DICT_PAGE_SIZE = 10;
async function dictionary() {
  const box = el('div'), results = el('div');
  let request = null, version = 0, debounce = null, composing = false;
  const form = el('form', undefined, 'dict-search'), input = el('input'), sort = el('select');
  input.type = 'search'; input.id = 'dict-q'; input.value = dict.q; input.maxLength = 100; input.placeholder = '예: 트랜잭션, index, ACID'; input.setAttribute('aria-label', '사전 검색');
  sort.id = 'dict-sort'; sort.setAttribute('aria-label', '정렬');
  for (const [v, t] of [['name', '이름순'], ['date', '날짜순']]) { const o = el('option', t); o.value = v; sort.append(o); }
  sort.value = dict.sort;
  const invalidate = () => { clearTimeout(debounce); version++; if (request) request.abort(); };
  const search = () => {
    invalidate(); if (composing || !box.isConnected || view !== 'dictionary') return;
    dict.q = input.value.trim(); dict.page = 1;
    load().catch(e => notice(e.message));
  };
  const schedule = () => {
    invalidate();
    if (!composing) debounce = setTimeout(search, 180);
  };
  const submit = el('button', '검색', 'primary'); submit.type = 'submit';
  form.append(input, sort, submit);
  form.addEventListener('submit', e => { e.preventDefault(); if (!composing) search(); });
  sort.addEventListener('change', () => { dict.sort = sort.value; search(); });
  input.addEventListener('input', schedule);
  input.addEventListener('compositionstart', () => { composing = true; invalidate(); });
  input.addEventListener('compositionend', () => { composing = false; schedule(); });
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (composing || e.isComposing || e.keyCode === 229)) e.preventDefault();
  });
  box.append(form, results); content.replaceChildren(box);
  async function load(scroll) {
    invalidate(); const currentVersion = version;
    request = new AbortController();
    const p = new URLSearchParams({ page: String(dict.page), sort: dict.sort, page_size: String(DICT_PAGE_SIZE) });
    if (dict.q) p.set('q', dict.q);
    let r;
    try {
      const response = await fetch('/api/dictionary?' + p, {signal: request.signal});
      r = await response.json();
      if (currentVersion !== version || !box.isConnected || view !== 'dictionary') return;
      if (!response.ok) throw Error(typeof r.detail === 'string' ? r.detail : 'Search failed');
    } catch (e) {
      if (e.name !== 'AbortError' && currentVersion === version && box.isConnected && view === 'dictionary') throw e;
      return;
    }
    dict.page = r.page;
    results.replaceChildren();
    const status = el('p', `${r.total}개 항목`, 'muted'); status.setAttribute('aria-live', 'polite');
    const list = el('div', undefined, 'dict-list');
    if (!r.items.length) list.append(el('p', '검색 결과가 없습니다.', 'note'));
    for (const it of r.items) {
      const c = el('article', undefined, 'card dict-item'), top = el('div', undefined, 'card-top');
      top.append(el('span', it.category, 'tag'), el('span', [it.en, ...it.abbr].filter(Boolean).join(' · '), 'muted'));
      c.append(top, el('h3', it.title), el('p', it.summary, 'note dict-summary'));
      const toggle = button('자세히 보기', () => openConcept(it.id, toggle), 'secondary');
      toggle.setAttribute('aria-haspopup','dialog');
      const act = el('div', undefined, 'actions'); act.append(toggle); c.append(act); list.append(c);
    }
    results.append(status, list);
    if (r.pages > 1) {
      const nav = el('nav', undefined, 'pager'); nav.setAttribute('aria-label', '사전 페이지');
      const go = n => async () => { dict.page = n; await load(true); };
      const prev = button('← 이전', go(r.page - 1), 'secondary'), next = button('다음 →', go(r.page + 1), 'secondary');
      prev.disabled = r.page <= 1; next.disabled = r.page >= r.pages;
      nav.append(prev);
      const nums = new Set([1, r.pages]), span = r.pages <= 7 ? r.pages : 1;
      for (let n = r.page - span; n <= r.page + span; n++) if (n >= 1 && n <= r.pages) nums.add(n);
      let last = 0;
      for (const n of [...nums].sort((x, y) => x - y)) {
        if (n - last > 1) nav.append(el('span', '…', 'muted pager-gap'));
        const b = button(String(n), go(n), 'secondary page-num' + (n === r.page ? ' active' : ''));
        b.setAttribute('aria-label', `${n}페이지`); if (n === r.page) { b.setAttribute('aria-current', 'page'); b.disabled = true; }
        nav.append(b); last = n;
      }
      nav.append(next); results.append(nav);
    }
    if (scroll) form.scrollIntoView({block: 'start'});
  }
  await load();
}

async function openConcept(id, opener) {
  const t=await api('dictionary/'+encodeURIComponent(id)), modal=el('dialog',undefined,'concept-modal');
  modal.setAttribute('aria-label',t.title+' 이론 상세');
  const close=el('button','닫기 ×','secondary modal-close');close.setAttribute('aria-label','상세 닫기');
  const restore=()=>{modal.remove();if(opener.isConnected)opener.focus();};
  close.addEventListener('click',()=>{modal.close();restore();});
  modal.append(close,theoryCard(t));
  modal.addEventListener('close',restore,{once:true});
  document.body.append(modal);modal.showModal();close.focus();
}
