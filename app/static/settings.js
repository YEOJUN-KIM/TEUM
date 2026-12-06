function reviewDate(s) {
  return new Date(s).toLocaleString('ko-KR', {timeZone:'Asia/Seoul', year:'numeric', month:'long', day:'numeric', hour:'2-digit', minute:'2-digit', second:'2-digit'});
}

async function settingsView() {
  const settings = await api('settings'), box = el('article', undefined, 'card');
  box.append(el('h2', '학습량 설정'));
  const form = el('form',undefined,'settings-form'), n = el('input'), r = el('input'), unlimited = el('input');
  n.type = r.type = 'number'; n.min = '0'; n.max = '30'; n.step = r.step = '1'; n.required = true;
  n.id = 'daily-new'; n.value = settings.daily_new_limit;
  r.id = 'daily-review'; r.min = '1'; r.max = '1000'; r.value = settings.daily_review_limit ?? 100;
  unlimited.type = 'checkbox'; unlimited.id = 'review-unlimited'; unlimited.checked = settings.daily_review_limit === null;
  const sync = () => {r.disabled = unlimited.checked; r.required = !unlimited.checked;};
  unlimited.addEventListener('change', sync); sync();
  const field = (label, id, input) => {const f = el('div',undefined,'set-field'), l = el('label',label); l.htmlFor = id; f.append(l,input); return f;};
  const unl = el('div',undefined,'set-check'), ul = el('label','하루 복습 무제한'); ul.htmlFor = unlimited.id; unl.append(unlimited,ul);
  const top = el('div',undefined,'set-row'); top.append(field('하루 새 개념 (0~30개)',n.id,n),unl);
  form.append(top,field('하루 복습 한도 (1~1000개)',r.id,r));
  form.append(el('p','새 개념 수는 다음 새 묶음부터 적용됩니다. 진행 중인 묶음, 평가 대기, 밀린 복습은 유지됩니다.','note'));
  const save = el('button','저장','primary'); save.type = 'submit';
  form.addEventListener('submit',e => {e.preventDefault();if(!form.reportValidity())return;run(async()=>{await api('settings',{daily_new_limit:Number(n.value),daily_review_limit:unlimited.checked?null:Number(r.value)});await stats();notice('학습 설정을 저장했습니다.');});});
  const reset = button('기본값으로 되돌리기',async()=>{await api('settings/reset',{});await settingsView();await stats();notice('하루 새 개념 5개 · 복습 무제한으로 되돌렸습니다.');},'secondary'); reset.type = 'button';
  form.append(save,reset);box.append(form);const slot=el('div');slot.id='bridge-slot';const grid=el('div',undefined,'set-grid');grid.append(box,slot);content.replaceChildren(grid);await bridge();
}
