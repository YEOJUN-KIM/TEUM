// ST-M04: Android-only glue that points the UNCHANGED desktop backup screen at the two native file dialogs.
// Export: click on "전체 백업 내보내기" -> GET /api/backup/export?format=zip&scope=full (native "save as" dialog).
// Import: click on the file drop zone  -> GET /api/backup/pick (native "open" dialog + validation), then the shared
// renderBackupPreview() shows one short replacement warning with a single 확인 (or 취소) that restores the backup.
// The page never sees a file, a path or a URI.
(function () {
  'use strict';
  const EXPORT = '/api/backup/export?format=zip&scope=full', PICK = '/api/backup/pick';
  let busy = false, token = 0;

  const fmt = n => n < 1024 ? n + 'B' : n < 1048576 ? (n / 1024).toFixed(1) + 'KB' : (n / 1048576).toFixed(1) + 'MB';
  const text = (tag, t, cls) => { const e = document.createElement(tag); e.textContent = t; if (cls) e.className = cls; return e; };

  async function call(path) {
    const r = await fetch(path), j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(typeof j.detail === 'string' ? j.detail : '요청을 처리하지 못했습니다.');
    return j;
  }

  function setBusy(on, root) {
    busy = on;
    root.querySelectorAll('a.dl, label.bk-drop').forEach(e => e.setAttribute('aria-busy', on ? 'true' : 'false'));
  }

  function exportMsg(dl) {
    const row = dl.closest('.actions');
    let m = row && row.nextElementSibling && row.nextElementSibling.classList.contains('m04-export-msg') ? row.nextElementSibling : null;
    if (!m && row) { m = text('p', '', 'bk-msg m04-export-msg'); m.setAttribute('role', 'status'); row.after(m); }
    return m || text('p', '');
  }

  async function startExport(dl) {
    if (busy) return;
    const msg = exportMsg(dl), root = document;
    setBusy(true, root); msg.textContent = '저장할 위치를 선택해 주세요…';
    try {
      const j = await call(EXPORT);
      msg.textContent = j.cancelled ? '저장을 취소했어요. 아무것도 저장되지 않았습니다.'
        : `백업 파일을 저장했습니다: ${j.name} · ${fmt(j.bytes)}`;
    } catch (e) {
      msg.textContent = e.message;
    } finally { setBusy(false, root); }
  }

  async function startPick(zone) {
    if (busy) return;
    const card = zone.closest('.bk-card'), pv = card.querySelector('.bk-preview'), msg = card.querySelector('.bk-msg');
    const my = ++token;
    setBusy(true, document); msg.textContent = '백업 파일을 선택해 주세요…'; pv.replaceChildren();
    try {
      const j = await call(PICK);
      if (my !== token || !zone.isConnected) return;               // the screen changed while the dialog was open
      if (j.cancelled) { msg.textContent = '파일 선택을 취소했어요. 아무것도 바뀌지 않았습니다.'; return; }
      msg.textContent = '';
      const nm = zone.querySelector('.bk-name'), sub = zone.querySelector('.bk-sub');
      if (nm) nm.textContent = j.file.name;
      if (sub) sub.textContent = fmt(j.file.bytes) + ' · 눌러서 다른 파일 선택';
      zone.classList.add('has-file');
      if (typeof renderBackupPreview !== 'function') throw Error('미리보기를 표시할 수 없습니다.');
      renderBackupPreview(pv, j.preview, () => {
        msg.textContent = '가져오기를 취소했어요. 아무것도 바뀌지 않았습니다.';
        if (nm) nm.textContent = '백업 파일 선택';
        if (sub) sub.textContent = 'PC에서 내보낸 전체 백업 ZIP 파일을 선택하세요';
        zone.classList.remove('has-file');
      });
    } catch (e) {
      if (my === token && zone.isConnected) msg.textContent = e.message;
    } finally { setBusy(false, document); }
  }

  document.addEventListener('click', ev => {
    const t = ev.target;
    if (!(t instanceof Element)) return;
    const dl = t.closest('a.dl');
    if (dl && dl.getAttribute('href') === EXPORT) { ev.preventDefault(); ev.stopImmediatePropagation(); startExport(dl); return; }
    const zone = t.closest('label.bk-drop');
    if (zone) { ev.preventDefault(); ev.stopImmediatePropagation(); startPick(zone); }
  }, true);

  // Tidy the existing screen once per render: the drag-and-drop hint does not apply here.
  function decorate() {
    const zone = document.querySelector('label.bk-drop:not([data-m04])');
    if (!zone) return;
    zone.dataset.m04 = '1';
    const sub = zone.querySelector('.bk-sub');
    if (sub) sub.textContent = 'PC에서 내보낸 전체 백업 ZIP 파일을 선택하세요';
  }
  new MutationObserver(decorate).observe(document.documentElement, { childList: true, subtree: true });
})();
