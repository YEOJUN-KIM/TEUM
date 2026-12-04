"""Small authored, reusable basic-concept pool. No inference or semantic guessing.

Each group is an explicit contrast set reviewed for disjoint distinguishing traits.
Candidates must also be active, same-domain, non-aliased and length comparable.
If fewer than three safe distractors remain, use the existing fixed question.
"""
import hashlib
import json
import random
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).parent / 'seeds/answer-pool.v1.json'
BASICS = {'stack', 'queue', 'linked-list', 'authentication', 'authorization', 'tls-basics',
          'git-commit', 'feature-scaling', 'dom', 'css-box-model', 'html-semantics', 'unique-constraint'}


def load():
    return json.loads(PATH.read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def _native_prompts():
    package=json.loads((PATH.parent/'catalog.v3.json').read_text(encoding='utf-8'))
    return {q['concept_id']:q['prompt'] for q in package['questions'] if q['kind']=='mcq' and q['concept_id'] in BASICS}


def validate(rows, package):
    concepts = {c['id']: c for c in package['concepts']}
    if not isinstance(rows, list) or len({r['concept_id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate pool concept')
    groups = {}
    for r in rows:
        if set(r) != {'concept_id', 'group', 'name', 'definition', 'purpose'} or r['concept_id'] not in concepts:
            raise ValueError('Invalid pool mapping')
        if any(not isinstance(v, str) or not v.strip() for v in r.values()):
            raise ValueError('Empty pool text')
        groups.setdefault(r['group'], []).append(r)
    for group in groups.values():
        if len({concepts[r['concept_id']]['category'] for r in group}) != 1:
            raise ValueError('Mixed-domain contrast group')
        for field in ('name', 'definition', 'purpose'):
            if len({r[field].casefold() for r in group}) != len(group):
                raise ValueError('Ambiguous pool answers')
    return rows


def build(question, package, attempt_id):
    """Generate from an authored contrast set, otherwise return fixed curated content."""
    rows = validate(load(), package)
    by_id = {c['id']: c for c in package['concepts']}
    target = next((r for r in rows if r['concept_id'] == question['concept_id']), None)
    # Legacy scenarios and the advanced SQL/Git/model questions retain authored prompts.
    if (question['concept_id'] not in BASICS or question.get('provenance', {}).get('origin') in ('third_party', 'synthetic')
            or question['prompt'] != _native_prompts().get(question['concept_id'])):
        target = None
    rng = random.Random(int(hashlib.sha256(attempt_id.encode()).hexdigest(), 16))
    result = dict(question)
    result['pool_mode'] = 'fixed'
    option_ids = [question['id'] + ':o' + str(i) for i in range(len(question['options']))]
    if target:
        modes = ['name', 'definition', 'purpose']
        rng.shuffle(modes)
        for mode in modes:
            candidates = [r for r in rows if r['group'] == target['group'] and r != target
                          and by_id[r['concept_id']]['factual_review']['status'] in ('approved', 'legacy_unreviewed')
                          and .8 <= len(r[mode]) / len(target[mode]) <= 1.25]
            # Name questions must not name the answer in their distinguishing clue.
            if mode == 'name' and any(s.casefold() in target['definition'].casefold()
                                      for s in [target['name'], by_id[target['concept_id']]['meta']['en']]):
                continue
            if len(candidates) < 3:
                continue
            rng.shuffle(candidates)
            selected = [target] + candidates[:3]
            result.update(options=[r[mode] for r in selected], correct=0,
                          pool_mode=mode, pool_version='answer-pool.v1',
                          explanation=target['name'] + ': ' + target['definition'] + ' ' + target['purpose'])
            result['rubric'] = result['explanation'] + ' 같은 분야의 다른 개념과 구분해야 합니다.'
            if mode == 'name':
                result['prompt'] = '다음 설명에 해당하는 개념은? ' + target['definition']
            else:
                result['prompt'] = target['name'] + ('의 정의로 알맞은 것은?' if mode == 'definition' else '의 주된 목적으로 알맞은 것은?')
            option_ids = ['pool-v1:' + r['concept_id'] + ':' + mode for r in selected]
            break
    order = list(range(len(result['options'])))
    rng.shuffle(order)
    result['options'] = [result['options'][i] for i in order]
    # IDs are stable for this attempt and opaque: semantic IDs would reveal a name answer.
    result['option_ids'] = ['opt-' + hashlib.sha256((attempt_id + ':' + option_ids[i]).encode()).hexdigest()[:24] for i in order]
    result['correct'] = order.index(result['correct'])
    return result


def validate_snapshot(value):
    if not isinstance(value, dict) or value.get('kind') != 'mcq':
        raise ValueError('Invalid attempt snapshot')
    if any(not isinstance(value.get(k), str) or not value[k].strip()
           for k in ('id', 'concept_id', 'prompt', 'explanation', 'rubric')):
        raise ValueError('Missing attempt question text')
    options, ids = value.get('options'), value.get('option_ids')
    if (not isinstance(options, list) or not 2 <= len(options) <= 8
            or any(not isinstance(o, str) or not o.strip() for o in options)
            or len(set(options)) != len(options) or not isinstance(ids, list)
            or len(ids) != len(options) or any(not isinstance(i, str) or not i for i in ids)
            or len(set(ids)) != len(ids) or type(value.get('correct')) is not int
            or not 0 <= value['correct'] < len(options)):
        raise ValueError('Invalid persisted answer/options')
    return value
