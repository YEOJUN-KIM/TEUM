"""Synthetic legacy database fixture, used only by isolated UX tests."""
import sqlite3
from datetime import timedelta
from fsrs import Card
from content import LESSONS, BY_ID
from store import now

def seed_legacy(path):
    """Five old cards, four attempts, no batch; migration seeds twenty, due=0, new=19."""
    c = sqlite3.connect(path)
    c.executescript("""
      CREATE TABLE cards(id TEXT PRIMARY KEY, fsrs TEXT NOT NULL, level INTEGER NOT NULL DEFAULT 1,
        reviews INTEGER NOT NULL DEFAULT 0, first_seen TEXT, last_review TEXT);
      CREATE TABLE attempts(id TEXT PRIMARY KEY, concept_id TEXT NOT NULL, kind TEXT NOT NULL,
        question TEXT NOT NULL, answer TEXT, status TEXT NOT NULL, level INTEGER, feedback TEXT,
        source TEXT, created TEXT NOT NULL, completed TEXT, card_version INTEGER NOT NULL, fsrs_log TEXT);
      PRAGMA user_version=1;
    """)
    stamp = (now()-timedelta(days=3)).isoformat()
    for lesson in LESSONS[:5]:
        card=Card(); card.due=now()+timedelta(days=30)
        reviewed=lesson['id']=='transaction'
        c.execute('INSERT INTO cards VALUES (?,?,?,?,?,?)',
                  (lesson['id'],card.to_json(),2 if reviewed else 1,3 if reviewed else 0,
                   stamp if reviewed else None,stamp if reviewed else None))
    for i in range(3):
        c.execute("INSERT INTO attempts(id,concept_id,kind,question,answer,status,level,feedback,source,created,completed,card_version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (f'old-{i}','transaction','mcq',BY_ID['transaction']['question'],'0','graded',2,'기존 평가','local_mcq',stamp,stamp,i))
    c.execute("INSERT INTO attempts(id,concept_id,kind,question,status,created,card_version) VALUES ('old-http','http','mcq',?,'open',?,0)",
              (BY_ID['http']['question'],stamp))
    c.commit(); c.close()

