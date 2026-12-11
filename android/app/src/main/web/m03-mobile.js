// ST-M03: Android-only portrait overlay (bottom navigation + theory swipe). Packaged by the Android build only.
// It never talks to the bridge itself: every action is a click on an existing, unchanged desktop control.
(function () {
  'use strict';
  // ---- swipe decision (pure; unit-tested) ---------------------------------------------------------------------
  const SWIPE = { minDx: 64, ratio: 2, maxDy: 80, maxMs: 800, edge: 24, cooldownMs: 500 };
  // start/end: {x,y,t}; returns 'next' (finger moved left), 'prev' (moved right) or null.
  function classifySwipe(start, end, width, cfg) {
    const c = cfg || SWIPE;
    if (!start || !end) return null;
    const dx = end.x - start.x, dy = end.y - start.y, dt = end.t - start.t;
    if (dt < 0 || dt > c.maxMs) return null;
    if (width && (start.x < c.edge || start.x > width - c.edge)) return null;   // system back-gesture zone
    if (Math.abs(dx) < c.minDx || Math.abs(dy) > c.maxDy || Math.abs(dx) < Math.abs(dy) * c.ratio) return null;
    return dx < 0 ? 'next' : 'prev';
  }
  // Finger-follow offset of the card: 1:1 while the swipe direction can navigate, rubber-band (heavily damped, capped) at a
  // boundary (first page: no previous; last current page: finishing stays an explicit tap).
  function dragOffset(dx, canGo, width) {
    if (canGo) return Math.max(-width, Math.min(width, dx));
    return Math.sign(dx) * Math.min(Math.abs(dx) * 0.25, 36);
  }
  // Release decision for a horizontal drag: the existing quick-flick rule, or a slow drag past 40% of the width.
  function releaseDir(start, end, width, cfg) {
    const c = cfg || SWIPE, quick = classifySwipe(start, end, width, c);
    if (quick) return quick;
    if (!start || !end || end.t < start.t) return null;
    const dx = end.x - start.x, dy = end.y - start.y;
    if (Math.abs(dy) > c.maxDy || Math.abs(dx) < Math.abs(dy) * c.ratio || Math.abs(dx) < width * 0.4) return null;
    return dx < 0 ? 'next' : 'prev';
  }
  const BLOCK = 'input,textarea,select,button,a,summary,details,label,dialog,[contenteditable],[role=textbox],[role=button],.tutor-float,.tutor-panel,.tutor-wrap,.progress';
  function blockedTarget(t) { return !!(t && t.closest && t.closest(BLOCK)); }
  function hasSelection() { const s = window.getSelection && window.getSelection(); return !!(s && !s.isCollapsed && String(s).length); }

  window.__m03 = { classifySwipe, SWIPE, blockedTarget, dragOffset, releaseDir };
  if (typeof document === 'undefined' || !document.documentElement) return;   // pure-logic load (unit test)

  // ---- bottom navigation --------------------------------------------------------------------------------------
  const ICONS = {
    study: 'M4 5.5A1.5 1.5 0 0 1 5.5 4H11v15H5.5A1.5 1.5 0 0 0 4 20.5zM20 5.5A1.5 1.5 0 0 0 18.5 4H13v15h5.5a1.5 1.5 0 0 1 1.5 1.5z',
    problems: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.6 2.2c-.7.4-1.1.9-1.1 1.8M12 17h.01',
    dictionary: 'M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11',
    history: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
    more: 'M5 12h.01M12 12h.01M19 12h.01'
  };
  const PRIMARY = ['study', 'problems', 'dictionary', 'history'], MORE = ['notes', 'backup', 'settings'];
  function icon(name) {
    const NS = 'http://www.w3.org/2000/svg', s = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true'); s.setAttribute('focusable', 'false');
    p.setAttribute('d', ICONS[name]); if (name === 'more') p.setAttribute('stroke-width', '3.4');
    s.append(p); return s;
  }
  function init() {
    const orig = {};
    document.querySelectorAll('aside nav button[data-view]').forEach(b => { orig[b.dataset.view] = b; });
    if (!orig.study || document.getElementById('m03-nav')) return;
    const label = v => { const sp = orig[v].querySelector('span'); return sp ? sp.textContent : v; };
    const nav = document.createElement('nav'); nav.id = 'm03-nav'; nav.setAttribute('aria-label', '주 메뉴');
    const sheet = document.createElement('div'); sheet.id = 'm03-more'; sheet.hidden = true; sheet.setAttribute('role', 'group'); sheet.setAttribute('aria-label', '더보기 메뉴');
    const items = {};
    function closeSheet(focus) { sheet.hidden = true; more.setAttribute('aria-expanded', 'false'); if (focus) more.focus(); }
    const go = v => { closeSheet(); orig[v].click(); };
    const more = document.createElement('button'); more.type = 'button'; more.id = 'm03-more-btn';
    more.setAttribute('aria-haspopup', 'true'); more.setAttribute('aria-expanded', 'false'); more.setAttribute('aria-controls', 'm03-more');
    more.append(icon('more'), Object.assign(document.createElement('span'), { textContent: '더보기' }));
    for (const v of PRIMARY) {
      if (!orig[v]) continue;
      const b = document.createElement('button'); b.type = 'button'; b.dataset.m03 = v;
      b.append(icon(v), Object.assign(document.createElement('span'), { textContent: label(v) }));
      b.addEventListener('click', () => go(v)); nav.append(b); items[v] = b;
    }
    nav.append(more);
    for (const v of MORE) {
      if (!orig[v]) continue;
      const b = document.createElement('button'); b.type = 'button'; b.dataset.m03 = v; b.textContent = label(v);
      b.addEventListener('click', () => go(v)); sheet.append(b); items[v] = b;
    }
    more.addEventListener('click', () => { const open = sheet.hidden; sheet.hidden = !open; more.setAttribute('aria-expanded', String(open)); if (open && sheet.firstElementChild) sheet.firstElementChild.focus(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !sheet.hidden) { e.preventDefault(); closeSheet(true); } });
    document.addEventListener('pointerdown', e => { if (!sheet.hidden && !sheet.contains(e.target) && !more.contains(e.target)) closeSheet(); }, true);
    document.body.append(nav, sheet);
    const sync = () => {
      const act = Object.keys(orig).find(v => orig[v].classList.contains('active')) || 'study';
      for (const v in items) { if (v === act) items[v].setAttribute('aria-current', 'page'); else items[v].removeAttribute('aria-current'); }
      if (MORE.includes(act)) more.setAttribute('aria-current', 'page'); else more.removeAttribute('aria-current');
    };
    new MutationObserver(sync).observe(document.querySelector('aside nav'), { attributes: true, subtree: true, attributeFilter: ['class'] });
    sync();
  }

  // ---- theory swipe -------------------------------------------------------------------------------------------
  // Left = next, right = previous; the arrows are hidden on Android. The card follows the finger, then either slides out
  // and the reader's own (hidden) button is clicked, or snaps back. Delegating to the buttons keeps understood/continue
  // semantics, the read-only previous pages, the first-page no-op, the explicit finish and the in-flight guard the page's own.
  const reduce = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  let start = null, phase = 'idle', card = null, lockedUntil = 0, enter = null;
  function reset() { if (phase === 'drag') snapBack(); start = null; phase = 'idle'; card = null; }
  function target(dir) {
    const reader = document.querySelector('.theory-reader');
    if (!reader) return null;
    const btn = reader.querySelector(dir === 'next' ? '.reader-next' : '.reader-prev');
    if (!btn || btn.disabled || btn.hidden) return null;           // first page: previous is a disabled ghost
    if (dir === 'next' && btn.classList.contains('reader-finish')) return null;   // last page: finishing stays an explicit tap
    return btn;
  }
  function snapBack() {
    const c = card; if (!c) return;
    if (reduce()) { c.style.transform = ''; return; }
    c.style.transition = 'transform 180ms ease-out'; c.style.transform = '';
    setTimeout(() => { c.style.transition = ''; }, 220);
  }
  function onStart(e) {
    start = null; phase = 'idle'; card = null;
    if (e.touches.length !== 1 || performance.now() < lockedUntil) return;
    const reader = document.querySelector('.theory-reader');
    if (!reader || !reader.contains(e.target) || blockedTarget(e.target) || hasSelection()) return;
    if (document.querySelector('dialog[open]')) return;
    const t = e.touches[0];
    if (t.clientX < SWIPE.edge || t.clientX > window.innerWidth - SWIPE.edge) return;   // system back-gesture zone
    start = { x: t.clientX, y: t.clientY, t: e.timeStamp }; phase = 'pending';
    card = reader.querySelector('.theory-card');
  }
  function onMove(e) {
    if (!start) return;
    if (e.touches.length !== 1) { reset(); return; }
    const t = e.touches[0], dx = t.clientX - start.x, dy = t.clientY - start.y;
    if (phase === 'pending') {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < 10) return;
      phase = Math.abs(dx) > Math.abs(dy) * 1.2 ? 'drag' : 'scroll';   // vertical intent: leave the page scroll alone
      if (phase === 'drag' && card) card.style.transition = 'none';
    }
    if (phase !== 'drag' || !card || !card.isConnected) return;
    const dir = dx < 0 ? 'next' : 'prev';
    card.style.transform = 'translateX(' + dragOffset(dx, !!target(dir), window.innerWidth) + 'px)';
  }
  function commit(dir, btn, c) {
    lockedUntil = performance.now() + SWIPE.cooldownMs;
    enter = { dir, until: performance.now() + 4000 };
    const fire = () => {
      btn.click();
      setTimeout(() => { if (c.isConnected) { enter = null; c.style.transition = ''; c.style.transform = ''; } }, 1500);   // nothing re-rendered: restore
    };
    if (reduce()) { fire(); return; }
    c.style.transition = 'transform 140ms ease-out';
    c.style.transform = 'translateX(' + (dir === 'next' ? '-' : '') + window.innerWidth + 'px)';
    setTimeout(fire, 140);
  }
  function onEnd(e) {
    const s = start, ph = phase, c = card; start = null; phase = 'idle'; card = null;
    if (!s || ph !== 'drag' || !c) return;
    if (e.touches.length || !e.changedTouches.length) { card = c; snapBack(); card = null; return; }
    const t = e.changedTouches[0];
    const dir = hasSelection() ? null : releaseDir(s, { x: t.clientX, y: t.clientY, t: e.timeStamp }, window.innerWidth);
    const btn = dir && c.isConnected ? target(dir) : null;
    if (btn && performance.now() >= lockedUntil) commit(dir, btn, c); else { card = c; snapBack(); card = null; }
  }
  // The next page slides in from the side the finger is moving toward.
  function watchEnter() {
    const host = document.getElementById('content');
    if (!host) return;
    new MutationObserver(() => {
      if (!enter || performance.now() > enter.until) { enter = null; return; }
      const c = document.querySelector('.theory-reader .theory-card');
      if (!c || c.dataset.m03In) return;
      c.dataset.m03In = '1';
      const from = enter.dir === 'next' ? '40%' : '-40%'; enter = null;
      if (!reduce() && c.animate) c.animate([{ transform: 'translateX(' + from + ')', opacity: 0.2 }, { transform: 'none', opacity: 1 }], { duration: 180, easing: 'ease-out' });
    }).observe(host, { childList: true, subtree: true });
  }
  // Position vs. completion: the green segments are completed theories (unchanged, never altered by paging); the segment of
  // the page currently shown gets a ring, so paging backward (read-only) is visibly a position change, not an undo.
  function markHere() {
    const r = document.querySelector('.theory-reader'); if (!r) return;
    const bar = r.querySelector('.progress'), n = parseInt(r.dataset.page, 10);
    if (!bar || !n) return;
    [...bar.children].forEach((seg, i) => seg.classList.toggle('here', i === n - 1));
    const done = bar.getAttribute('aria-valuenow'), tot = bar.getAttribute('aria-valuemax');
    bar.setAttribute('aria-valuetext', '완료 ' + done + '/' + tot + ' · 현재 ' + n + '쪽');
  }
  function watchHere() {
    const host = document.getElementById('content'); if (!host) return;
    new MutationObserver(markHere).observe(host, { childList: true, subtree: true });
    markHere();
  }
  document.addEventListener('touchstart', onStart, { passive: true });
  document.addEventListener('touchmove', onMove, { passive: true });
  document.addEventListener('touchend', onEnd, { passive: true });
  document.addEventListener('touchcancel', reset, { passive: true });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watchEnter); else watchEnter();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watchHere); else watchHere();
  document.documentElement.classList.add('m03');
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
