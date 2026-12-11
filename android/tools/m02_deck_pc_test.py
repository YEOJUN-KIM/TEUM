"""ST-M02-DECK PC check of the m02_bridge deck contract against a synthetic sandbox inside android/out.
Never touches data/study.sqlite3. Run with the android/.venv python. Exit 0 only if every check passes.
"""
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

here = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(here.parent / 'app'), str(here / 'app/src/main/python')]
import m02_bridge as b  # noqa: E402

root = here / 'out' / 'm02deck_files'
shutil.rmtree(root, ignore_errors=True)
b.init(root)
st = b._ST
DB = str(st.path)
assert str(root.resolve()) in str(Path(DB).resolve()), 'sandbox DB must be inside android/out'
fails = []
n = 0


def call(m, p, body=None, raw=False):
    r = json.loads(b.handle(m, p, body if raw or body is None else json.dumps(body)))
    return r['status'], r['body']


def expect(label, got, want):
    global n
    n += 1
    ok = got == want
    print(('PASS ' if ok else 'FAIL ') + f'{label}: {got!r} (want {want!r})')
    if not ok:
        fails.append(label)


def sql(q, *a):
    with closing(sqlite3.connect(DB)) as c:
        rows = c.execute(q, a).fetchall()
        c.commit()
        return rows


def counts():
    return {t: sql(f'SELECT count(*) FROM {t}')[0][0] for t in ('batches', 'batch_items', 'attempts', 'cards')}


DECKS = ['theory', 'practice', 'ai']
# ---- deck list / fresh install distribution
expect('deck split 83/8/18', [sum(1 for v in st.DECK_OF.values() if v == d) for d in DECKS], [83, 8, 18])
expect('109 concepts', len(st.DECK_OF), 109)
s, x = call('GET', '/api/stats')
expect('stats default 200', s, 200)
expect('stats default deck = first', x['deck'], 'theory')
expect('stats lists 3 decks', [d['id'] for d in x['decks']], DECKS)
expect('practice19 not auto-activated', sum(1 for c in st.content_package['concepts'] if c['id'].startswith('practice-')), 0)

# ---- POST study per deck
batch = {}
for d in DECKS:
    s, x = call('POST', '/api/study', {'deck': d})
    expect(f'study deck={d} 200', s, 200)
    expect(f'study deck={d} echoes deck', x['deck'], d)
    batch[d] = (x.get('batch') or {}).get('id')
    # idempotent state-load: a second load creates nothing and returns the same batch
    before = counts()
    s2, y = call('POST', '/api/study', {'deck': d})
    expect(f'study deck={d} idempotent counts', counts(), before)
    expect(f'study deck={d} same batch', (y.get('batch') or {}).get('id'), batch[d])
expect('theory/practice batches are single-deck and distinct', batch['theory'] != batch['practice'] and all(batch[d] for d in ('theory', 'practice')), True)
expect('ai deck empty state (no admissible concept, gate)', call('POST', '/api/study', {'deck': 'ai'})[1]['stage'], 'done')
s, x = call('POST', '/api/study', {})
expect('study {} = first deck (legacy compat)', (s, x['deck']), (200, 'theory'))
s, x = call('POST', '/api/study', {'deck': None})
expect('study deck=null = first deck', (s, x['deck']), (200, 'theory'))
s, x = call('POST', '/api/study')  # no body at all
expect('study no body', (s, x['deck']), (200, 'theory'))

# ---- counters per deck (stats / dashboard)
for d in DECKS:
    s, x = call('GET', f'/api/stats?deck={d}')
    expect(f'stats deck={d}', (s, x['deck']), (200, d))
    tot, done = x['daily_theory_total_deck'], x['daily_theory_done_deck']
    expect(f'stats deck={d} counters sane', 0 <= done <= tot, True)
    s, y = call('GET', f'/api/dashboard?deck={d}')
    expect(f'dashboard deck={d}', s, 200)
