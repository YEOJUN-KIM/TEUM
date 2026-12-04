// Run only on e2e_server.py in Orca eval. Synthetic IME events cover composition guards;
// use Orca keypress separately for native Enter / Shift+Enter behavior.
async function verifySendSearch() {
  if (!location.href.startsWith('http://127.0.0.1:8796/')) throw Error('Mock port required');
  const log = [], ok = (v, m) => { if (!v) throw Error(m); log.push(m); };
  const pause = ms => new Promise(r => setTimeout(r, ms));
  const wait = async fn => { for (let i=0;i<150;i++) { if(await fn())return; await pause(20); } throw Error('Timeout: '+fn); };
  const calls = async () => (await (await fetch('/__mock/stats')).json()).responses;
  const key = (q, options={}) => q.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true, cancelable:true, ...options}));
  await wait(() => document.querySelector('.tutor-fab') && !busy);document.querySelector('.tutor-fab').click();
  await wait(() => document.querySelector('.tutor-q') && !document.querySelector('.tutor-q').disabled && !busy);
  const start = await calls(), q = document.querySelector('.tutor-q');
  ok(!document.querySelector('.tutor input[type=checkbox]'), 'no per-send checkbox');
  ok(!!document.querySelector('.tutor-disclosure'), 'single-request disclosure visible');
  q.value='';key(q);await pause(100);ok(await calls()===start,'empty input blocked');
  q.value='IME question';
  q.dispatchEvent(new CompositionEvent('compositionstart'));key(q);
  q.dispatchEvent(new CompositionEvent('compositionend'));
  key(q,{isComposing:true});key(q,{keyCode:229});key(q,{shiftKey:true});
  await pause(250);ok(await calls()===start,'composition events, isComposing, 229 and Shift Enter never send');
  q.value='Deliberate Enter';key(q);key(q);document.querySelector('.tutor-send .primary').click();
  await wait(()=>!busy && !q.disabled);ok(await calls()===start+1,'Enter plus pending duplicates produce one request');
  q.value='Draft only';q.dispatchEvent(new InputEvent('input',{bubbles:true}));
  await pause(350);ok(await calls()===start+1,'draft typing produces no background inference');
  q.value='FAIL please';key(q);await wait(()=>!busy && !q.disabled);await pause(150);
  ok(await calls()===start+2 && document.querySelector('.bridge-warning'),'failed explicit send has no retry');
  document.querySelector('nav [data-view=dictionary]').click();await wait(()=>document.querySelector('#dict-q')&&!busy);
  const input=document.querySelector('#dict-q');
  const titles=()=>[...document.querySelectorAll('.dict-item h3')].map(n=>n.textContent);
  const expected=async query=>(await (await fetch('/api/dictionary?'+new URLSearchParams({q:query,page:'1'}))).json()).items.map(i=>i.title);
  const change=value=>{input.value=value;input.dispatchEvent(new InputEvent('input',{bubbles:true}));};
  const matches=async query=>JSON.stringify(titles())===JSON.stringify(await expected(query));
  change('gi');await wait(()=>dict.q==='gi');await wait(()=>matches('gi'));ok(true,'progressive gi has existing matching results');
  change('git');await wait(()=>dict.q==='git');await wait(()=>matches('git'));ok(true,'progressive git has existing matching results');
  change('');await wait(()=>dict.q==='');await wait(()=>matches(''));ok(true,'clear restores default list');
  ok(document.querySelector('#dict-q')===input,'search keeps input mounted');
  const originalFetch=window.fetch;let delayed=false, aborted=false;
  window.fetch=async(url,opts)=>{
    if(String(url).startsWith('/api/dictionary?')&&new URL(url,location).searchParams.get('q')==='gi'){
      delayed=true;opts?.signal?.addEventListener('abort',()=>aborted=true);
      // Ignore abort on purpose to prove the response version guard independently.
      const response=await originalFetch(url);await pause(650);return response;
    }
    return originalFetch(url,opts);
  };
  try {
    change('gi');await wait(()=>delayed);change('git');await wait(()=>dict.q==='git');await wait(()=>matches('git'));
    await pause(750);ok(aborted&&await matches('git'),'late gi response cannot overwrite git; prior request cancelled');
  } finally {window.fetch=originalFetch;}
  change('');await wait(()=>dict.q==='');await wait(()=>matches(''));
  const categoryButton=[...document.querySelectorAll('.tabs button')].find(b=>b.textContent.startsWith('개발'))||document.querySelectorAll('.tabs button')[2];
  categoryButton.click();await wait(()=>!busy);const category=dict.category;
  change('git');await wait(()=>dict.q==='git');await pause(250);
  ok(dict.category===category,'category preserved through live search');
  change('');await wait(()=>dict.q==='');await pause(250);
  ok(dict.category===category,'clear preserves category');
  document.querySelector('.tabs button').click();await wait(()=>!busy);
  input.dispatchEvent(new CompositionEvent('compositionstart'));change('git');await pause(250);
  ok(dict.q==='','dictionary does not search intermediate IME text');
  input.dispatchEvent(new CompositionEvent('compositionend'));await wait(()=>dict.q==='git');await wait(()=>matches('git'));
  ok(true,'dictionary searches committed composition');
  const before=await (await fetch('/api/stats')).json(), opener=document.querySelector('.dict-item button');
  opener.click();await wait(()=>document.querySelector('dialog .tutor-q')&&!busy);
  const modal=document.querySelector('dialog'), mq=modal.querySelector('.tutor-q');
  ok(modal.open&&modal.querySelector('.theory-card')&&!modal.querySelector('.theory-actions'),'modal remains shared read-only theory card');
  mq.value='Dictionary deliberate question';key(mq);key(mq);await wait(()=>!busy&&!mq.disabled);
  ok(await calls()===start+3,'dictionary renderer Enter sends once');
  modal.querySelector('.modal-close').click();ok(document.activeElement===opener,'modal closes and restores focus');
  const after=await (await fetch('/api/stats')).json();
  ok(before.daily_theory_done===after.daily_theory_done,'dictionary leaves daily progress unchanged');
  ok(await calls()===start+3,'all dictionary search requests are local only');
  return {checks:log, mockResponses:await calls()};
}
