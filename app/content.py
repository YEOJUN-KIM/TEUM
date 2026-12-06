"""Compatibility views of the versioned repo seed; Store uses its own persisted catalog.
Future curriculum additions belong in data/catalog.seed.json or an imported package.
"""
from catalog import load_seed, views

LESSONS, BY_ID, THEORY, DICTIONARY_META = views(load_seed())
