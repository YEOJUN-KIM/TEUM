(async()=>{
  if(location.port!=='8802')throw Error('Synthetic fixture only');
  const checks=[],ok=(v,m)=>{if(!v)throw Error(m);checks.push(m);};
  const wait=async()=>{for(let i=0;i<200;i++){if(!busy)return;await new Promise(r=>setTimeout(r,25));}throw Error('UI busy');};
  await wait();
  document.querySelector('nav [data-view=problems]').click();await wait();
  ok(document.querySelectorAll('.option').length===4,'Problems immediately shows one question');
  ok(!document.querySelector('.problem-choices'),'No initial chooser');
  ok(![...document.querySelectorAll('#content button')].some(b=>b.textContent.includes('추가 연습')),'No extra before required completion');
  ok(document.querySelector('.problem-progress').querySelectorAll('.stat strong')[1].textContent.startsWith('8'),'Initial count 8');
  const first=current.id;
  await run(()=>switchView('study'));ok(!document.querySelector('.option'),'Today remains theory only');
  await run(()=>switchView('problems'));ok(current.id===first,'Tab return resumes exact attempt');
  sessionStorage.setItem('unifiedFirst',first);
  const order=[];
  while(document.querySelector('.option')){
    order.push({kind:current._kind,concept:current.concept_id});
    document.querySelector('.option').click();await wait();
    ok(current.level<=3,'MCQ cannot level 4');
    ok(!!document.querySelector('.problem-progress'),'Progress refreshed after answer');
    const next=[...document.querySelectorAll('#content button')].find(b=>b.textContent.startsWith('다음'));
    ok(!!next,'Next answer action exists');next.click();await wait();
  }
  ok(JSON.stringify(order.map(x=>x.kind))===JSON.stringify(['new','new','new','new','new','overdue','overdue','today']),'New then oldest overdue then today order');
  ok(new Set(order.map(x=>x.concept)).size===8,'No concept duplicates');
  ok(view==='problems','Completion stays in Problems');
  ok(document.querySelector('#content h2').textContent==='필수 문제 완료','Required completion screen');
  ok(document.querySelector('.problem-progress').querySelectorAll('.stat strong')[1].textContent.startsWith('0'),'Final count zero');
  const extra=[...document.querySelectorAll('#content button')].find(b=>b.textContent.includes('추가 연습'));
  ok(!!extra,'Optional extra only after finish');extra.click();await wait();
  ok(!!document.querySelector('.card.extra'),'Optional extra opens on request');
  const stats=await api('stats');ok(stats.app_ai_calls===0,'Zero AI inference');
  return {checks,order,stats:{remaining:stats.problems.remaining,graded:stats.graded,ai:stats.app_ai_calls}};
})()
