// Mock-only current UX regression. Start e2e_server.py 8791, then run this function with Playwright.
async (page) => {
  const BASE='http://127.0.0.1:8791', log=[];
  const ok=(v,m)=>{if(!v)throw Error(m);log.push(m);};
  const stats=async()=>(await page.request.get(BASE+'/__mock/stats')).json();
  await page.request.post(BASE+'/__mock/reset/fresh');
  await page.goto(BASE);await page.locator('.tutor-fab').click();await page.locator('.tutor-q:not([disabled])').waitFor();
  ok(await page.locator('nav button').count()===6,'six separate navigation entries');
  ok(await page.locator('.option').count()===0,'Today is theory only');
  const q=page.locator('.tutor-q');
  ok(await page.locator('.tutor input[type=checkbox]').count()===0,'no tutor consent checkbox');
  await q.fill('native keyboard question');await q.press('Shift+Enter');
  ok((await q.inputValue()).endsWith('\n'),'Shift Enter adds newline');
  ok((await stats()).responses===0,'no call while drafting');
  await q.press('Enter');await page.locator('.tutor-answer').waitFor();
  ok((await stats()).responses===1,'Enter sends exactly once');
  await q.fill('followup');await page.locator('.tutor-send .primary').click();
  await page.waitForFunction(()=>document.querySelector('.tutor-log').textContent.includes('2/8'));
  ok((await stats()).responses===2,'explicit click sends followup once');
  await page.locator('.tutor-answer .secondary').first().click();await page.locator('.saved-note').waitFor();
  for(let i=0;i<5;i++) {
    await page.locator('.theory-actions .primary').click();
    await page.waitForFunction(()=>!busy);
  }
  await page.locator('.badge').filter({hasText:'THEORY COMPLETE'}).waitFor();
  await page.reload();await page.locator('.badge').filter({hasText:'THEORY COMPLETE'}).waitFor();
  await page.locator('nav [data-view=problems]').click();
  await page.locator('.problem-choices .primary').click();
  for(let i=0;i<5;i++){
    await page.locator('.option').first().click();
    await page.waitForFunction(()=>!busy);
    await page.locator('#content > article > button').last().click();
    await page.waitForFunction(()=>!busy);
  }
  await page.locator('nav [data-view=dictionary]').click();await page.locator('.dict-item').first().waitFor();
  for(const query of ['gi','git','']){
    const response=page.waitForResponse(r=>r.url().includes('/api/dictionary?')&&new URL(r.url()).searchParams.get('q')===(query||null));
    await page.locator('#dict-q').fill(query);await response;
    const expected=await (await page.request.get(BASE+'/api/dictionary?'+new URLSearchParams({q:query}))).json();
    await page.waitForFunction(t=>JSON.stringify([...document.querySelectorAll('.dict-item h3')].map(n=>n.textContent))===JSON.stringify(t),expected.items.map(i=>i.title));
  }
  await page.locator('.dict-item button').first().click();await page.locator('dialog .tutor-q').waitFor();
  ok(await page.locator('dialog .theory-card').count()===1,'dictionary modal shares theory renderer');
  ok(await page.locator('dialog .theory-actions').count()===0,'dictionary cannot advance Today');
  await page.locator('dialog .tutor-q').fill('dictionary question');await page.locator('dialog .tutor-q').press('Enter');
  await page.locator('dialog .tutor-out .feedback').waitFor();await page.keyboard.press('Escape');
  ok((await stats()).responses===3,'only three deliberate requests across Today and dictionary');
  return log;
}
