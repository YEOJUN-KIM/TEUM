"""Synthetic learner records for the dashboard (never the real DB). Returns the independently hand-counted expectation."""
from datetime import datetime, timedelta, timezone
import uuid

KST = timezone(timedelta(hours=9))
# 2026-12-05 00:30 KST: the KST day boundary sits just behind "now".
CLOCK = datetime(2026, 12, 4, 15, 30, tzinfo=timezone.utc)


def seed(s):
    ids = [l['id'] for l in s.LESSONS]
    assert len(ids) >= 14
    A, B, C, D, E_, F, G, H, I, J, K = ids[:11]
    iso = lambda dt: dt.astimezone(timezone.utc).isoformat()
    kst = lambda y, m, d, hh, mm, ss=0: datetime(y, m, d, hh, mm, ss, tzinfo=KST)

    def attempt(db, cid, status, level, completed, kind='mcq', origin='base'):
        db.execute("INSERT INTO attempts(id,concept_id,kind,question,answer,status,level,feedback,source,created,completed,card_version,fsrs_log,origin)"
                   " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (uuid.uuid4().hex, cid, kind, 'q', 'a', status, level, 'f' if level else None, 'local_mcq' if level else None,
                    iso(completed or CLOCK), iso(completed) if completed else None, 1, '{}', origin))

    def theory(db, day, cid, state):
        bid = uuid.uuid4().hex
        db.execute("INSERT INTO batches(id,day,phase,created,completed) VALUES (?,?,?,?,?)", (bid, day, 'done', f'{day}T01:00:00+00:00', None))
        db.execute("INSERT INTO batch_items(batch_id,pos,concept_id,theory) VALUES (?,?,?,?)", (bid, 0, cid, state))

    with s.connect() as db:
        db.execute("DELETE FROM attempts"); db.execute("DELETE FROM batch_items"); db.execute("DELETE FROM batches")
        # theory only (A understood today, B not understood 2 days ago, C unfinished 'review_easy' => NOT seen)
        theory(db, '2026-12-05', A, 'understood'); theory(db, '2026-12-03', B, 'not_understood'); theory(db, '2026-12-04', C, 'review_easy')
        # D: understood theory + graded level 4 (boundary: 23:59:59 KST Dec 4), then graded again level 3 at 00:00:00 KST Dec 5 (repeat review)
        theory(db, '2026-12-04', D, 'understood')
        attempt(db, D, 'graded', 4, kst(2026, 12, 4, 23, 59, 59)); attempt(db, D, 'graded', 3, kst(2026, 12, 5, 0, 0, 0))
        # E: graded only (no theory row) level 1, 8 days ago (outside the 7-day window)
        attempt(db, E_, 'graded', 1, kst(2026, 11, 26, 12, 0))
        # F: graded level 2 on Dec 1 by an extra-origin attempt; G: graded level 4 on Dec 5
        attempt(db, F, 'graded', 2, kst(2026, 12, 1, 9, 0), origin='extra'); attempt(db, G, 'graded', 4, kst(2026, 12, 5, 0, 10))
        # H: open + I: pending attempts never count as learned; J: initialised card only; K: card reviews>0 without any attempt (restored)
        attempt(db, H, 'open', None, None); attempt(db, I, 'pending', None, None, kind='essay')
        db.execute("UPDATE cards SET reviews=1,level=3,first_seen=?,last_review=? WHERE id=?", (iso(CLOCK), iso(CLOCK), K))
        # a record whose concept no longer exists in the catalog
        attempt(db, 'ghost-concept', 'graded', 4, kst(2026, 12, 4, 10, 0))
    seen = {A, B, D, E_, F, G, K}
    return dict(total=len(ids), seen=len(seen), unlearned=len(ids) - len(seen), evaluated=5,
                ids=ids, levels={'4': 1, '3': 2, '2': 1, '1': 1}, unassessed=2, understood=2, not_understood=1,
                week={'2026-12-05': (1, 2, 1), '2026-12-04': (1, 1, 0), '2026-12-03': (1, 0, 0), '2026-12-01': (0, 1, 0)})
