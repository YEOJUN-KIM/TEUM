"""Question-intent mix (concept / understanding / practical). Pure functions; no DB writes, no network, no inference.

Existing question *kinds* (mcq / written / application) are formats and stay as they are. Intent describes what a
question really asks. The mix a learner sees depends on demonstrated understanding of that concept only:
theory "understood / not understood" clicks are NOT evidence (they never produce a graded attempt).

Tiers (from graded attempts + FSRS card; deterministic, no randomness stored):
  none  - never graded, or last grade was Again (1)
  low   - last grade Hard (2), or a single success, or the card is still in (Re)Learning
  mid   - two consecutive successes (>=3) on a Review card
  high  - three consecutive successes on a Review card whose stability is >= 14 days
"""
import hashlib
import json
import os
import re
from pathlib import Path

INTENTS = ('concept', 'understanding', 'practical')
RATIOS = {  # percent, (concept, understanding, practical)
    'none': (100, 0, 0),
    'low': (70, 25, 5),
    'mid': (40, 40, 20),
    'high': (20, 35, 45),
}
HIGH_STABILITY_DAYS = 14.0
PATH = Path(__file__).parent / 'seeds/review/question-intent.v1.json'
_LINEAGE = re.compile(r'^(?P<cid>.+):mcq:v\d+$')
CONCEPT_LINEAGE = re.compile(r'^(?P<cid>.+):mcq:concept-v\d+$')  # supplemental concept-form MCQs (see concept_supply.py)


def gap_policy():
    """What to do when a never-reviewed concept has no concept-form question.
    'hold' (default): do not introduce/quiz it until a concept-form question is approved (no situational fallback).
    'serve_existing': temporary rollout escape hatch; serves the existing question (still flagged by _pick)."""
    return 'serve_existing' if os.environ.get('STUDY_INTENT_GAP_POLICY') == 'serve_existing' else 'hold'


def load(path=PATH):
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if doc.get('schema') != 'study-question-intent/v1':
        raise ValueError('Unsupported intent schema')
    for table in ('mcq_by_concept', 'by_question'):
        if any(v not in INTENTS for v in doc[table].values()):
            raise ValueError('Unknown intent value')
    return doc


def intent_of(question, doc):
    """Intent of one question dict, or None when an mcq has not been classified (then legacy behaviour applies)."""
    if question['id'] in doc['by_question']:
        return doc['by_question'][question['id']]
    if question['kind'] == 'mcq' and CONCEPT_LINEAGE.match(question['id']):
        return 'concept'
    if question['kind'] == 'written':
        return 'understanding'
    if question['kind'] == 'application':
        return 'practical'
    m = _LINEAGE.match(question['id'])
    return doc['mcq_by_concept'].get(m['cid']) if m else None


def tier(graded_levels, reviews, state_is_review, stability):
    """graded_levels: levels of graded attempts of this concept, oldest first."""
    if reviews <= 0 or not graded_levels or graded_levels[-1] <= 1:
        return 'none'
    streak = 0
    for lv in reversed(graded_levels):
        if lv < 3:
            break
        streak += 1
    if graded_levels[-1] == 2 or streak <= 1 or not state_is_review:
        return 'low'
    if streak >= 3 and (stability or 0) >= HIGH_STABILITY_DAYS:
        return 'high'
    return 'mid'


def draw(key):
    """Stable value in [0, 1) so repeated calls before a grade return the same intent."""
    return int(hashlib.sha256(key.encode('utf-8')).hexdigest()[:12], 16) / float(16 ** 12)


def choose_intent(level_tier, available, key):
    """Pick an intent honouring RATIOS, restricted to intents that have questions. Returns None if the ratio's
    own intents have no supply (never silently widens to an intent whose weight is 0)."""
    weights = [(i, w) for i, w in zip(INTENTS, RATIOS[level_tier]) if w and i in available]
    total = sum(w for _, w in weights)
    if not total:
        return None
    x = draw(key) * total
    for i, w in weights:
        if x < w:
            return i
        x -= w
    return weights[-1][0]


def format_rank(intent, level):
    """Preferred answer format for an intent. Open-ended formats only once the learner has shown level >= 3 / 4."""
    if intent == 'understanding':
        order = ('written', 'mcq') if level >= 3 else ('mcq', 'written')
    elif intent == 'practical':
        order = ('application', 'mcq') if level >= 4 else ('mcq', 'application')
    else:
        order = ('mcq',)
    return {k: n for n, k in enumerate(order)}
