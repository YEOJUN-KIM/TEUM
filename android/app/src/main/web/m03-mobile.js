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
  const BLOCK = 'input,textarea,select,button,a,summary,details,label,dialog,[contenteditable],[role=textbox],[role=button],.tutor-float,.tutor-panel,.tutor-wrap,.progress';
  function blockedTarget(t) { return !!(t && t.closest && t.closest(BLOCK)); }
  function hasSelection() { const s = window.getSelection && window.getSelection(); return !!(s && !s.isCollapsed && String(s).length); }

  window.__m03 = { classifySwipe, SWIPE, blockedTarget };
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
  // Left = next, right = previous. Delegates to the reader's own buttons, so understood/continue semantics, the
  // read-only previous pages, the first-page no-op, the explicit finish and the in-flight guard stay the page's own.
  let start = null, lockedUntil = 0;
  function reset() { start = null; }
  function onStart(e) {
    start = null;
    if (e.touches.length !== 1) return;
    const reader = document.querySelector('.theory-reader');
    if (!reader || !reader.contains(e.target) || blockedTarget(e.target) || hasSelection()) return;
    if (document.querySelector('dialog[open]')) return;
    const t = e.touches[0]; start = { x: t.clientX, y: t.clientY, t: e.timeStamp };
  }
  function onEnd(e) {
    const s = start; start = null;
    if (!s || e.touches.length || !e.changedTouches.length) return;
    const t = e.changedTouches[0];
    const dir = classifySwipe(s, { x: t.clientX, y: t.clientY, t: e.timeStamp }, window.innerWidth);
    if (!dir || hasSelection()) return;
    const reader = document.querySelector('.theory-reader');
    if (!reader) return;
    const now = e.timeStamp;
    if (now < lockedUntil) return;                                 // duplicate / bounced swipe right after a navigation
    const btn = reader.querySelector(dir === 'next' ? '.reader-next' : '.reader-prev');
    if (!btn || btn.disabled || btn.hidden) return;                // first page: previous is a disabled ghost
    if (dir === 'next' && btn.classList.contains('reader-finish')) return;   // last page: finishing stays an explicit tap
    lockedUntil = now + SWIPE.cooldownMs;
    btn.click();
  }
  document.addEventListener('touchstart', onStart, { passive: true });
  document.addEventListener('touchend', onEnd, { passive: true });
  document.addEventListener('touchcancel', reset, { passive: true });
  document.addEventListener('touchmove', e => { if (start && e.touches.length > 1) start = null; }, { passive: true });
  document.documentElement.classList.add('m03');
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