s, tx = call('GET', '/api/stats?deck=theory'); s, px = call('GET', '/api/stats?deck=practice')
expect('theory/practice counters follow their deck', (tx['daily_theory_total_deck'], px['daily_theory_total_deck']), (3, 1))
expect('stats deck-less equals default deck counters', call('GET', '/api/stats')[1]['daily_theory_total_deck'], tx['daily_theory_total_deck'])

# ---- bad deck / query / body (no silent fallback)
expect('unknown deck POST study -> 409', call('POST', '/api/study', {'deck': 'nope'})[0], 409)
expect('empty deck POST study -> 409', call('POST', '/api/study', {'deck': ''})[0], 409)
expect('int deck -> 422', call('POST', '/api/study', {'deck': 1})[0], 422)
expect('bool deck -> 422', call('POST', '/api/study', {'deck': True})[0], 422)
expect('list deck -> 422', call('POST', '/api/study', {'deck': ['theory']})[0], 422)
expect('NUL deck -> 422', call('POST', '/api/study', {'deck': 'a\x00b'})[0], 422)
expect('overlong deck -> 422', call('POST', '/api/study', {'deck': 'a' * 81})[0], 422)
expect('study extra field -> 422', call('POST', '/api/study', {'deck': 'theory', 'x': 1})[0], 422)
expect('study dup deck key -> 422', call('POST', '/api/study', '{"deck":"theory","deck":"ai"}', raw=True)[0], 422)
for r in ('stats', 'dashboard'):
    P = '/api/' + r
    expect(f'{r} unknown deck -> 409', call('GET', P + '?deck=nope')[0], 409)
    expect(f'{r} empty deck -> 409', call('GET', P + '?deck=')[0], 409)
    expect(f'{r} duplicate deck query -> 422', call('GET', P + '?deck=theory&deck=ai')[0], 422)
    expect(f'{r} extra query key -> 422', call('GET', P + '?deck=theory&x=1')[0], 422)
    expect(f'{r} only unknown key -> 422', call('GET', P + '?x=1')[0], 422)
    expect(f'{r} malformed query -> 422', call('GET', P + '?deck')[0], 422)
    expect(f'{r} NUL via percent-encoding -> 422', call('GET', P + '?deck=a%00b')[0], 422)
    expect(f'{r} overlong deck -> 422', call('GET', P + '?deck=' + 'a' * 81)[0], 422)
    expect(f'{r} no query ok', call('GET', P)[0], 200)
expect('query on POST study stays refused', call('POST', '/api/study?deck=theory', {})[0], 422)
expect('history still refuses query', call('GET', '/api/history?deck=theory')[0], 422)

# ---- carryover / mixed: an unselected deck's open theory never blocks another deck's quiz
# finish the practice deck theory while the theory deck keeps its theory open
s, x = call('POST', '/api/study', {'deck': 'practice'})
while x.get('stage') == 'theory':
    s, x = call('POST', '/api/batch/theory', {'batch_id': x['batch']['id'], 'concept_id': x['theory']['concept_id'], 'action': 'understood'})
    expect('practice theory step 200', s, 200)
expect('practice deck leaves theory', x['stage'] != 'theory', True)
th = call('POST', '/api/study', {'deck': 'theory'})[1]
expect('theory deck theory still open (unselected, preserved)', th['stage'], 'theory')
before = counts()
s, q = call('POST', '/api/batch/quiz', {'batch_id': batch['practice']})
expect('practice quiz opens although another deck theory is open', s, 200)
s, pr = call('POST', '/api/problems', {})
expect('problems 200 with mixed decks', s, 200)
expect('theory deck open theory not disturbed', call('POST', '/api/study', {'deck': 'theory'})[1]['batch']['id'], batch['theory'])

