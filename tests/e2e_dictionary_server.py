"""Synthetic dictionary paging fixture (web-only). Serves the real app on 127.0.0.1:<port> with a throwaway DB and a
45-entry in-memory dictionary (Korean/English names, name ties, date ties, undated items). NEVER reads data/study.sqlite3."""
import copy
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
TMP = tempfile.TemporaryDirectory(prefix="e2e-dict-", dir=ROOT / "data")
os.environ["STUDY_DB"] = str(Path(TMP.name) / "e2e.sqlite3")

import content  # noqa: E402
import server  # noqa: E402

BASE_ID = content.LESSONS[0]["id"]
NAMES = ["트랜잭션", "인덱스", "Cache", "api", "Zebra", "가용성", "동일", "동일", "Docker", "알고리즘"]


def views():
    lessons, theory, meta = [], {}, {}
    for i in range(45):
        lid = f"syn{i:02d}"
        title = NAMES[i] if i < len(NAMES) else (f"용어{i:02d}" if i % 2 else f"Term {i:02d}")
        lessons.append(dict(id=lid, title=title, category=("Database", "Web", "Network")[i % 3], note=f"노트 {i}"))
        theory[lid] = copy.deepcopy(content.THEORY[BASE_ID]); theory[lid]["summary"] = f"{title} 요약 {i}"
        m = dict(en=f"Syn{i:02d}", abbr=[], aliases=[], added=f"2026-11-{1 + i // 4:02d}")  # groups of 4 share a date
        if i in (3, 17, 31): m.pop("added")                                                  # undated
        meta[lid] = m
    return lessons, {l["id"]: l for l in lessons}, theory, meta


server.store.dictionary_views = views

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8793, log_level="warning")

