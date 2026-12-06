import testguard  # noqa: F401  (isolates STUDY_DB before store import)
import tempfile, unittest
from pathlib import Path
import store as module
from dashboard_fixture import seed, CLOCK


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / 'data', prefix='dash-'); self.addCleanup(self.tmp.cleanup)
        module.now = lambda: CLOCK
        self.s = module.Store(Path(self.tmp.name) / 'd.sqlite3')

    def raw(self):
        with self.s.connect() as db:
            return [tuple(r) for r in db.execute('SELECT * FROM attempts ORDER BY id')]

    def test_zero_data(self):
        d = self.s.dashboard()
        self.assertEqual((d['seen'], d['evaluated'], d['unassessed'], d['unlearned']), (0, 0, 0, d['total']))
        self.assertTrue(d['total'] > 0 and all(v['count'] == 0 for v in d['levels'].values()))
        self.assertEqual(len(d['week']), 7); self.assertEqual(d['week'][-1]['day'], '2026-12-05')
        self.assertTrue(all(w['theory'] == w['graded'] == w['review'] == 0 for w in d['week']))
        self.assertEqual(sum(x['total'] for x in d['domains']), d['total'])

    def test_mixed(self):
        exp = seed(self.s); before = self.raw()
        with self.s.connect() as db:
            cards = [tuple(r) for r in db.execute('SELECT * FROM cards ORDER BY id')]
        d = self.s.dashboard()
        self.assertEqual((d['total'], d['seen'], d['unlearned'], d['evaluated'], d['unassessed']),
                         (exp['total'], exp['seen'], exp['unlearned'], exp['evaluated'], exp['unassessed']))
        self.assertEqual({k: v['count'] for k, v in d['levels'].items()}, exp['levels'])
        self.assertEqual((d['theory_understood'], d['theory_not_understood']), (exp['understood'], exp['not_understood']))
        self.assertEqual(d['seen'], d['evaluated'] + d['unassessed'])
        self.assertEqual(d['total'], d['seen'] + d['unlearned'])
        self.assertEqual({w['day']: (w['theory'], w['graded'], w['review']) for w in d['week'] if w['theory'] or w['graded']}, exp['week'])
        self.assertEqual(d['unsubmitted_attempts'], 2); self.assertEqual(d['outside_catalog_records'], 1)
        for k in ('seen', 'evaluated', 'solid'):
            self.assertLessEqual(sum(x[k] for x in d['domains']), d['total'])
        self.assertEqual(sum(x['seen'] for x in d['domains']), d['seen'])
        # read-only: history and every FSRS card are untouched
        self.assertEqual(self.raw(), before)
        with self.s.connect() as db:
            self.assertEqual(cards, [tuple(r) for r in db.execute('SELECT * FROM cards ORDER BY id')])

    def test_initialised_cards_and_open_attempts_are_not_learned(self):
        seed(self.s)
        with self.s.connect() as db:
            n = db.execute('SELECT count(*) FROM cards WHERE reviews=0').fetchone()[0]
        self.assertGreater(n, 0)
        self.assertEqual(self.s.dashboard()['seen'], 7)


if __name__ == '__main__':
    unittest.main()
