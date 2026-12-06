"""Per-concept remaining review and scoped portability exercise. Offline fixtures only."""
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))
import testguard
import backup
import catalog
import lean_review
import portable
import reviewed_update
import seedreview
from store import Store


def run():
    directory=ROOT/'data'/('roadmap-exercise-'+uuid.uuid4().hex)
    directory.mkdir()
    s=Store(directory/'source.sqlite3')
    old=s.next_question(True,'http','written')
    s.answer(old['id'],'Synthetic original pending response preserved throughout the isolated exercise.')
    with s.connect() as db:
        before={t:[tuple(r) for r in db.execute('SELECT * FROM '+t+' ORDER BY 1')] for t in ('cards','attempts','theory_views','batch_items')}
        originals={r[0]:r[1] for r in db.execute('SELECT id,payload FROM content_questions')}
    previous=json.loads((ROOT / 'app' / 'seeds' / 'review/corrections.v1.json').read_text(encoding='utf-8'))
    remaining=json.loads((ROOT / 'app' / 'seeds' / 'review/remaining-review.json').read_text(encoding='utf-8'))
    for cid in sorted({r['concept_id'] for r in previous['corrections']+remaining['corrections']}):
        p=reviewed_update.preview(s,cid)
        reasons='; '.join(dict.fromkeys(r['reason'] for r in p['changes']))
        reviewed_update.apply(s,cid,p['sha256'],'offline roadmap factual reviewer',reasons[:3900],True)
    ledger={r['concept_id']:r for r in lean_review.build()['rows']}
    new={r['concept_id']:r for r in remaining['rows']}
    approved=[]
    todo=set(ledger)
    while todo:
        progressed=False
        for cid in sorted(todo):
            c=next(c for c in s.content_package['concepts'] if c['id']==cid)
            active={c['id'] for c in s.content_package['concepts'] if catalog.is_active(c)}
            if not set(c['prerequisites'])<=active:continue
            p=seedreview.preview(s,cid)
            reason=(new.get(cid) or ledger[cid])['reason']
            # Every exact prompt and rubric has its own recorded assertion.
            questions={q['id']:('Exact '+q['kind']+' answer/rubric review for '+cid+': '+q['rubric']+' '+reason)[:3900] for q in p['questions']}
            seedreview.activate(s,cid,p['sha256'],'offline roadmap factual reviewer',reason[:3900],{},questions,True)
            approved.append(cid);todo.remove(cid);progressed=True
        if not progressed:raise AssertionError('Unresolved dependencies: '+str(todo))
    with s.connect() as db:
        for t,rows in before.items():
            if t=='cards':
                assert all(tuple(db.execute('SELECT * FROM cards WHERE id=?',(r[0],)).fetchone())==r for r in rows)
            else:
                assert rows==[tuple(r) for r in db.execute('SELECT * FROM '+t+' ORDER BY 1')]
        assert all(db.execute('SELECT payload FROM content_questions WHERE id=?',(qid,)).fetchone()[0]==payload for qid,payload in originals.items())
    s.study_state()
    s.add_tutor_note('http','Synthetic portability question','Synthetic saved note')
    s.record_usage('tutor','offline-fixture',True,7,dict(input_tokens=2,output_tokens=3))
    scopes={}
    for scope in portable.SCOPES:
        target=Store(directory/(scope+'.sqlite3'))
        blob=backup.build(s,'zip',scope)[0]
        archive=directory/(scope+'.zip');archive.write_bytes(blob)
        p=backup.preview(target,blob)
        if scope=='learner':
            assert p['warnings']
            cp=backup.preview(target,backup.build(s,'json','content')[0])
            backup.apply(target,cp['preview_id'],'merge','prefer_backup')
            p=backup.preview(target,blob)
        result=backup.apply(target,p['preview_id'],'restore','prefer_backup',True)
        snap=portable.snapshot(target,'full')
        if scope!='content':
            assert target.get_attempt(old['id'])==s.get_attempt(old['id'])
            for t in portable.LEARNER:assert snap['portable_extension']['tables'][t]==portable.snapshot(s,'full')['portable_extension']['tables'][t]
        p=backup.preview(target,blob)
        backup.apply(target,p['preview_id'],'merge','prefer_backup')
        assert portable.snapshot(target,'full')==snap
        scopes[scope]=dict(roundtrip=True,dedup=True,verified_pre_restore=result['auto_backup'],counts=backup.counts_of(snap))
    with s.connect() as db:
        counts=backup.counts_of(portable.read(db,'full'))
        statuses={r[0]:r[1] for r in db.execute("SELECT json_extract(payload,'$.factual_review.status'),COUNT(*) FROM content_concepts GROUP BY 1")}
    testguard.assert_real_db_unchanged()
    report=dict(database=str(s.path),approved_additions=len(approved),remaining_pending=0,concept_statuses=statuses,
                remaining_reviewed_concepts=list(new),remaining_patches=len(remaining['corrections']),
                total_prepared_corrections=len(previous['corrections'])+len(remaining['corrections']),
                corrected_concepts=len({r['concept_id'] for r in previous['corrections']+remaining['corrections']}),
                counts=counts,original_question_payloads_preserved=len(originals),original_learner_rows_preserved=True,
                scopes=scopes,inference_calls=0,real_db_unchanged=True,port8795_touched=False,
                limitations=['Approvals are per-payload local reviewer assertions in an isolated fixture, not live deployment or authenticated certification.',
                             'Content restore is additive; immutable conflicts require manual reconciliation.',
                             'Raw generation proposals and provider/auth configuration are excluded; retain SQLite backups for those local artifacts.'])
    (ROOT/'docs/roadmap-exercise.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':run()
