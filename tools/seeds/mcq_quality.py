"""Offline MCQ quality proposal: validate/apply app/seeds/review/mcq-quality.v1.json to the frozen v3 seed in memory.

Never opens a learner database, never edits frozen seeds, and never marks anything as factually approved.
`report` is read-only; `write OUT` emits a candidate catalog for human review (OUT may not be inside app/seeds or data).

    python tools/seeds/mcq_quality.py report
    python tools/seeds/mcq_quality.py write path\\outside\\seeds\\catalog.mcq-quality.candidate.json
"""
import copy
import hashlib
import json
import statistics
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
SEEDS = PROJECT / 'app' / 'seeds'
sys.path.insert(0, str(PROJECT / 'app'))
import catalog

BASE = SEEDS / 'catalog.v3.json'
PATCH = SEEDS / 'review' / 'mcq-quality.v1.json'


def digest(value):
    return hashlib.sha256(catalog.canonical(value).encode()).hexdigest()


def load_patch(path=PATCH):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def apply(package, patch):
    """Return a deep copy with only MCQ options/explanation (and an optional clarified prompt) replaced; every identity and answer index is verified."""
    if patch.get('schema') != 'study-mcq-quality/v1' or digest(package) != patch['basis']['sha256']:
        raise ValueError('Patch does not match the frozen basis seed')
    out = copy.deepcopy(package)
    by_id = {q['id']: q for q in out['questions']}
    for change in patch['changes']:
        q = by_id[change['question_id']]
        if q['kind'] != 'mcq' or q['concept_id'] != change['concept_id'] or digest(q) != change['base_sha256']:
            raise ValueError('Stale or mismatched change: ' + change['question_id'])
        if set(change) - {'question_id', 'concept_id', 'base_sha256', 'prompt', 'options', 'explanation', 'reason'}:
            raise ValueError('Unexpected change field')
        if 'options' in change:
            if len(change['options']) != len(q['options']) or len(set(change['options'])) != len(change['options']):
                raise ValueError('Option count/uniqueness changed: ' + q['id'])
            q['options'] = list(change['options'])
        if 'prompt' in change:
            q['prompt'] = change['prompt']
        if 'explanation' in change:
            q['explanation'] = change['explanation']
    return out


def metrics(package):
    mcq = [q for q in package['questions'] if q['kind'] == 'mcq']
    def lens(q):
        return [len(o) for o in q['options']]
    strict = [q['concept_id'] for q in mcq if lens(q)[q['correct']] == max(lens(q)) and lens(q).count(max(lens(q))) == 1]
    ties = [q['concept_id'] for q in mcq if lens(q)[q['correct']] == max(lens(q))]
    ratios = [lens(q)[q['correct']] / statistics.mean(l for i, l in enumerate(lens(q)) if i != q['correct']) for q in mcq]
    positions = {}
    for q in mcq:
        positions[q['correct']] = positions.get(q['correct'], 0) + 1
    return dict(mcq=len(mcq), longest_correct_strict=len(strict), longest_correct_including_ties=len(ties),
                mean_correct_to_wrong_length_ratio=round(statistics.mean(ratios), 2),
                ratio_over_1_3=sum(r > 1.3 for r in ratios), explanation_under_55_chars=sum(len(q['explanation']) < 55 for q in mcq),
                correct_positions=dict(sorted(positions.items())), strict_ids=strict)


def main(argv):
    base = catalog.load_seed(BASE)
    patched = apply(base, load_patch())
    catalog.validate(patched)
    if argv[:1] == ['write'] and len(argv) == 2:
        out = Path(argv[1]).resolve()
        if out.is_relative_to(SEEDS) or out.is_relative_to(PROJECT / 'data'):
            raise SystemExit('Refusing to write inside app/seeds or data')
        out.write_text(json.dumps(patched, ensure_ascii=False, indent=1), encoding='utf-8')
    elif argv[:1] != ['report']:
        raise SystemExit(__doc__)
    before, after = metrics(base), metrics(patched)
    print(json.dumps(dict(before={k: v for k, v in before.items() if k != 'strict_ids'},
                          after={k: v for k, v in after.items() if k != 'strict_ids'},
                          changed_questions=len(load_patch()['changes'])), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main(sys.argv[1:])