# ---- extra
EX = '/api/batch/extra'
b0 = counts()
s, x = call('POST', EX, {})
expect('extra {} (no anchor, default deck) -> 200 nothing created', (s, x['created']), (200, False))
expect('extra {} no mutation', counts(), b0)
s, x = call('POST', EX, {'after_batch_id': batch['theory'], 'deck': 'theory'})
expect('extra with unfinished theory -> not created', (s, x['created']), (200, False))
expect('extra unfinished theory no mutation', counts(), b0)
s, x = call('POST', EX, {'after_batch_id': 'stale-anchor', 'deck': 'practice'})
expect('extra stale anchor -> not created', (s, x['created']), (200, False))
expect('extra stale anchor no mutation', counts(), b0)
s, x = call('POST', EX, {'after_batch_id': None, 'deck': None})
expect('extra nulls accepted', (s, x['created']), (200, False))
expect('extra bad deck -> 409', call('POST', EX, {'after_batch_id': 'x', 'deck': 'nope'})[0], 409)
expect('extra bad deck no mutation', counts(), b0)
expect('extra unknown field -> 422', call('POST', EX, {'after_batch_id': 'x', 'deck': 'theory', 'count': 5})[0], 422)
expect('extra int anchor -> 422', call('POST', EX, {'after_batch_id': 5})[0], 422)
expect('extra int deck -> 422', call('POST', EX, {'deck': 5})[0], 422)
expect('extra duplicate key -> 422', call('POST', EX, '{"deck":"theory","deck":"ai"}', raw=True)[0], 422)
expect('extra query refused -> 422', call('POST', EX + '?deck=theory', {})[0], 422)
expect('extra no mutation after rejections', counts(), b0)
expect('extra/ (other prefix) still unsupported 501', call('POST', '/api/extra/new', {})[0], 501)
expect('GET batch/extra -> 404 (route is POST only)', call('GET', EX)[0], 404)

# real created path: finish the theory deck (its latest batch = the anchor) and give it synthetic supply
s, x = call('POST', '/api/study', {'deck': 'theory'})
theory_ids = [r[0] for r in sql('SELECT concept_id FROM batch_items WHERE batch_id=? ORDER BY pos', batch['theory'])]
while x.get('stage') == 'theory':
    s, x = call('POST', '/api/batch/theory', {'batch_id': x['batch']['id'], 'concept_id': x['theory']['concept_id'], 'action': 'understood'})
b0 = counts()
orig_unseen = st._unseen
pool = list(theory_ids)


def fake_unseen(db, deck=None):
    return pool if deck == 'theory' else orig_unseen(db, deck)


with patch.object(st, '_unseen', side_effect=fake_unseen):
    s, x = call('POST', EX, {'after_batch_id': 'stale-anchor', 'deck': 'theory'})
    expect('extra stale anchor with supply -> not created', (s, x['created']), (200, False))
    expect('extra practice anchor on theory deck -> not created', call('POST', EX, {'after_batch_id': batch['practice'], 'deck': 'theory'})[1]['created'], False)
    expect('extra stale no mutation', counts(), b0)
    s, x = call('POST', EX, {'after_batch_id': batch['theory'], 'deck': 'theory'})
    expect('extra real anchor + supply -> created', (s, x.get('created')), (200, True))
    after = counts()
    expect('extra adds exactly one batch', after['batches'], b0['batches'] + 1)
    expect('extra adds min(5,supply) items', after['batch_items'] - b0['batch_items'], min(5, len(pool)))
    newb = x['batch']['id']
    expect('extra response is that deck new batch', (x['deck'], x['stage']), ('theory', 'theory'))
    # replay of the same anchor (stale now) and a request on the new unfinished batch both create nothing
    s, y = call('POST', EX, {'after_batch_id': batch['theory'], 'deck': 'theory'})
    expect('extra replay of same anchor -> not created', (s, y['created']), (200, False))
    expect('extra replay no mutation', counts(), after)
    s, y = call('POST', EX, {'after_batch_id': newb, 'deck': 'theory'})
    expect('extra on new unfinished batch -> not created', (s, y['created']), (200, False))
    expect('extra replay-2 no mutation', counts(), after)
    expect('extra did not touch practice deck batches', sql('SELECT count(*) FROM batch_items i WHERE batch_id=?', batch['practice'])[0][0], 1)

# ---- post-state invariants: the deck-less / first-deck state is unchanged by all of the above
s, x = call('POST', '/api/study', {})
expect('default deck still theory', x['deck'], 'theory')
print(f'RESULT {"FAIL" if fails else "PASS"} checks={n} fails={len(fails)} {fails}')
sys.exit(1 if fails else 0)
