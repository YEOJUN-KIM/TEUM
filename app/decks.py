"""Deck system (ST-DECK-01): data-driven grouping of concepts into learning decks.

Each concept belongs to exactly one deck. Precedence: concept['deck'] (future content) > seeds/decks.v1.json
assignments > category_defaults > default_deck. Concept ids and catalog.v3 are frozen; decks never rewrite
content or learner rows, and no DB column is needed: a batch's deck is derived from its items' concepts.
"""
import json
from pathlib import Path

SEED = Path(__file__).resolve().parent / 'seeds' / 'decks.v1.json'
_cache = None


def load():
    global _cache
    if _cache is None:
        data = json.loads(SEED.read_text(encoding='utf-8'))
        decks = sorted(data['decks'], key=lambda d: (d['order'], d['id']))
        if len({d['id'] for d in decks}) != len(decks) or data['default_deck'] not in {d['id'] for d in decks}:
            raise ValueError('Invalid deck definition')
        _cache = {**data, 'decks': decks}
    return _cache


def deck_ids():
    return [d['id'] for d in load()['decks']]


def deck_of(concept):
    """Return the single deck id of a catalog concept dict (never None)."""
    data = load()
    known = set(deck_ids())
    explicit = concept.get('deck')
    if explicit in known:
        return explicit
    assigned = data['assignments'].get(concept['id'])
    if assigned in known:
        return assigned
    by_cat = data['category_defaults'].get(concept.get('category'))
    return by_cat if by_cat in known else data['default_deck']


def classify(package):
    """{concept_id: deck_id} for every concept of a content package."""
    return {c['id']: deck_of(c) for c in package['concepts']}


def unclassified(package):
    """Concept ids that fell through to default_deck without an explicit rule (report material)."""
    data = load()
    return [c['id'] for c in package['concepts'] if not c.get('deck') and c['id'] not in data['assignments']
            and c.get('category') not in data['category_defaults']]
