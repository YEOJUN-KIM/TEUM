(async()=>{
  if(!['8803','8804'].includes(location.port))throw Error('Synthetic fixture only');
  const checks=[],ok=(v,m)=>{if(!v)throw Error(m);checks.push(m);};
  const wait=async()=>{for(let i=0;i<200;i++){if(!busy)return;await new Promise(r=>setTimeout(r,25));}throw Error('UI busy');};
  await wait();await run(()=>switchView('settings'));
  ok(document.querySelectorAll('#content form input').length===3,'Only new count, unlimited checkbox and optional cap');
  const n=document.querySelector('#daily-new');n.value='0';
  document.querySelector('#review-unlimited').click();document.querySelector('#daily-review').value='1';
  document.querySelector('#content form').requestSubmit();await wait();
  ok((await api('settings')).daily_new_limit===0,'Saved zero new count');
  ok((await api('settings')).daily_review_limit===1,'Saved review cap');
  await run(()=>switchView('settings'));
  ok(document.querySelector('#daily-new').value==='0','Persisted after tab return');
  const reset=[...document.querySelectorAll('#content button')].find(b=>b.textContent.includes('기본값'));reset.click();await wait();
  ok((await api('settings')).daily_new_limit===5&&(await api('settings')).daily_review_limit===null,'Reset defaults');
  await run(()=>switchView('problems'));
  ok(current.status==='open','Unified Problems opens question directly');
  const first=current.id,order=[];
  await run(()=>switchView('settings'));await run(()=>switchView('problems'));
  ok(current.id===first,'Settings preserves open attempt and batch');
  for(let i=0;i<20&&document.querySelector('.option');i++){
    const a=await fetch('/__fixture/answer/'+current.id).then(r=>r.json());
    order.push(current._kind);
    document.querySelectorAll('.option')[(a.correct+1)%4].click();await wait();
    ok(current.level===1,'Incorrect MC maps to Again');
    ok(document.querySelector('.feedback').textContent.includes('한국 시간'),'Actual due displayed in Korean local time');
    [...document.querySelectorAll('#content button')].find(b=>b.textContent.startsWith('다음')).click();await wait();
  }
  ok(document.querySelector('#content h2').textContent==='다음 학습·재학습 대기','Short steps wait rather than false completion');
  ok(!!document.querySelector('.next-due'),'Waiting shows next exact due time');
  ok(![...document.querySelectorAll('#content button')].some(b=>b.textContent.includes('추가 연습')),'No extra invitation while relearning waits');
  await fetch('/__fixture/advance',{method:'POST'});
  [...document.querySelectorAll('#content button')].find(b=>b.textContent==='다시 확인').click();await wait();
  ok(current._kind==='relearning'&&current.id!==first,'New relearning attempt after actual delay');
  const stats=await api('stats');ok(stats.app_ai_calls===0,'No inference');
  return {checks,order,port:location.port};
})()
