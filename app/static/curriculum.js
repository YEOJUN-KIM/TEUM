async function curriculumView(){
  const j=await api('curriculum'), box=el('div',undefined,'curriculum');
  const top=el('div',undefined,'card');
  top.append(el('h2','커리큘럼 관리'),el('p',`학습 가능한 새 개념 ${j.eligible_unseen}개 · 보충 기준 ${j.settings.threshold}개${j.shortage?' · 보충 권장':''}`,'note'));
  top.append(el('p','생성은 아래 동의 후 버튼을 누를 때만 1회 실행됩니다. AI 초안은 검토·승인 전 학습에 사용되지 않습니다.','note'));
  const fields={}; const form=el('div',undefined,'refill-settings');
  for(const [key,label,min,max] of [['threshold','보충 기준',1,100],['batch','한 번에 생성할 개념',1,20],['max_calls_per_day','하루 최대 요청',1,10],['max_output_tokens','요청당 최대 출력 토큰',1000,24000]]){
    const lb=el('label',label),input=el('input');input.type='number';input.min=min;input.max=max;input.value=j.settings[key];input.setAttribute('aria-label',label);fields[key]=input;lb.append(input);form.append(lb);
  }
  const auto=el('input');auto.type='checkbox';auto.checked=j.settings.auto_enabled;
  const autoLabel=el('label','향후 자동 보충에 동의 (실행기 없음 · 현재 자동 요청 0회)');autoLabel.prepend(auto);form.append(autoLabel);
  form.append(button('보충 설정 저장',async()=>{const values={auto_enabled:auto.checked};for(const k in fields)values[k]=Number(fields[k].value);await api('curriculum/settings',values);await curriculumView();notice('보충 설정을 저장했습니다.');},'secondary'));
  top.append(form);box.append(top);
  const cats=el('div',undefined,'card');cats.append(el('h3','분야별 재고와 우선순위'));
  const table=el('table',undefined,'bk-table'),head=el('tr');
  for(const h of ['분야','전체','배움','미학습','학습 가능','우선순위'])head.append(el('th',h));table.append(head);
  function priority(target,value){const wrap=el('div',undefined,'actions'),input=el('input');input.type='number';input.min=0;input.max=100;input.value=value;input.setAttribute('aria-label',target+' 우선순위');wrap.append(input,button('저장',async()=>{await api('curriculum/priority',{target,priority:Number(input.value)});await curriculumView();},'secondary'));return wrap;}
  for(const c of j.categories){const r=el('tr');for(const v of [c.title,c.total,c.learned,c.unseen,c.eligible])r.append(el('td',String(v)));const td=el('td');td.append(priority(c.id,c.priority));r.append(td);table.append(r);}cats.append(table);
  const detail=el('details');detail.append(el('summary','개념별 준비도·선수 개념·우선순위'));
  for(const c of j.concepts){const row=el('div',undefined,'row');row.append(el('strong',c.title),el('p',`${c.category} · 준비도 ${c.readiness}/4 · 난이도 ${c.difficulty} · ${c.learned?'배움':c.eligible?'학습 가능':'대기'} · ${c.review_status}`,'note'),el('p','선수 개념: '+(c.prerequisites.join(', ')||'없음'),'muted'),priority(c.id,c.priority));if(c.review_status==='pending')row.append(button('개별 검토',()=>seedConceptReview(c.id),'secondary'));detail.append(row);}cats.append(detail);box.append(cats);
  const gen=el('div',undefined,'card'),category=el('select');category.setAttribute('aria-label','생성 분야');for(const c of j.categories)category.append(new Option(c.title,c.id));
  const consent=el('input');consent.type='checkbox';const lb=el('label','선택한 분야의 초안 생성 1회에 ChatGPT 플랜을 사용하는 데 동의합니다.');lb.prepend(consent);
  gen.append(el('h3','수동 보충'),category,lb,button('초안 생성 요청',async()=>{if(!consent.checked)throw Error('생성 요청 동의를 체크해 주세요.');const p=await api('curriculum/generate',{request_id:'gen-'+crypto.randomUUID().replaceAll('-',''),category:category.value,confirm:true});await curriculumPreview(p);},'primary'));
  const file=el('input');file.type='file';file.accept='.json';file.setAttribute('aria-label','커리큘럼 seed JSON');
  gen.append(el('p','저장소 seed JSON도 미리보기 후 검토·승인합니다. 100개 seed의 기존 개념은 그대로 두고 새 개념만 제안합니다.','note'),file,button('Seed 미리보기',async()=>{const f=file.files[0];if(!f)throw Error('Seed JSON을 선택해 주세요.');if(f.size>2000000)throw Error('최대 2MB입니다.');const r=await fetch('/api/curriculum/seed-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:await f.text()}),p=await r.json();if(!r.ok)throw Error(typeof p.detail==='string'?p.detail:'Seed JSON을 확인해 주세요.');await curriculumPreview(p);},'secondary'));box.append(gen);
  const proposals=el('div',undefined,'card');proposals.append(el('h3','최근 제안'));
  if(!j.proposals.length)proposals.append(el('p','아직 제안이 없습니다.','note'));
  for(const p of j.proposals){const row=el('div',undefined,'row');row.append(el('p',`${date(p.created)} · ${p.status} · ${p.id}`,'note'),button('미리보기',async()=>curriculumPreview(await api('curriculum/proposal/'+p.id)),'secondary'));if(p.error)row.append(el('p',p.error,'note'));proposals.append(row);}box.append(proposals);content.replaceChildren(box);
}

async function curriculumPreview(p){
  const box=el('div',undefined,'card curriculum');box.append(el('h2','제안 검토 · '+p.label),el('p','출처 링크는 후보입니다. 아래 증거는 검토자가 직접 확인한 내용을 기록하며 앱은 실제 확인 여부를 인증하지 않습니다.','note'),button('관리로 돌아가기',curriculumView,'secondary'));
  if(!p.package){box.append(el('p','가져온 내용이 없습니다. '+(p.error||p.status),'note'));content.replaceChildren(box);return;}
  box.append(el('p',`개념 ${p.package.concepts.length}개 · 문제 ${p.package.questions.length}개 · 중복 후보 ${p.flags.length}건`,'note'));
  const flags=el('details');flags.append(el('summary','중복 후보 확인'));for(const f of p.flags)flags.append(el('p',`${f.concept_id||f.question_id} ↔ ${f.other_id} · ${f.kind} (${f.score})`,'note'));box.append(flags);
  const evidence={},facts={};
  for(const c of p.package.concepts){const d=el('details');d.append(el('summary',`${c.lesson.title} · ${c.id} · 난이도 ${c.difficulty}`),el('p','선수 개념: '+(c.prerequisites.join(', ')||'없음'),'note'));
    for(const [k,v] of Object.entries(c.theory))d.append(el('h4',k),el('p',v));
    d.append(el('p','별칭: '+[...c.meta.aliases,...c.meta.abbr].join(', '),'note'));
    for(const q of p.package.questions.filter(q=>q.concept_id===c.id)){d.append(el('h4',q.kind+' · '+q.id),el('p',q.prompt));if(q.options)d.append(el('p',q.options.map((v,i)=>`${i+1}. ${v}`).join(' / ')),el('p',`정답 ${q.correct+1} · ${q.explanation}`));d.append(el('p','채점 기준: '+q.rubric,'note'));}box.append(d);
    for(const row of [c,...p.package.questions.filter(q=>q.concept_id===c.id)]){const lb=el('label',row.id+' 사실 검토 근거'),input=el('textarea');input.placeholder='설명 또는 정답·오답·채점 기준을 검토한 구체적 근거 (30자 이상)';input.maxLength=4000;lb.append(input);box.append(lb);facts[row.id]=input;}
    for(const s of c.sources){if(!s.url||evidence[s.url])continue;const lb=el('label',s.title+' · 원문 접근 검토 (선택 사항)'),input=el('textarea');input.placeholder='직접 원문을 확인한 경우에만 위치와 비교 결과를 기록하세요.';input.maxLength=2000;input.setAttribute('aria-label',s.url+' 검토 증거');lb.append(input);box.append(lb);evidence[s.url]=input;}
  }
  const raw=el('details'),pre=el('pre',JSON.stringify(p.package,null,2));raw.append(el('summary','전체 JSON과 출처 메타데이터'),pre);box.append(raw);
  if(p.status==='pending' && p.provenance.origin==='repository_seed')box.append(el('p','저장소 seed는 일괄 승인할 수 없습니다. 대기 콘텐츠를 설치한 뒤 관리 화면의 개별 검토를 이용하세요.','note'));
  if(p.status==='pending' && p.provenance.origin!=='repository_seed'){
    const reviewer=el('input');reviewer.placeholder='검토자 이름';reviewer.maxLength=100;reviewer.setAttribute('aria-label','검토자 이름');
    const ack=el('input');ack.type='checkbox';const lb=el('label','모든 설명·정답·채점 기준·선수 관계와 출처, 중복 후보를 검토했습니다.');lb.prepend(ack);
    box.append(reviewer,lb,button('검토 완료 · 승인 후 가져오기',async()=>{if(!ack.checked)throw Error('검토 완료를 체크해 주세요.');const source_evidence={},factual_evidence={};for(const url in evidence)if(evidence[url].value.trim())source_evidence[url]=evidence[url].value;for(const id in facts)factual_evidence[id]=facts[id].value;await api('curriculum/approve',{request_id:p.id,sha256:p.sha256,reviewer:reviewer.value,source_evidence,factual_evidence,acknowledge_flags:ack.checked,confirm:true});await curriculumView();await stats();notice('검토한 새 개념을 가져왔습니다.');}));
  }
  content.replaceChildren(box);
}

async function seedConceptReview(conceptId){
  const p=await api('curriculum/seed-review/'+encodeURIComponent(conceptId));
  const box=el('div',undefined,'card curriculum');
  box.append(el('h2',p.concept.lesson.title+' · 개별 검토'),
    el('p','설명, 선수 관계, 정답과 채점 기준을 검토하세요. 직접 작성한 내용은 사실 검토로 승인할 수 있습니다. 원문 접근 확인은 별도이며 선택 사항입니다. 외부 자료 재사용에는 이용 허락 확인이 필요합니다.','note'),
    button('관리로 돌아가기',curriculumView,'secondary'));
  const raw=el('details');raw.open=true;
  raw.append(el('summary','검토할 개념과 문제 전체'),el('pre',JSON.stringify(p,null,2)));box.append(raw);
  function field(label,placeholder){const lb=el('label',label),input=el('textarea');input.placeholder=placeholder;input.maxLength=4000;input.setAttribute('aria-label',label);lb.append(input);box.append(lb);return input;}
  const reviewer=el('input');reviewer.placeholder='검토자 이름';reviewer.maxLength=100;reviewer.setAttribute('aria-label','검토자 이름');box.append(reviewer);
  const conceptEvidence=field('개념 검토 근거','설명, 예시, 주의점과 선수 관계의 검토 결과를 구체적으로 적으세요. (30자 이상)');
  const sources={};
  for(const s of p.concept.sources){
    if(!s.url)continue;
    if(sources[s.url])continue;
    const link=el('a',s.title+' · 원문 열기');link.href=s.url;link.target='_blank';link.rel='noopener noreferrer';box.append(link);
    const evidence=field(s.url+' 검토 근거','원문 위치와 설명의 일치 여부, 한계를 기록하세요. URL을 아는 것만으로 확인했다고 표시하지 마세요.');
    const checkedAt=el('input');checkedAt.placeholder='확인 시각: 2026-12-03T15:00:00+09:00';checkedAt.setAttribute('aria-label',s.url+' 확인 시각');box.append(checkedAt);
    const checked=el('input');checked.type='checkbox';const label=el('label','이 원문을 직접 확인했습니다.');label.prepend(checked);box.append(label);
    sources[s.url]={evidence,checkedAt,checked};
  }
  const questions={};for(const q of p.questions)questions[q.id]=field(q.kind+' · '+q.id+' 검토 근거','이 문제의 질문, 정답, 오답과 채점 기준을 확인한 결과를 기록하세요. (30자 이상)');
  const confirm=el('input');confirm.type='checkbox';const label=el('label','이 개념 하나의 검토를 마쳤으며 학습에 사용하도록 승인합니다.');label.prepend(confirm);box.append(label);
  box.append(button('이 개념 승인 및 활성화',async()=>{
    if(!confirm.checked)throw Error('개별 개념 승인 의사를 확인해 주세요.');
    const source_reviews={},question_reviews={};
    for(const [url,s] of Object.entries(sources)){
      if(s.checked.checked)source_reviews[url]={status:'checked',checked_at:s.checkedAt.value,evidence:s.evidence.value};
    }
    for(const [id,input] of Object.entries(questions))question_reviews[id]=input.value;
    await api('curriculum/seed-review/'+encodeURIComponent(conceptId)+'/activate',{
      sha256:p.sha256,reviewer:reviewer.value,concept_evidence:conceptEvidence.value,
      source_reviews,question_reviews,confirm:true});
    await curriculumView();await stats();notice('검토한 개념 하나를 활성화했습니다.');
  }));
  content.replaceChildren(box);
}
