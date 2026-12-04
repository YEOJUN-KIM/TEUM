// Mock-only regression for the Today floating AI tutor. Start `python e2e_server.py 8795`, then run this function with
// Playwright (page.request / page.locator). It never talks to OpenAI: the server answers with canned SSE text.
async (page) => {
  const BASE = 'http://127.0.0.1:8795', log = [];
  const ok = (v, m) => { if (!v) throw Error('FAIL ' + m); log.push('ok ' + m); };
  const stats = async () => (await page.request.get(BASE + '/__mock/stats')).json();
  await page.request.post(BASE + '/__mock/reset/fresh');
  await page.goto(BASE); await page.locator('.tutor-fab').waitFor();
  const title1 = await page.locator('.theory-card h2').textContent();
  ok(await page.locator('.tutor-panel').isHidden(), 'panel closed initially');
  await page.locator('.tutor-fab').click(); await page.locator('.tutor-q:not([disabled])').waitFor();
  ok((await page.locator('.tutor-hello').textContent()) === '무엇을 도와드릴까요?', 'welcome text');
  ok((await page.locator('.tutor-concept').textContent()).includes(title1), 'concept label');
  ok(await page.evaluate(() => document.activeElement.classList.contains('tutor-q')), 'focus in composer');
  const pb = await page.locator('.tutor-panel').boundingBox(), fb = await page.locator('.tutor-fab').boundingBox();
  ok(pb.y + pb.height <= fb.y, 'panel opens above the button');
  const q = page.locator('.tutor-q');
  await q.fill('첫 질문'); await q.press('Shift+Enter'); ok((await q.inputValue()).endsWith('\n'), 'Shift+Enter newline');
  await q.evaluate(e => { e.dispatchEvent(new CompositionEvent('compositionstart')); e.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 229, isComposing: true, bubbles: true, cancelable: true })); });
  ok((await stats()).responses === 0, 'IME Enter does not send');
  await q.evaluate(e => e.dispatchEvent(new CompositionEvent('compositionend')));
  await q.evaluate(e => { const k = () => e.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })); k(); k(); });
  await page.locator('.tutor-answer').waitFor();
  ok((await stats()).responses === 1, 'double Enter sends once');
  const save = page.locator('.tutor-answer .secondary').first();
  await save.click(); await page.waitForFunction(() => /저장됨/.test(document.querySelector('.tutor-answer .secondary').textContent));
  ok((await save.textContent()) === '저장됨' && await save.isDisabled(), 'saved and disabled');
  ok(await page.locator('.saved-note').count() === 0, 'Today shows no saved-notes section (managed in 내 노트)');
  ok((await (await page.request.get(BASE + '/api/tutor/notes')).json()).length === 1, 'one saved note stored');
  await page.keyboard.press('Escape');
  ok(await page.locator('.tutor-panel').isHidden(), 'ESC closes');
  ok(await page.evaluate(() => document.activeElement.classList.contains('tutor-fab')), 'focus returns to button');
  await page.locator('.tutor-fab').click(); await page.locator('.tutor-q:not([disabled])').waitFor();
  ok(await page.locator('.tutor-answer').count() === 1, 'thread preserved after reopen');
  await q.fill('후속'); await page.locator('.tutor-send .primary').click();
  await page.waitForFunction(() => document.querySelectorAll('.tutor-answer').length === 2);
  ok((await page.locator('.tutor-answer small').last().textContent()).includes('2/8'), 'follow-up stays in the thread');
  await q.fill('이전 개념 질문'); await q.press('Enter');
  await page.locator('.theory-actions .primary').click();
  await page.waitForFunction(t => document.querySelector('.theory-card h2') && document.querySelector('.theory-card h2').textContent !== t, title1);
  await page.waitForTimeout(600);
  ok((await stats()).responses === 3, 'stale send counted once');
  await page.locator('.tutor-fab').click(); await page.locator('.tutor-q:not([disabled])').waitFor();
  ok(await page.locator('.tutor-answer,.tutor-user').count() === 0, 'no stale messages on next concept');
  ok(await page.locator('.saved-note').count() === 0, 'no saved-note DOM on Today');
  return log.join('\n');
}
