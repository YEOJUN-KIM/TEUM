// Execute in Orca eval against e2e_server.py only. Append runUx('initial'|'theory'|'quiz'|'dictionary').
async function runUx(phase) {
  const log=[];
  const ok=(v,m)=>{if(!v)throw Error(m);log.push(m);};
  const wait=async(fn)=>{for(let i=0;i<150;i++){if(await fn())return;await new Promise(r=>setTimeout(r,30));}throw Error('timeout: '+fn);};
  const click=async(selector,text)=>{const b=[...document.querySelectorAll(selector)].find(b=>!text||b.textContent.includes(text));if(!b)throw Error('missing '+selector+' '+text);b.click();await wait(()=>!busy);};
  const data=async(path)=>await (await fetch('/api/'+path)).json();
  const clean=()=>{ok(!document.querySelector('.option'),'Today has no quiz options');ok(!document.querySelector('#answer'),'Today has no written question');};
  await wait(()=>!busy&&document.querySelector('#content').children.length);
  if(phase==='initial'){
    clean();ok(document.querySelectorAll('.theory-card').length===1,'one shared theory card');
    ok([...document.querySelectorAll('nav button')].map(b=>b.dataset.view).join(',')==='study,problems,dictionary,notes,history,backup,settings','menu order');
    ok(document.querySelector('.theory-en').textContent.length>0,'English title');
    ok(document.querySelector('.key-terms').children.length>0,'key term chips');
    const s=await data('stats');ok(s.daily_theory_done===0&&s.daily_theory_total===5,'daily 0/5 separate from catalog');
    const h=await data('history');sessionStorage.setItem('uxBefore',JSON.stringify(h));
    await click('.theory-actions button','아직 모르겠어');
    ok(!!document.querySelector('.easy'),'easy explanation revealed');
    ok((await data('history')).length===h.length,'theory creates no attempts');
  }
  if(phase==='theory'){
    clean();ok(!!document.querySelector('.easy'),'easy explanation resumes after reload');
    await click('nav button[data-view=problems]');
    ok(document.querySelector('.problem-choices .primary').disabled,'today questions disabled before theory complete');
    await click('.problem-choices button','예정된 복습');
    ok(!document.querySelector('.option'),'zero due excludes seeded unlearned cards');
    await click('nav button[data-view=study]');
    for(let i=0;i<5;i++){await click('.theory-actions button','이해했어');clean();}
    ok(document.querySelector('.badge').textContent==='THEORY COMPLETE','fifth theory leaves completion CTA');
    const s=await data('stats');ok(s.daily_theory_done===5,'daily 5/5');
    ok(JSON.stringify(await data('history'))===sessionStorage.getItem('uxBefore'),'all historical attempts unchanged through theory');
    ok((await (await fetch('/__mock/stats')).json()).responses===0,'no inference during theory');
  }
  if(phase==='quiz'){
    clean();ok(document.querySelector('.badge').textContent==='THEORY COMPLETE','completion survives reload');
    await click('#content button','문제 풀기로 이동');
    ok(view==='problems'&&!document.querySelector('.option'),'CTA navigates to separate choices');
    await click('.problem-choices button','오늘 배운 이론');
    for(let i=0;i<5;i++){
      ok(document.querySelectorAll('.option').length===4,'one question '+(i+1));
      if(i===1){
        const id=current.id;await click('nav button[data-view=study]');clean();
        await click('nav button[data-view=problems]');await click('.problem-choices button','오늘 배운 이론');
        ok(current.id===id,'batch question resumes after Today detour');
      }
      await click('.option');await click('#content button','다음 문제');
    }
    ok(!document.querySelector('.option'),'batch quiz completes after five questions');
    await click('nav button[data-view=study]');clean();
    ok((await data('stats')).daily_theory_done===5,'quiz never advances theory beyond five');
  }
  if(phase==='quiz_start'){
    clean();await click('#content button','문제 풀기로 이동');
    await click('.problem-choices button','오늘 배운 이론');
    await click('.option');await click('#content button','다음 문제');
    sessionStorage.setItem('uxResume',current.id);
    ok(document.querySelectorAll('.option').length===4,'second question ready for reload');
  }
  if(phase==='quiz_resume'){
    clean();await click('#content button','문제 풀기로 이동');
    await click('.problem-choices button','오늘 배운 이론');
    ok(current.id===sessionStorage.getItem('uxResume'),'same question resumes after full reload through Today');
    for(let i=0;i<4;i++){ok(document.querySelectorAll('.option').length===4,'one resumed question '+(i+2));await click('.option');await click('#content button','다음 문제');}
    ok(!document.querySelector('.option'),'resumed batch completes');
    await click('nav button[data-view=study]');clean();
  }
  if(phase==='dictionary'){
    const before=await data('stats'),history=await data('history');
    const callsBefore=(await (await fetch('/__mock/stats')).json()).responses;
    await click('nav button[data-view=dictionary]');
    ok(document.querySelectorAll('.dict-item .feedback').length===0,'dictionary has no expanded detail blocks');
    ok(document.querySelectorAll('.dict-item .theory-card').length===0,'list stays compact');
    const opener=document.querySelector('.dict-item button');opener.click();await wait(()=>document.querySelector('dialog[open]'));
    const dialog=document.querySelector('dialog');
    ok(dialog.querySelectorAll('.theory-card').length===1,'modal reuses same theory renderer');
    ok(!dialog.querySelector('.theory-actions')&&!dialog.querySelector('.option'),'dictionary has no daily advance or quiz');
    ok(dialog.contains(document.activeElement),'focus enters modal');
    await wait(()=>dialog.querySelector('.tutor'));
    const q=dialog.querySelector('.tutor-q');
    for(let i=0;i<2;i++){
      q.value=i?'더 짧게 설명해 주세요':'실무에서 언제 쓰나요?';
      await click('dialog .tutor button','보내기');
      ok(dialog.querySelector('.tutor-out').textContent.includes('대화 '+(i+1)+'/8'),'contextual AI followup '+(i+1));
    }
    await click('dialog .tutor-out button','내 노트에 저장');
    ok(dialog.querySelector('.saved-note').textContent.includes('더 짧게'),'saved note visible in shared card');
    await click('dialog .modal-close');await wait(()=>document.activeElement===opener);ok(true,'focus restored to opener');
    const after=await data('stats');
    ok(before.daily_theory_done===after.daily_theory_done,'dictionary leaves daily progress unchanged');
    ok(JSON.stringify(history)===JSON.stringify(await data('history')),'dictionary leaves all attempts unchanged');
    ok((await (await fetch('/__mock/stats')).json()).responses===callsBefore+2,'only two explicit mocked AI calls');
    document.querySelector('#dict-q').value='CORS';await click('.dict-search button','검색');
    ok(document.querySelectorAll('.dict-item').length===1&&document.querySelector('.dict-item h3').textContent.includes('CORS'),'dictionary search preserved');
  }
  return {phase,checks:log,notice:document.querySelector('#notice').textContent};
}
