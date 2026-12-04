# Interview answers edition 2 (Phase A handoff) — 2026-12-04

Scope: content quality only. Live DB, live server (8765) and port 8795 were not touched; no Git operation.

## What changed
* `seeds/authoring/interview.v2.json` (new): 109 individually written spoken-Korean `interview_answer` texts (89–160 chars, 2–3 sentences: concept + purpose + simple example or equivalent caveat) and 7 heading overrides. No new facts beyond the existing concept/section text; no imports, no model inference.
* Headings changed (v1 hand overrides `deadlock`/`db-deadlock`/`data-leakage` = "원인과 예방" kept): `index` 목적과 비용; `sql-injection` 대응 방법; `n-plus-one` 예와 해결; `overfitting` 신호와 대응; `class-imbalance` 예와 점검 방법; `git-conflict` 해결 예; `graph-traversal` 어디에 쓰나.
* `interview.py`: `authored(edition=1)`, `plan(package, edition=1)`, `apply(path, sha, edition=1)`; edition 2 release `interview-presentation-20261204b`. Defaults keep edition 1 behaviour (existing tests unchanged).
* `portable.py`: under explicit `prefer_backup`, a concept whose only difference is its `presentation` may now be replaced (previously only added), so edition 2 travels in content/full archives. Any other field difference, question collision or `keep_local` behaves as before.
* `data/interview_deploy.py`: new `--edition {1,2}` (default 1).
* `verify_interview_v2.py` (new, 9 tests).
* Unchanged: definition, section texts, legacy usage/example/caution/easy (hidden but preserved), stable IDs, questions and revisions, learner state, rubric (level 4 = concept+purpose+example or equivalent; MC max 3). `static/learn.js` renders the green section and answer as before.

## Verification (isolated copies of `data/backups/interview-pre-20261204`; run with `.venv\Scripts\python.exe`)
* `verify_interview_v2.py` 9/9: coverage exactly 109, all distinct, not definition+role concatenation, concise, headings unique/semantic, apply v1→v2 additive (only content_concepts changed; all revisions/receipts retained; +109 revisions, +1 receipt), idempotent, stale basis rolls back, legacy fields preserved, prefer_backup replacement allowed only for presentation.
* Regression green: `verify_interview` 8, `verify_portability` 7 (1 skipped), `verify_backup` 16, `verify_dictionary` 9, `verify_theory` 8, `verify_catalog` 17. (`verify_interview` output includes an `api.openai.com` log line from its existing mocked grading test; not from new code.)
* Browser: disposable fixture on 8814 (v1→v2 applied to a copy), dictionary dialog for 교착 상태 shows 개념 / 왜 문제인가 / 원인과 예방 / 면접에서 짧게 말해보기 with the new answer; only console error was a favicon 404. Fixture stopped via its endpoint and copy deleted. Evidence: `data/interview-v2-evidence/dictionary-deadlock-v2.png`, `browser_fixture.py`.

## Known limitations / for Phase B

Phase B follow-up: the stale tests and HTTP/MCP route isolation have been fixed, and an additional deployment-preservation regression was added. The seven headings and all 109 distinct answers were independently inspected with a factual/natural-language sample; `transaction-isolation` now says serial-equivalent results rather than implying physical serial execution. Current validation and deployment status are recorded in `data/phase-b-20261204/`; the bullets below describe the original Phase A handoff.

Phase B is deployed: the final isolated suite passed 235/236 with one optional network-install skip and no failures/errors, plus 14 ordering repeats. Fresh backup, dry run, graceful restart and all109 live edition2 verification completed; protected learner/history rows are exact. See `docs/INTERVIEW_FOUNDATIONS.md` and `data/phase-b-20261204/REPORT.json`.
* Not run: full suite. Known stale tests from the quality review remain untouched: `verify_ux.test_legacy_pending_is_preserved_without_replacing_today` (expects pending before open), `verify_tutor.test_backup_roundtrip_and_old_schema_archive` (fixture includes `daily_review_limit`), `verify_problems.test_fresh_legacy_and_http_contract` (isolation in single-process discovery).
* The first sentence of an answer restates the 개념 text in different wording (the answer must stand alone when spoken); duplication is reduced, not eliminated. Factual accuracy rests on existing reviewed text; a human spot-check of the 109 answers is advisable.
* Live deployment not done: use `data/interview_deploy.py --edition 2` flow (fresh backup, dry run on a copy, then explicit apply) and update `docs/INTERVIEW_FOUNDATIONS.md`/CHANGELOG when deployed. `docs/INTERVIEW_FOUNDATIONS.md` still describes edition 1, and "replacing existing presentation" there is now relaxed as described above.
* Files: `interview.py`, `portable.py`, `data/interview_deploy.py`, `seeds/authoring/interview.v2.json`, `verify_interview_v2.py`, `docs/INTERVIEW_ANSWERS_V2.md`, `data/interview-v2-evidence/*`.
