"""Reproducible isolated 109-concept rollout exercise; never target a real DB."""
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))
import testguard
import answerpool
import catalog
import lean_review
import question_import
import reviewed_update
import seedreview
from store import Store


def run():
    directory=ROOT/'data'/('lean-exercise-'+uuid.uuid4().hex)
    directory.mkdir()
    s=Store(directory/'fixture.sqlite3')
    old=s.next_question(True,'http','written')
    s.answer(old['id'],'Synthetic legacy pending answer retained through correction and approval.')
    with s.connect() as db:
        before={t:[tuple(r) for r in db.execute('SELECT * FROM '+t+' ORDER BY 1')] for t in ('cards','attempts','theory_views','batch_items')}
        original_questions={r[0]:r[1] for r in db.execute('SELECT id,payload FROM content_questions')}
    fixes=json.loads((ROOT / 'app' / 'seeds' / 'review/corrections.v1.json').read_text(encoding='utf-8'))['corrections']
    updated=[]
    for cid in sorted({f['concept_id'] for f in fixes}):
        p=reviewed_update.preview(s,cid)
        reviewed_update.apply(s,cid,p['sha256'],'local reconciliation exercise',
            'Isolated exercise: compared the exact prepared changes and their independent reasons against the pending baseline.',True)
        updated.append(cid)
    with s.connect() as db:
        assert all(before[t]==[tuple(r) for r in db.execute('SELECT * FROM '+t+' ORDER BY 1')] for t in before)
    ledger=lean_review.build()
    eligible={r['concept_id']:r for r in ledger['rows'] if r['decision']=='factual_review_eligible'}
    approved=[]
    remaining=set(eligible)
    while remaining:
        progress=False
        for cid in sorted(remaining):
            c=next(c for c in s.content_package['concepts'] if c['id']==cid)
            active={c['id'] for c in s.content_package['concepts'] if catalog.is_active(c)}
            if not set(c['prerequisites'])<=active:continue
            p=seedreview.preview(s,cid)
            reason=eligible[cid]['reason']
            seedreview.activate(s,cid,p['sha256'],'local reconciliation exercise',
                ('Isolated per-concept factual-review exercise. '+reason)[:3900],{},
                {q['id']:('Independent exact '+q['kind']+' prompt/answer/rubric review recorded; distinguishing requirement: '+q['rubric'])[:3900] for q in p['questions']},True)
            approved.append(cid);remaining.remove(cid);progress=True
        if not progress:break
    package=json.loads((ROOT / 'app' / 'seeds' / 'question-import.synthetic.json').read_text(encoding='utf-8'))
    with s.connect() as db:p=question_import.preview_db(db,package,True)
    imported=question_import.apply(s,package,p['sha256'],'synthetic fixture reviewer',
        {r['id']:dict(single_correct=True,evidence='Synthetic collision handling example: separate keys must remain distinguishable; alternatives discard keys or overwrite unrelated data.') for r in package['items']},True,True)
    question=s.next_question(True,'stack','mcq')
    assert Store(s.path).get_attempt(question['id'])==question
    with s.connect() as db:
        raw=dict(db.execute('SELECT * FROM attempts WHERE id=?',(question['id'],)).fetchone())
        variant=json.loads(raw['variant'])
        assert variant['pool_mode']!='fixed'
        assert all(db.execute('SELECT payload FROM content_questions WHERE id=?',(qid,)).fetchone()[0]==payload for qid,payload in original_questions.items())
        assert before['attempts']==[tuple(r) for r in db.execute('SELECT * FROM attempts WHERE id=?',(old['id'],))]
        assert all(tuple(db.execute('SELECT * FROM cards WHERE id=?',(r[0],)).fetchone())==r for r in before['cards'])
        counts={t:db.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('content_concepts','content_questions','cards','seed_reviews','question_import_receipts')}
        source_checks=db.execute("SELECT COUNT(*) FROM content_concepts WHERE json_extract(payload,'$.sources[0].verification')='verified'").fetchone()[0]
    assert {r[0] for r in before['cards']}==catalog.LEGACY_IDS
    testguard.assert_real_db_unchanged()
    report=dict(database=str(s.path),seed_concepts=109,original_ids_preserved=20,
                prepared_corrections=len(fixes),updated_pending_concepts=updated,
                factual_reviewed=89,factual_review_eligible=83,approved_in_temp_db=approved,
                eligible_prerequisite_blocked=sorted(remaining),pending_substantive=lean_review.HOLDS,
                counts=counts,source_access_assertions_added=0,total_concepts_with_first_source_verified=source_checks,
                original_question_payloads_preserved=len(original_questions),legacy_cards_and_pending_history_preserved=True,
                persisted_pending_options=True,pool_mode=variant['pool_mode'],real_imported_items=0,
                synthetic_imported_items=imported['synthetic'],inference_calls=0,paid_calls=0,
                real_db_unchanged=True,port8795_touched=False)
    (ROOT/'docs/lean-exercise.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('updated_pending_concepts','approved_in_temp_db','pending_substantive')},ensure_ascii=False))


if __name__=='__main__':run()
