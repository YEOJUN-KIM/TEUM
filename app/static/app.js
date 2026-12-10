const $ = s => document.querySelector(s);
const el = (tag, text, cls) => { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; return n; };
let pendingAuth=null, xs=null, view='study', current=null, practice=false, busy=false, timer=null;
const content=$('#content');
function notice(t=''){$('#notice').textContent=t;}
async function api(path,data){const r=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const j=await r.json();if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'요청 내용을 확인해 주세요.');return j;}
function button(text,fn,cls='primary'){const b=el('button',text,cls);b.addEventListener('click',()=>run(fn));return b;}
async function run(fn){if(busy)return;busy=true;notice();try{await fn();}catch(e){notice(e.message);}finally{busy=false;}}
function date(s){return s?new Date(s).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'';}
function statCard(label,value,unit,aria){const d=el('div',undefined,'stat'),n=el('strong',String(value));if(unit)n.append(el('em',unit));d.append(el('small',label),n);if(aria){d.setAttribute('role','group');d.setAttribute('aria-label',aria);d.title=aria;}return d;}
function renderStats(s){
  const box=$('#stats');
  if(view!=='study'||!deckPicked){box.hidden=true;box.replaceChildren();return;}
  // stale-backend fallback: an older server omits theory_remaining; derive it from today's batch instead of showing 0
  const n=Number.isFinite(s.theory_remaining)?s.theory_remaining:Math.max((s.daily_theory_total||0)-(s.daily_theory_done||0),0);
  const cards=[statCard('새 이론',n,'개',`새 이론 ${n}개 남음`)];
  if(s.pending>0){const b=el('button',`평가 대기 ${s.pending}개 · 평가 열기`,'secondary stat-pending');b.type='button';b.addEventListener('click',()=>run(()=>switchView('settings')));cards.push(b);}
  box.hidden=false;box.replaceChildren(...cards);
}
async function stats(){let s;try{s=await api('stats'+(typeof studyDeck==='string'&&studyDeck?'?deck='+encodeURIComponent(studyDeck):''));}catch(e){if(!studyDeck)throw e;studyDeck=null;try{localStorage.removeItem('study.deck');}catch{}s=await api('stats');}problemProgress(s.problems);document.querySelector('.local p').textContent='개념 '+s.concepts+'개';renderStats(s);return s;}
async function switchView(v){if(v==='bridge')v='settings';/* legacy GPT 평가 route */clearInterval(timer);timer=null;if(v==='study')deckPicked=false;view=v;document.querySelector('main').dataset.view=v;notice();if(v!=='study'){$('#stats').hidden=true;$('#stats').replaceChildren();const dk=$('#decks');if(dk){dk.hidden=true;dk.replaceChildren();}}document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.view===v));const headings={settings:'설정',problems:'문제 풀기',study:'오늘의 학습',notes:'내 노트',history:'학습 현황',dictionary:'지식 사전',backup:'백업'};$('#heading').textContent=headings[v];$('#subtitle').textContent='';if(v==='study')await study();await stats();if(v==='problems')await problems();if(v==='notes')await notesView();if(v==='history')await history();if(v==='dictionary')await dictionary();if(v==='backup')await backupView();if(v==='settings')await settingsView();}
function renderTheory(t){content.replaceChildren(theoryCard(t));}
function renderQuestion(){if(view!=='problems')return;content.replaceChildren();if(current.done){const d=el('div',undefined,'card empty');d.append(el('h2','문제 풀이를 마쳤어요.'),el('p',current.message,'note'),button('필수 문제 확인',problems));content.append(d);return;}const a0=current;if(a0.origin==='extra')xs=a0.extra_session;const a=current,d=el('article',undefined,'card'),top=el('div',undefined,'card-top');top.append(el('span',a.category+' / '+a.title,'tag'),el('span',(a.origin==='extra'?'추가 학습':practice?'자유 연습':a._batch?`${a._batch.day} 학습 묶음 · 첫 문제 ${a._batch.pos}/${a._batch.total}`:a._kind==='relearning'?'학습·재학습':a._kind==='overdue'?'기한 지난 복습':'오늘 복습')+' · '+({mcq:'객관식',written:'주관식',application:'응용 문제'}[a.kind]),'muted'));d.append(top,el('h2',a.question));if(a.kind==='mcq'){const options=el('div',undefined,'options');a.options.forEach((text,i)=>{const b=button('',async()=>{const start=performance.now();current={...await api('answer',{attempt_id:a.id,answer:i}),_batch:a._batch,_kind:a._kind};renderQuestion();await stats();},'option'+(a.status==='graded'?(i===a.correct_index?' correct':String(i)===a.answer?' wrong':''):''));b.append(el('b',String(i+1)),el('span',text));b.disabled=a.status!=='open';options.append(b);});d.append(options);}else{const input=el('textarea');input.id='answer';input.placeholder='답변 입력';input.maxLength=4000;input.setAttribute('aria-label','주관식 답변');input.value=a.answer||'';input.disabled=a.status!=='open';d.append(input);if(a.status==='open')d.append(button('평가 요청 준비',async()=>{current={...await api('answer',{attempt_id:a.id,answer:input.value}),_batch:a._batch,_kind:a._kind};renderQuestion();await stats();}));}
if(a.status==='graded'){const f=el('div',undefined,'feedback');if(a.kind==='mcq')f.append(el('strong',String(a.correct_index)===String(a.answer)?'정답이에요':'오답이에요'));f.append(el('p',a.feedback),el('p',a.note,'note'));if(a.due)f.append(el('small','다음 복습 · '+reviewDate(a.due)+' (한국 시간)'));d.append(f);if(a.source!=='local_mcq')d.append(el('p','가져온 평가 · 모델 출처 미확인','muted'));d.append(a.origin==='extra'&&xs?button('다음 추가 문제 →',extraNext):button(a._batch?'다음 문제 →':'다음 →',study));}
if(a.status==='pending'){d.append(el('div','답변을 저장했습니다. 설정 탭의 ChatGPT 평가에서 평가를 받을 수 있어요.','feedback'),button('설정에서 평가 열기',()=>switchView('settings')));timer=setInterval(async()=>{try{const updated=await api('attempt/'+a.id);if(updated.status==='graded'){clearInterval(timer);timer=null;current={...updated,_batch:a._batch,_kind:a._kind};renderQuestion();await stats();}}catch{}},2500);}
if(a.status==='open'&&a.kind==='mcq')d.append(el('p','객관식 정답만으로는 ‘완전히 앎’으로 평가하지 않습니다.','muted'));content.append(d);}
async function extraNext(){const r=await api('extra/next',{session_id:xs});await stats();if(r.done){current={done:true,message:r.message};renderQuestion();return;}current=r.attempt;renderQuestion();}
async function extraPanel(){const x=await api('extra'),d=el('div',undefined,'card extra');d.append(el('h3','추가 학습 (선택)'),el('p','기본 학습과 별도로 집계됩니다. 같은 문제는 하루에 다시 나오지 않습니다.','note'));
const labels={review:'복습',applied:'응용 학습',new:'새 개념'},mode=el('select'),quota=el('select');mode.setAttribute('aria-label','추가 학습 유형');quota.setAttribute('aria-label','추가 학습 개수');
for(const m of x.modes){const o=el('option',`${labels[m]} (가능 ${x.available[m]})`);o.value=m;mode.append(o);}
for(const q of x.quotas){const o=el('option',q+'개');o.value=String(q);quota.append(o);}
const row=el('div',undefined,'actions');row.append(mode,quota,button('추가 학습 시작',async()=>{const r=await api('extra/start',{quota:Number(quota.value),mode:mode.value});if(r.done||!r.session){current={done:true,message:r.message};renderQuestion();return;}xs=r.session.id;await extraNext();},'primary'));if(x.session&&x.session.served>x.session.graded)row.append(button('이전 추가 연습 이어 풀기',async()=>{xs=x.session.id;await extraNext();},'secondary'));d.append(row);return d;}
let histTab='all';
async function history(){
  let d,st=null;try{[d,st]=await Promise.all([api('dashboard'),api('stats').catch(()=>null)]);}catch(e){content.replaceChildren(el('p','학습 현황을 불러오지 못했어요. '+e.message,'card empty'));return;}
  const wrap=el('div',undefined,'dash'),pct=(n,t)=>t?Math.round(n/t*100):0;
  const tabs=el('div',undefined,'dash-tabs');tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','학습 현황 보기');
  for(const [id,title] of [['all','전체'],['decks','덱별 현황']]){const b=el('button',title,'dash-tab'+(histTab===id?' active':''));b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(histTab===id));b.dataset.tab=id;b.addEventListener('click',()=>run(async()=>{histTab=id;await history();}));tabs.append(b);}
  wrap.append(tabs);
  if(histTab==='decks'){
    const dc=el('section',undefined,'card dash-card dash-decks');dc.append(el('h2','덱별 현황'));
    const g=el('div',undefined,'dash-deckgrid');
    for(const x of d.decks||[]){const c=el('div',undefined,'dash-deckcard');c.dataset.deck=x.id;c.append(el('h3',x.title),bar(x.seen,x.total),el('p',`진행률 ${pct(x.seen,x.total)}%`,'dash-pct'));
      const dl=el('dl',undefined,'dash-dl');for(const [k,v] of [['학습한 개념',`${x.seen}개`],['평가한 개념',`${x.evaluated}개`],['남은 개념',`${Math.max(x.total-x.seen,0)}개`],['전체 개념',`${x.total}개`]]){const r=el('div');r.append(el('dt',k),el('dd',v));dl.append(r);}
      c.append(dl);g.append(c);}
    if(!(d.decks||[]).length)dc.append(el('p','덱 정보가 없어요.','note'));
    dc.append(g);wrap.append(dc);content.replaceChildren(wrap);return;
  }
  const tile=(label,value,sub)=>{const t=el('div',undefined,'dash-tile');t.append(el('span',label,'dash-label'),el('strong',String(value)),el('small',sub||'','muted'));return t;};
  let today=null;if(st){const r=st.problems;today=el('section',undefined,'card dash-card dash-today');today.append(el('h2','오늘 현황'));const tt=el('div',undefined,'dash-tiles dash-seven');tt.append(tile('오늘 이론',`${st.daily_theory_done_all} / ${st.daily_theory_total_all}`),tile('남은 새 개념',st.remaining_catalog+'개'),tile('남은 필수',r.remaining+'개','복습 포함'),tile('기한 지난 복습',r.overdue+'개'),tile('오늘 복습',r.today+'개'),tile('오늘 푼 문제',(st.base.today_graded+st.extra.today_graded)+'개'),tile('평가 대기',st.pending+'개'));today.append(tt);}
  const sum=el('section',undefined,'card dash-card dash-summary');sum.append(el('h2','전체 현황'));
  const tiles=el('div',undefined,'dash-tiles dash-quad');
  tiles.append(tile('전체 개념',d.total),tile('이론 학습함',d.seen,d.total?pct(d.seen,d.total)+'%':''),tile('아직 안 배움',d.unlearned),tile('이론 모르겠음',d.theory_not_understood,'이론에서 ‘아직 모르겠어’ 선택'));
  sum.append(tiles);
  if(!d.total)sum.append(el('p','아직 학습할 개념이 없어요.','note'));
  else if(!d.seen)sum.append(el('p','아직 학습한 개념이 없어요.','note'));
  const lv=el('section',undefined,'card dash-card dash-understand');lv.append(el('h2','현재 이해도'),el('p','이론을 본 개념 기준 · 개념별 최근 평가만 반영','note'));
  const bars=el('div',undefined,'dash-levels');
  for(const k of ['4','3','2','1']){const x=d.levels[k],r=el('div',undefined,'dash-lv lv'+k);r.append(el('span',x.label),bar(x.count,d.seen),el('strong',x.count+'개'));bars.append(r);}
  const un=el('div',undefined,'dash-lv lv0');un.append(el('span','미평가'),bar(d.unassessed,d.seen),el('strong',d.unassessed+'개'));
  if(d.unassessed)bars.append(un);
  lv.append(bars,el('p',`평가됨 ${d.evaluated}개 · 이론만 보고 아직 평가 전 ${d.unassessed}개${d.unsubmitted_attempts?` · 풀이 중이거나 평가 대기 ${d.unsubmitted_attempts}개(아직 반영 안 됨)`:''}`,'muted'));
  if(!d.evaluated)lv.append(el('p','아직 평가된 문제가 없어요.','note'));
  const wk=el('section',undefined,'card dash-card dash-weekcard');wk.append(el('h2','최근 7일'),el('p','한국 시간 기준 · 이론은 학습 묶음 날짜, 문제는 채점일','note'));
  wk.append(weekChart(d.week,d.today));
  const dm=el('section',undefined,'card dash-card dash-domains');dm.append(el('h2','분야별 진행'));const dl=el('div',undefined,'dash-domain-list');dm.append(dl);
  if(!d.domains.length)dm.append(el('p','분야 정보가 없어요.','note'));
  for(const x of d.domains){const r=el('div',undefined,'dash-domain');r.append(el('strong',x.title),bar(x.seen,x.total),el('span',`이론 ${x.seen}/${x.total} · 평가 ${x.evaluated}개 · 적당히 앎 이상 ${x.solid}개`,'muted'));dl.append(r);}
  if(today)wrap.append(today);wrap.append(sum,lv,wk,dm);
  if(d.outside_catalog_records)wrap.append(el('p',`현재 개념 목록에 없는 기록 ${d.outside_catalog_records}개는 집계에서 제외했고, 삭제하지 않았어요.`,'muted'));
  content.replaceChildren(wrap);
}
function weekChart(week,today){
  const NS='http://www.w3.org/2000/svg',mx=Math.max(0,...week.map(w=>Math.max(w.theory,w.graded)));
  let top=4;if(mx>4){const raw=mx/4,e=10**Math.floor(Math.log10(raw)),f=raw/e;top=4*e*(f<=1?1:f<=2?2:f<=5?5:10);}
  const box=el('div',undefined,'wk-chart'),leg=el('div',undefined,'wk-legend');
  for(const [c,t] of [['th','이론 완료'],['gr','채점한 문제'],['rv','그중 복습']]){const s=el('span',undefined,'wk-key');s.append(el('i',undefined,'wk-sw '+c),t);leg.append(s);}
  const plot=el('div',undefined,'wk-plot'),axis=el('div',undefined,'wk-axis'),area=el('div',undefined,'wk-area');
  for(const v of [top,top/2,0]){const y=el('span',String(v));y.style.bottom=(v/top*100)+'%';axis.append(y);const g=el('b');g.style.bottom=(v/top*100)+'%';area.append(g);}
  const days=el('div',undefined,'wk-days');
  const tb=el('table'),sr=el('div',undefined,'sr-only');sr.append(tb);const cap=el('caption','최근 7일 (한국 시간 기준)');tb.append(cap);const hr=el('tr');for(const h of ['날짜','이론 완료','채점한 문제','그중 복습'])hr.append(el('th',h));tb.append(hr);
  for(const w of week){
    const [,m,dd]=w.day.split('-'),name=`${Number(m)}월 ${Number(dd)}일${w.day===today?' (오늘)':''}`;
    const tr=el('tr');tr.append(el('td',name),...[w.theory,w.graded,w.review].map(n=>el('td',n+'개')));tb.append(tr);
    const col=el('div',undefined,'wk-day'+(w.day===today?' today':'')),bars=el('div',undefined,'wk-bars');
    col.title=`${name}: 이론 완료 ${w.theory}개 · 채점한 문제 ${w.graded}개 (그중 복습 ${w.review}개)`;
    const mk=(cls,v)=>{const b=el('div',undefined,'wk-bar '+cls);b.style.height=(v/top*100)+'%';b.append(el('em',String(v)));return b;};
    const th=mk('th',w.theory),gr=mk('gr',w.graded);
    if(w.review){const rv=el('i',undefined,'wk-rv');rv.style.height=Math.min(100,w.review/(w.graded||w.review)*100)+'%';gr.append(rv);}
    bars.append(th,gr);col.append(bars,el('span',`${Number(m)}/${Number(dd)}`,'wk-date'),(()=>{const k=el('small',undefined,'wk-rvn');k.append(el('span','복습 ','wk-rvl'),String(w.review));return k;})());
    col.setAttribute('aria-hidden','true');days.append(col);
  }
  area.append(days);plot.append(axis,area);box.append(leg,plot,sr);return box;
}
function bar(n,t){const b=el('div',undefined,'dash-bar');b.setAttribute('role','img');b.setAttribute('aria-label',`${n}/${t}`);const i=el('i');i.style.width=(t?Math.min(100,n/t*100):0)+'%';b.append(i);return b;}
async function bridge(){const slot=document.getElementById('bridge-slot');if(!slot||view!=='settings')return;const pending=await api('pending'),d=el('section',undefined,'card pend-card'),conn=el('section',undefined,'card conn-card');const sp=await siwcPanel();conn.append(sp.box);for(const p of pending){d.append(el('h3',p.question),el('p','내 답변: '+p.answer,'note'));if(sp.st&&sp.st.connected&&sp.st.plan_scope&&sp.st.model){const ck=el('input');ck.type='checkbox';ck.id='c'+p.attempt_id;const lb=el('label','이 답변을 ChatGPT 플랜으로 지금 1회 평가하는 데 동의합니다. 버튼을 누르면 답변이 OpenAI로 전송됩니다.');lb.htmlFor=ck.id;d.append(ck,lb,button('ChatGPT로 평가',async()=>{if(!ck.checked)throw Error('먼저 동의 체크를 해 주세요.');const r=await api('siwc/grade',{attempt_id:p.attempt_id,confirm:true});await stats();await bridge();notice('평가를 저장했습니다(레벨 '+r.level+').');}));}const text=el('textarea');text.className='copy-area';text.value=p.prompt;text.readOnly=true;text.setAttribute('aria-label','평가 요청문');d.append(text,button('요청문 복사',async()=>{await navigator.clipboard.writeText(p.prompt);notice('요청문을 복사했습니다. 평가를 받은 뒤 결과를 아래에 붙여 넣으세요.');},'secondary'));const label=el('label','평가 결과 붙여넣기');const input=el('textarea');input.placeholder='{"attempt_id":"…","level":3,"feedback":"평가 근거"}';input.setAttribute('aria-label','평가 결과');input.maxLength=5000;d.append(label,input,button('평가 결과 저장',async()=>{const result=JSON.parse(input.value);if(result.attempt_id!==p.attempt_id)throw Error('이 답변의 요청 ID와 평가 결과가 다릅니다.');await api('evaluation',result);await stats();await bridge();notice('평가와 복습 일정을 저장했습니다.');}));}if(slot.isConnected&&view==='settings')slot.replaceChildren(...(pending.length?[conn,d]:[conn]));}
const TABLE_LABEL={cards:'개념 카드',attempts:'문제 기록',theory_views:'이론 열람',extra_sessions:'추가 학습 세션',settings:'학습 설정',tutor_notes:'튜터 노트',batches:'학습 묶음',batch_items:'묶음 진행 기록',usage_log:'사용량 기록',seed_reviews:'개념 검토 이력',question_import_receipts:'문제 가져오기 이력',content_revisions:'콘텐츠 변경 이력',content_imports:'콘텐츠 가져오기 이력',curriculum_priorities:'학습 우선순위',concepts:'개념',questions:'문제'};
Object.assign(TABLE_LABEL,{categories:'분야',refill_settings:'콘텐츠 생성 설정'});
async function backupView(){const info=await api('backup'),box=el('div',undefined,'bk-grid'),out=el('section',undefined,'card bk-card'),inn=el('section',undefined,'card bk-card');
out.append(el('h3','내보내기'),el('p','로그인 정보는 포함되지 않습니다.','note'));
const dl=el('a','전체 백업 내보내기 (ZIP)','primary dl');dl.href='/api/backup/export?format=zip&scope=full';dl.setAttribute('download','');const row=el('div',undefined,'actions');row.append(dl);out.append(row);
inn.append(el('h3','가져오기'),el('p','미리보기 단계에서는 아무것도 바뀌지 않습니다.','note'));
const pv=el('div',undefined,'bk-preview');
const file=el('input','','bk-file');file.type='file';file.accept='.zip,application/zip';file.setAttribute('aria-label','백업 파일 선택');
const zone=el('label',undefined,'bk-drop'),ico=el('span',undefined,'bk-ico');ico.setAttribute('aria-hidden','true');{const NS='http://www.w3.org/2000/svg',sv=document.createElementNS(NS,'svg'),pa=document.createElementNS(NS,'path');for(const [k,v] of [['viewBox','0 0 24 24'],['width','24'],['height','24'],['fill','none'],['stroke','currentColor'],['stroke-width','1.8'],['stroke-linecap','round'],['stroke-linejoin','round']])sv.setAttribute(k,v);pa.setAttribute('d','M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3');sv.append(pa);ico.append(sv);}
const dTxt=el('span',undefined,'bk-txt'),dName=el('strong','백업 파일 선택','bk-name'),dSub=el('small','ZIP 파일을 클릭하거나 끌어 놓기','bk-sub');dTxt.append(dName,dSub);zone.append(file,ico,dTxt);
const msg=el('p',undefined,'bk-msg');msg.setAttribute('role','status');
let sel=null,gen=0;
const fmt=n=>n<1024?n+'B':n<1048576?(n/1024).toFixed(1)+'KB':(n/1048576).toFixed(1)+'MB';
function check(fs){if(!fs||fs.length===0)return null;if(fs.length>1)return '파일은 한 번에 하나만 선택할 수 있어요.';const f=fs[0];if(!/\.zip$/i.test(f.name))return '전체 백업 ZIP 파일만 가져올 수 있어요.';if(f.size>info.max_upload_bytes)return '파일이 너무 큽니다(최대 20MB).';return '';}
function paint(){const has=!!sel;zone.classList.toggle('has-file',has);dName.textContent=has?sel.name:'백업 파일 선택';zone.title=has?sel.name:'';dSub.textContent=has?fmt(sel.size)+' · 클릭하여 변경':'ZIP 파일을 클릭하거나 끌어 놓기';prev.disabled=!has;clr.hidden=!has;}
function pick(fs){const err=check(fs);if(err===null)return;if(err){msg.textContent=err;return;}msg.textContent='';gen++;sel=fs[0];pv.replaceChildren();notice();paint();}
file.addEventListener('change',()=>{const fs=file.files;pick(fs);file.value='';});
file.addEventListener('cancel',()=>{gen++;pv.replaceChildren();});
for(const t of ['dragenter','dragover'])zone.addEventListener(t,e=>{e.preventDefault();e.dataTransfer.dropEffect='copy';zone.classList.add('drag');});
zone.addEventListener('dragleave',e=>{if(!zone.contains(e.relatedTarget))zone.classList.remove('drag');});
zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('drag');pick(e.dataTransfer.files);});
const prev=button('미리보기',async()=>{const f=sel;if(!f)throw Error('백업 파일을 먼저 선택해 주세요.');const g=gen;const r=await fetch('/api/backup/preview',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f}),j=await r.json();if(g!==gen)return;if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'백업 파일을 확인해 주세요.');renderBackupPreview(pv,j);},'secondary');prev.disabled=true;
const clr=button('선택 해제',async()=>{gen++;sel=null;msg.textContent='';pv.replaceChildren();paint();},'secondary');clr.hidden=true;
const row2=el('div',undefined,'actions');row2.append(prev,clr);inn.append(zone,msg,row2,pv);
const auto=el('section',undefined,'card bk-card bk-auto');auto.append(el('h3','자동 백업'),el('p','가져오기 적용 직전에 자동 생성됩니다.','note'));
if(!info.auto_backups.length)auto.append(el('p','아직 없습니다.','muted'));for(const b of info.auto_backups.slice(0,10))auto.append(el('p',`${b.name} · ${(b.bytes/1024).toFixed(1)}KB`,'muted'));
box.append(out,inn,auto);content.replaceChildren(box);}
function renderBackupPreview(pv,j){pv.replaceChildren();pv.append(el('h4','미리보기 결과'));if(j.scope&&j.scope!=='full'){pv.append(el('p','전체 백업 ZIP이 아닙니다. 여기서는 전체 백업만 가져올 수 있어요.','bridge-warning'));return;}for(const warning of j.warnings||[])pv.append(el('p',warning,'bridge-warning'));if(j.scope==='content')pv.append(el('p','콘텐츠와 승인 이력을 추가합니다. 학습 기록은 유지됩니다.','note'));const t=el('table');t.className='bk-table';const head=el('tr');for(const h of ['항목','현재','백업 파일'])head.append(el('th',h));t.append(head);for(const k of Object.keys(j.manifest.counts)){const r=el('tr');r.append(el('td',TABLE_LABEL[k]||k),el('td',String(j.local_counts[k]||0)),el('td',String(j.manifest.counts[k])));t.append(r);}pv.append(t,el('p',`백업 생성: ${date(j.manifest.created)} `,'muted'));
const mode=el('select');mode.setAttribute('aria-label','적용 방식');for(const [v,l] of [['merge','병합 (내 기록 유지 + 새 기록 추가)'],['restore','복원 (현재 기록을 백업으로 교체)']]){const o=el('option',l);o.value=v;mode.append(o);}
const pol=el('select');pol.setAttribute('aria-label','충돌 처리');for(const [v,l] of [['keep_local','충돌 시 내 기기 값 유지'],['prefer_backup','충돌 시 백업 값 사용']]){const o=el('option',l);o.value=v;pol.append(o);}
if(j.scope){const o=el('option','충돌 정책을 선택하세요');o.value='';pol.prepend(o);pol.value='';}
const detail=el('div'),ok=el('input');ok.type='checkbox';const okLabel=el('label','현재 기록이 백업으로 교체되는 것을 이해했습니다.');okLabel.prepend(ok);
const apply=button('적용',async()=>{const r=await api('backup/apply',{preview_id:j.preview_id,mode:mode.value,policy:pol.value,confirm:mode.value==='restore'&&ok.checked});pv.replaceChildren(el('p',(r.mode==='merge'?'병합':'복원')+'을 적용했습니다. 적용 직전 자동 백업: '+r.auto_backup,'feedback'));await stats();notice('백업을 적용했습니다. 개념 '+(r.counts.concepts??'')+'개 · 문제 기록 '+(r.counts.attempts??0)+'개');},'primary');
function refresh(){detail.replaceChildren();const restore=mode.value==='restore';pol.hidden=restore&&!j.scope;okLabel.hidden=!restore;okLabel.style.display=restore?'':'none';const blocked=j.merge[pol.value]?.blocked||[];apply.disabled=(restore&&!ok.checked)||(!!j.scope&&!pol.value)||blocked.length>0||(restore&&j.legacy_restore_blocked);if(restore&&j.legacy_restore_blocked)detail.append(el('p','이전 형식에는 학습 묶음이 없습니다. 현재 묶음을 보호하려면 병합하거나 전체 범위로 새로 내보낸 파일을 사용하세요.','bridge-warning'));for(const warning of blocked)detail.append(el('p',warning,'bridge-warning'));if(j.scope&&!pol.value){detail.append(el('p','충돌 정책을 선택한 뒤 적용할 수 있습니다.','note'));return;}
if(restore){const x=j.restore;detail.append(el('p',j.scope==='content'?'콘텐츠는 추가 방식으로 적용하며 현재 학습 기록과 승인 이력은 유지합니다.':`선택 범위의 학습 기록을 교체합니다. 현재 기록 중 백업에 없는 문제 기록 ${x.local_only_attempts_lost}개가 사라집니다(검증된 자동 백업에는 남습니다). ${x.settings_replaced?'학습 설정도 바뀝니다.':'학습 설정은 같습니다.'}`,'bridge-warning'));}
else{const m=j.merge[pol.value],rep=m.report;const t2=el('table');t2.className='bk-table';const h=el('tr');for(const x of ['항목','새로 추가','이미 있음','갱신','충돌','건너뜀'])h.append(el('th',x));t2.append(h);for(const k of Object.keys(rep)){const r=rep[k],tr=el('tr');tr.append(el('td',TABLE_LABEL[k]||k),...[r.new,r.duplicate,r.updated,r.conflict,r.skipped].map(n=>el('td',String(n))));t2.append(tr);}detail.append(t2);
if(m.conflict_total){detail.append(el('p',`충돌 ${m.conflict_total}건 — 선택한 정책: ${pol.value==='keep_local'?'내 기기 값 유지':'백업 값 사용'}`,'bridge-warning'));for(const c of m.conflicts.slice(0,20))detail.append(el('p',`${TABLE_LABEL[c.table]} · ${c.id} · ${c.reason} → ${c.resolution}`,'muted'));if(m.conflict_total>20)detail.append(el('p','… 나머지는 생략','muted'));}else detail.append(el('p','충돌이 없습니다.','muted'));}}
mode.addEventListener('change',refresh);pol.addEventListener('change',refresh);ok.addEventListener('change',refresh);
const ctl=el('div',undefined,'actions');ctl.append(mode,pol,okLabel,apply);pv.append(ctl,detail);refresh();}
document.querySelectorAll('nav button').forEach(b=>b.addEventListener('click',()=>run(()=>{if(b.dataset.view==='study')practice=false;return switchView(b.dataset.view);})));
run(()=>switchView('study'));

