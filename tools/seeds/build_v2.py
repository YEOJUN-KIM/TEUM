"""Deterministic builder: seeds/catalog.v1.json + seeds/authoring/*.json -> seeds/catalog.v2.json.
Offline only; no inference, network or DB access. Run: python seeds/build_v2.py [--partial]"""
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
ROOT = PROJECT / 'app' / 'seeds'  # seed data dir
sys.path.insert(0, str(PROJECT / 'app'))
import catalog  # noqa: E402

ADDED = '2026-12-03'
PENDING = {'status': 'pending', 'reviewer': None, 'reviewed_at': None}


def build(partial=False):
    v1 = json.loads((ROOT / 'catalog.v1.json').read_text(encoding='utf-8'))
    plan = json.loads((ROOT / 'plan.v2.json').read_text(encoding='utf-8'))
    concepts, questions = list(v1['concepts']), list(v1['questions'])
    order = 20
    for cat in plan['categories']:
        path = ROOT / 'authoring' / f"{cat['id'].replace(' ', '_')}.json"
        if not path.exists():
            if partial:
                order += len(cat['new'])
                continue
            raise SystemExit(f'missing authoring file {path}')
        items = {x['id']: x for x in json.loads(path.read_text(encoding='utf-8'))}
        if list(items) != cat['new']:
            raise SystemExit(f"{cat['id']}: authored IDs/order differ from plan")
        for cid in cat['new']:
            x = items[cid]
            concepts.append({
                'id': cid, 'category': cat['id'], 'difficulty': x['d'], 'order': order,
                'prerequisites': x['pre'], 'related_terms': x['rel'],
                'lesson': {'id': cid, 'category': cat['id'], 'title': x['title'], 'note': x['note']},
                'theory': {k: x[k] for k in ('summary', 'purpose', 'usage', 'example', 'caution', 'easy')},
                'meta': {'en': x['en'], 'abbr': x['abbr'], 'aliases': x['aliases'], 'added': ADDED},
                'sources': [{'title': t, 'url': u, 'authority': 'primary', 'verification': 'pending'} for t, u in x['src']],
                'factual_review': dict(PENDING)})
            m = dict(x['mcq'])
            # Deterministic answer-position balance: swap the correct option into slot (ordinal % 4).
            opts, slot = list(m['o']), (order - 20) % 4
            opts[m['c']], opts[slot] = opts[slot], opts[m['c']]
            m['o'], m['c'] = opts, slot
            questions.append({'id': f'{cid}:mcq:v1', 'concept_id': cid, 'kind': 'mcq', 'prompt': m['p'],
                              'rubric': m['r'], 'factual_review': dict(PENDING),
                              'options': m['o'], 'correct': m['c'], 'explanation': m['e']})
            for kind, key in (('written', 'w'), ('application', 'a')):
                questions.append({'id': f'{cid}:{kind}:v1', 'concept_id': cid, 'kind': kind,
                                  'prompt': x[key]['p'], 'rubric': x[key]['r'], 'factual_review': dict(PENDING)})
            order += 1
    pkg = {'schema_version': 1, 'release': plan['release'], 'version': plan['version'],
           'categories': v1['categories'], 'concepts': concepts, 'questions': questions}
    catalog.validate(pkg)
    return pkg


if __name__ == '__main__':
    partial = '--partial' in sys.argv
    pkg = build(partial)
    out = ROOT / ('catalog.v2.partial.json' if partial else 'catalog.v2.json')
    out.write_text(json.dumps(pkg, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(out.name, len(pkg['concepts']), len(pkg['questions']))
