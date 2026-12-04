# Phase 1 verification — 2026-12-03

## Outcome

Implemented durable SQLite content catalog schema 4, versioned repo JSON import, stable concept/question identities, retained concept revisions, prerequisite DAG and review/source validation, local adaptive selection and question typing, and catalog-aware dictionary/tutor/backup integration. All 20 current concept IDs and the original 60 questions are retained. There is no new inference executor or 100-concept expansion.

## Ownership and existing work

Read-only Orca worker/workspace state showed this dispatch as the only working agent in Study_Poc; the two previous workspace workers were done. No helper workers were started. No Git commands were run. A read-only Git index/workspace comparison recorded the preexisting tracked changes and hashes of the then-existing Python files in `phase1-baseline.json`.

Preexisting tracked changes: CHANGELOG.md, backup.py, content.py, docs/ARCHITECTURE.md, server.py, static/app.js, static/index.html, static/style.css, store.py, verify_backup.py, verify_dictionary.py and verify_extra.py. The implementation builds on these files; it does not revert earlier work. Static assets and verify_extra.py were not edited by this phase. The original uncommitted inline content was extracted into JSON before replacing content.py with compatibility views. One-time extraction/wiring/inventory scripts are retained as inert `.py.txt` audit artifacts under `phase1-audit/`, not runnable production tooling.

## Actual commands and results

| Command | Actual result |
| --- | --- |
| `.venv\Scripts\python.exe catalogtool.py validate data/catalog.seed.json` | `ok: true`, release legacy-20, version 1; read-only validation |
| `.venv\Scripts\python.exe verify_ux_offline.py` | **106 tests passed**, 59.332 seconds; `phase1-final-offline.log` |
| `.venv\Scripts\python.exe verify_ux_offline.py verify_catalog` | **17 tests passed**, 5.695 seconds; `phase1-catalog-final.log` |

The full run contained the first 15 catalog tests plus 91 existing regressions. Two more catalog tests/stronger fixtures were subsequently added and the final 17-test catalog suite passed; this is **108 distinct current tests covered across the two passing runs**, not a claim that one 108-test full run occurred.

Coverage includes v1/v2 legacy migrations, a genuine v3 database without catalog tables or question_id, exact preservation of learner rows/FSRS/batches/notes/usage, backup integrity/version/row equality, refusal to migrate after simulated backup integrity failure, rollback after invalid seed, fresh initialization, import idempotence/version conflicts, duplicate/referential/self/cyclic-prerequisite rejection, immutable question changes and old-option grading, persistent dynamic additions, priorities/difficulty/readiness, learned-and-due-only review, MC/written/applied adaptation, batch persistence during content/priority changes, legacy pending-question resume, dictionary/local-tutor dynamic content, dynamic backup round trip and bad question-reference rejection. Existing backup malicious-input/rollback, HTTP/MCP, FSRS concurrency and Today/Problems separation tests also passed.

The initial sandboxed test launch could not access newly created Windows temp directories. Later launches used the same user outside that filesystem sandbox; this was not an OS admin operation. An automatic review also rejected an unguarded regression command because MockTransport logs resembled real API traffic. Inspection confirmed synthetic credentials and injected `httpx.MockTransport`; the final commands used the existing runner that blocks every non-loopback socket connect/connect_ex before importing the suites. Those guarded runs were accepted and passed.

Both passing runs ended with `Real DB unchanged; outbound sockets blocked; tutor provider uses MockTransport.` Testguard fingerprints the real DB, WAL and SHM files and directs accidental Store() calls to a disposable DB before server imports. HTTP-looking OpenAI URLs in logs come from synthetic MockTransport fixtures. Tests create their own loopback servers/MCP subprocesses and temporary databases, not the live service. The harness cleans its own temporary fixtures; no user file was deleted.

## Changed implementation surfaces

- `catalog.py`, `data/catalog.seed.json`, `content.py`: schema/validation, version receipts, immutable question storage, compatibility views and pure selection.
- `store.py`: transactional schema 4 startup, verified migration backup, per-DB content views, local import/priorities, stable attempt question references, adaptive review/new-batch types and deterministic eligible ordering.
- `server.py`, `tutor.py`: persisted dynamic content for dictionary and existing tutor paths; dictionary access does not initialize learner storage.
- `backup.py`: optional checksummed schema-4 catalog/question-reference extension, dynamic-title exports and legacy archive compatibility.
- `catalogtool.py`: read-only validation and explicit-DB author import; no implicit DB import target.
- `verify_catalog.py` and affected existing tests/offline runner: meaningful new checks and updated schema/adaptive expectations.
- `CONTENT_CATALOG.md`, architecture link and this report: schema, decisions, author workflow and future generation/refill/scoped-export contracts.

## Limits and remaining work

No real DB migration or live restart was performed. The live Python process still runs its previously loaded code; these changes become active on an owner-controlled restart, with the verified backup before its first v4 learner-store initialization.

The original content is explicitly legacy_unreviewed. Source references are primary-authority candidates marked pending, not a completed factual/source audit. Newly added concepts/questions require approved review metadata and verified sources to enter automatic selection. The import boundary trusts the local author to provide truthful reviewer evidence; no automated truth-verification claim is made.

Generation/refill execution, timers, live AI, semantic duplicate detection, stock rotation, a 100-concept supply and full scoped content/personal/full export implementation are deferred as requested. The current legacy archive still excludes batches/items, usage and curriculum priorities; full SQLite migration backups include every table. Its optional v4 extension preserves dynamic content/question identity, not the future full-export scope. Separate long-lived Store instances need reopening after another process imports content. No live browser rendering, installer/credential-manager tests or admin operations were performed.