async function siwcPanel(){
  const box=el('div',undefined,'siwc-panel');box.append(el('h2','ChatGPT 연결'));
  let st;try{st=await api('siwc/status');}catch(e){box.append(el('p',e.message,'note'));return {box,st:null};}
  const diag=s=>{const p=[];if(s.login_stage_label)p.push('단계: '+s.login_stage_label);if(s.login_failed_stage_label)p.push('실패 지점: '+s.login_failed_stage_label);if(s.login_error_class)p.push('분류: '+s.login_error_class);if(s.login_port)p.push('콜백 포트: '+s.login_port);return p.join(' · ');};
  let lastStage=st.login_stage||null;
  const poll=()=>{clearInterval(timer);timer=setInterval(async()=>{try{const s=await api('siwc/status');if(!s.login_pending||(s.login_stage||null)!==lastStage||s.login_notice!==st.login_notice){clearInterval(timer);timer=null;await bridge();}}catch(e){clearInterval(timer);timer=null;}},1000);};
  if(!st.login_pending)pendingAuth=null;
  const authExtra=()=>{if(!pendingAuth)return;if(window.desktopOpenAuth)box.append(button('로그인 페이지 다시 열기',async()=>{const ok=await window.desktopOpenAuth(pendingAuth);notice(ok?'기본 브라우저에서 ChatGPT 로그인 페이지를 열었습니다.':'기본 브라우저를 열지 못했습니다. 다시 시도하거나 로그인을 취소하세요.');},'secondary'));else{const a=el('a','여기를 눌러 ChatGPT 로그인 페이지 열기','primary link');a.href=pendingAuth;a.target='_blank';a.rel='noopener noreferrer';box.append(a);}};
  const connect=label=>{const b=button(label,async()=>{b.disabled=true;b.textContent='연결 시작 중…';try{const r=await api('siwc/connect',{});pendingAuth=r.authorize_url;const ok=window.desktopOpenAuth?await window.desktopOpenAuth(pendingAuth):null;await bridge();if(ok===true)notice('기본 브라우저에서 ChatGPT 로그인 페이지를 열었습니다. 로그인 후 이 창으로 돌아오세요.');else if(ok===false)notice('기본 브라우저를 열지 못했습니다'+(window.__authReason?' ('+window.__authReason+')':'')+'. "로그인 페이지 다시 열기"를 누르거나 로그인을 취소하세요.');}finally{b.disabled=false;b.textContent=label;}});return b;};
  if(!st.connected){
    box.append(el('p','연결되지 않음','note'));
    if(st.storage_error)box.append(el('p',st.storage_error,'bridge-warning'));
    else if(st.registration==='registered')box.append(el('p','앱 등록은 저장되어 있어 다시 연결해도 새 등록(승인 메일)을 만들지 않습니다.','note'));
    if(st.login_error){box.append(el('p','연결 실패: '+st.login_error,'bridge-warning'));box.append(el('p',diag(st),'note'));}
    if(st.login_notice)box.append(el('p',st.login_notice,'bridge-warning'));
    if(st.login_pending){box.append(el('p','브라우저에서 로그인을 진행해 주세요. 완료되면 자동으로 갱신됩니다.','note'));box.append(el('p',diag(st),'note'));authExtra();box.append(button('로그인 취소',async()=>{await api('siwc/cancel',{});await bridge();},'secondary'));poll();}
    else box.append(connect('ChatGPT 연결'));
    return {box,st};
  }
  if(!st.welcomed){const w=el('div',undefined,'bridge-warning');w.append(el('strong','You\'re using your ChatGPT plan'),el('p','적격한 AI 요청은 ChatGPT 플랜을 사용하며 ChatGPT 설정에서 관리할 수 있습니다.'),button('Got it',async()=>{await api('siwc/welcomed',{});await bridge();},'secondary'));box.append(w);}
  box.append(el('p','연결됨'+(st.email?' · '+st.email:''),'note'));
  if(!st.plan_scope){box.append(el('p','평가에 필요한 권한이 없어 다시 연결해야 합니다.','bridge-warning'));if(st.login_pending){box.append(el('p','브라우저에서 로그인을 진행해 주세요. 완료되면 자동으로 갱신됩니다.','note'));authExtra();poll();}else box.append(connect('다시 연결'));}
  box.append(button('연결 해제',async()=>{const r=await api('siwc/disconnect',{});notice(r.message||'연결을 해제했습니다.');await bridge();},'secondary'));
  return {box,st};
}