"""Local versioned content import; validate is read-only, import requires an explicit DB path.

Examples:
  python catalogtool.py validate data/catalog.seed.json
  python catalogtool.py validate proposal.json --db data/offline-copy.sqlite3
  python catalogtool.py import proposal.json --db data/offline-copy.sqlite3
No model, HTTP transport, scheduler update, or service restart is performed.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))  # app modules live in app/
import catalog  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('validate', 'import'))
    parser.add_argument('package', type=Path)
    parser.add_argument('--db', type=Path)
    args = parser.parse_args()
    if args.action == 'import' and args.db is None:
        parser.error('import requires --db; there is no implicit learning DB target')
    try:
        package = catalog.load_seed(args.package)
        existing = catalog.load_seed()
        if args.db and args.db.exists():
            with closing(sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='content_concepts'").fetchone():
                    existing = catalog.snapshot(db)
        catalog.validate(package, existing)
        changed = None
        if args.action == 'import':
            from store import Store
            changed = Store(args.db).import_content(package)
        print(json.dumps(dict(ok=True, action=args.action, release=package['release'], version=package['version'], changed=changed)))
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(json.dumps(dict(ok=False, error=str(exc))))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
