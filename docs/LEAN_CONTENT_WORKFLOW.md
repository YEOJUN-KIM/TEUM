# Lean content workflow — 2026-12-03

Follow-up: the seven remaining holds are resolved in exact review artifacts and isolated exercises, and scoped data management is implemented. See “Remaining-concept and scoped-backup follow-up” below; the earlier checkpoint counts remain historical evidence.

Implemented locally after the Phase 4 independent review. The frozen v1/v2/v3 seeds, original 20 IDs and historical review artifacts remain unchanged. Nothing was applied to the real learner database and no live service was restarted; port 8795 received no requests or process operations.

## Factual review and internal references

Learner catalog, theory, cards and dictionary responses do not expose content source links. Historical source metadata stays in catalog revisions, review receipts and frozen reports. The existing shared theory/dictionary renderer already omitted reference links; this change also removes `sources` from the learner catalog response. Curriculum management and backup exports retain internal metadata.

Original authored content can have `sources: []`; a reference may omit `url`. Per-concept activation still requires an exact fresh preview, reviewer identity, substantive concept/question evidence, no unexpected learner references, and active prerequisites. `source_reviews: {}` is valid for original content. Checking a source remains a separate explicit assertion; factual approval does not mark unchecked URLs verified. New original proposals without source-access evidence require exact factual evidence for every concept and question. Generation remains explicit and has no added automatic or paid calls.

Third-party content must carry complete `provenance`: origin, source URL, public license, license URL, attribution, verifier, nonfuture verification timestamp, accessible-content assertion and specific evidence. Accepted license identifiers are CC0-1.0, CC-BY-4.0, CC-BY-SA-4.0, MIT and Apache-2.0. These are auditable local assertions, not authenticated legal certification; verify that the license actually covers the question text and satisfy its conditions.

## Reusable questions and attempts

`seeds/answer-pool.v1.json` contains 25 authored answer entries in six explicit domain contrast sets. Twelve basic concept targets can draw name, definition or purpose questions. Each trait is deliberately different: e.g. LIFO, FIFO, heap priority, linked references and hash-key lookup. Authentication, authorization, transport protection and password storage also have distinct roles. The candidate filter requires active same-domain concepts and answer lengths within 0.8–1.25 of the correct answer, yielding at most a 1.5625 longest/shortest ratio for pool options. Fewer than three safe distractors causes fallback to the existing curated question. It does not invent semantic similarity scores or call a model.

Advanced scenarios and all written/application prompts and rubrics remain authored content. Only matching native basic prompts can use the pool; a new advanced revision of a basic concept falls back to its authored scenario. Imported exam/interview questions retain their fixed prompts. Legacy scenarios are preserved. New fixed MCQs also shuffle their existing options; their preexisting length/quality issues are not claimed fixed by the basic pool.

Schema 6 adds nullable `attempts.variant`. Every newly created MCQ stores its actual prompt, options, correct index, opaque option IDs, explanation and rubric in the same transaction as the attempt. The UUID seeds deterministic selection/order for that attempt; new attempts shuffle independently. Resume, grading, history and backup restoration use the stored snapshot. Name questions hide the concept title and public concept/question IDs until grading; public responses never include the snapshot or answer key. Old open/pending attempts with a null snapshot keep their exact legacy order and grading. Migration first makes the existing verified SQLite backup and does not rewrite learner rows or FSRS cards. Portable backups carry snapshots and validate question references; merging a changed option snapshot is treated as a content conflict.

## Apply prepared corrections without overwriting history

Use `reviewed_update.py` for one pending nonlegacy concept. It compares the installed payload with the exact independently reviewed v3 baseline, rejects local edits/stale previews or learner references, creates new pending question revision IDs, and records before/after hashes plus the complete old/new payload and reasons atomically in `seed_reviews`. It does not activate content. Source replacements remain recoverable in the receipt and original catalog revisions.

```powershell
.\.venv\Scripts\python.exe reviewed_update.py preview stack --db data\YOUR_OFFLINE_COPY.sqlite3
.\.venv\Scripts\python.exe reviewed_update.py apply stack --db data\YOUR_OFFLINE_COPY.sqlite3 --review correction-review.json
```

The review JSON has `sha256` from that preview, `reviewer`, a specific 30–4000 character `evidence` string, and `confirm: true`. After rechecking the corrected content, use the existing `seedreview.py preview/activate` commands or curriculum individual-review UI. Its activation JSON contains `sha256`, `reviewer`, `concept_evidence`, `source_reviews` (possibly `{}`), exact `question_reviews`, and `confirm: true`. Corrections are never silently installed over an existing pending row during startup. Preserve offline review receipts and SQLite backups; do not point these commands at a live database during this task.

The stack application rubric now correctly identifies the first mismatch in `{[(])}`: `]` encounters `(` at the stack top. The old erroneous rubric remains an immutable historical question payload.

## Review outcome

The existing independent ledger reviewed all 89 additions. [The lean reconciliation](lean-factual-review.json) records an exact candidate payload hash and per-concept rationale, retaining the original source-access findings. There are **83 factual-review eligible additions**, conditional on applying/rechecking the 51 prepared corrections for 23 concepts. This is an eligibility recommendation, not blanket activation or external-source certification.

Six remain pending for substantive reasons: pagination's unconditional performance/consistency language; webhook delivery/authentication generalizations; the retry advice's 401 classification; linked-list insertion cost without a known-position condition; atomic-operation performance/lock-free generalizations; and optimistic locking's assumption that zero updated rows proves a version change rather than possible deletion. Their precise findings are in the ledger. `thread-safety` is factually eligible but depends on a held prerequisite. Source-only gaps such as a dead load-balancing URL no longer constitute factual rejection.

[The isolated rollout receipt](lean-exercise.json) records 109 concepts, 51 corrections applied to 23 pending concepts, **82 individually activated additions**, 20 original concepts, and **seven remaining pending** (six substantive holds plus the dependent `thread-safety`). It contains 643 question rows: 327 original immutable payloads + 69 corrected pending revisions + 246 approved revisions + one synthetic import. The runtime seed still initially exposes the original 20 and holds 89 pending; the exercise is an offline copy, not a deployment.

## Lean question import

`question_import.py` accepts `study-question-import/v1` JSON: package `id` and `items`; each item has `id`, `concept` (existing stable ID or uniquely matching alias), `prompt`, `options` (`id`/`text` pairs), `answer_id`, `explanation`, and internal `provenance`. Two to eight unique options and exactly one valid answer ID are required. Preview resolves concepts, checks normalized duplicates and lexical near-duplicate prompts, and hashes the input plus current catalog. Import requires an exact fresh preview, per-item single-correct factual review, explicit confirmation and verified reuse rights, and writes new immutable question revisions plus the full import receipt in one transaction. Review the actual wording for semantic ambiguity; lexical checks cannot certify correctness.

```powershell
.\.venv\Scripts\python.exe question_import.py preview seeds\question-import.synthetic.json --db data\YOUR_OFFLINE_COPY.sqlite3 --allow-synthetic
.\.venv\Scripts\python.exe question_import.py import seeds\question-import.synthetic.json --db data\YOUR_OFFLINE_COPY.sqlite3 --allow-synthetic --review import-review.json
```

The import review JSON has `sha256`, `reviewer`, `confirm: true`, and `item_reviews` keyed by each item ID, with `single_correct: true` and specific `evidence` (30–4000 characters). Review and activate a concept before importing its questions. Imported MCQs do not replace written/applied rubrics or rewrite attempts already in progress.

**Real externally sourced imported items: 0.** No new public question license/content-access pair was verified in this task, so the demonstration imports one explicitly synthetic authored interview fixture in an isolated DB. No Q-Net questions, restricted exam items or unlicensed aggregator questions were fetched or reproduced. Future real imports should use official syllabus/topics to guide independently authored questions, or accessible questions with an actually verified public reuse license. The importer contains no downloader or scraper.

## Validation and limits

* **Final integrated result: 184 tests run, 183 passed, one expected network-install skip** (`lean-complete-final.log`, 100.112 seconds). This includes the final advanced-scenario safeguard, name-question identity/opaque-ID check, optional-URL approval, backup reference fix, shuffled HTTP/batch assertions and seed-asset release packaging. The following checkpoint counts overlap this final run.
* Combined offline suites: **174 passed** (`lean-final-tests.log`); provider URLs in the log are `httpx.MockTransport` fixtures, not live model calls.
* Final optional-URL/import hardening: **51 passed** (`lean-final-affected.log`). Full snapshot restoration/reference and legacy backup checks: **27 passed** (`lean-backup-final.log`). These overlap; do not sum them as distinct tests.
* The expanded integration run found one additional stale fixed-answer-index assertion in the HTTP test; it was corrected to use the displayed answer position. HTTP, batch and portability follow-up: **32 tests, successful with one expected network-install skip** (`lean-final-integration.log`). Release collection and portability fixtures now include `seeds/`, including the pool and reviewed-update inputs; no deployment was performed.
* `verify_lean` includes pool generation across 500 deterministic samples, unique correct answers from the authored contrast sets, length bounds, fallback, shuffle diversity, no exposed answer key, schema-5 migration, old pending/FSRS preservation, all 23 reviewed updates, stale/local-edit rejection, injected audit/import rollback, optional-URL approval, rights rejection, duplicate/alias/answer validation and full pool backup roundtrip.
* `node --check static/curriculum.js` passed. `python seeds/exercise_lean.py` reproduces the isolated rollout and fingerprints the real learner DB.
* Actual Orca browser on isolated **8798**: theory and dictionary detail showed zero external reference links; the pool MCQ displayed four comparable same-domain alternatives; order survived reload; a correct click produced level 3 and a review schedule with 69 ms observed local grading. JSON evidence is in `lean-browser-question-*.json` / `lean-browser-comparison.json`; screenshot: [dictionary card](lean-browser-dictionary.png). No inference controls were used.
* Windows sandbox initially prevented reopening newly created temporary SQLite files; the isolated suites were rerun with permission to access those files. No learner DB changes were made. No Git, administrator, repository deletion, deployment or port-8795 operations were performed. A legacy test side effect refreshed the existing generated timing artifact `instant-verification.json`; its earlier bytes were not retained (the initial hash is in `lean-workflow-before.json`). `verify_instant.py` now writes that report only when run directly or with explicit `STUDY_INSTANT_REPORT`, preventing imported unittest suites from replacing it again. This generated metrics artifact is the exception to preserving prior unrelated file bytes; existing implementation edits and historical content-review reports were retained.
* Full SQLite backups preserve review/import audit tables. Existing portable learner ZIP/JSON exports still omit those audit tables; keep SQLite backups for complete audit provenance. Basic pool coverage is intentionally small; fixed scenario length bias remains. Six substantive content holds require further edits/review before approval.

Changed implementation files: `catalog.py`, `store.py`, `backup.py`, `seedreview.py`, `refill.py`, `server.py`, `static/curriculum.js`, `_common.ps1` (include seed assets in releases). Added: `rights.py`, `answerpool.py`, `reviewed_update.py`, `question_import.py`, `lean_review.py`, `verify_lean.py`, `e2e_lean_server.py`, `seeds/answer-pool.v1.json`, `seeds/question-import.synthetic.json`, `seeds/exercise_lean.py`, this report and JSON/browser artifacts. Updated regression expectations/report isolation: `verify.py`, `verify_catalog.py`, `verify_seed_review.py`, `verify_refill.py`, `verify_instant.py`, `verify_batch.py`, `verify_portability.py`; refreshed generated `instant-verification.json`. Updated seed README links to this contract. Existing content-review reports and frozen seed files were not edited.

## Remaining-concept and scoped-backup follow-up

The subsequent worker read the actual files and Orca agent inventory before edits; it was the only working Study_Poc agent. No Git command, administrator operation, live restart, live inference, real learner DB write or port-8795 request/process operation was performed. Earlier implementation edits, frozen seeds and review reports were retained. Disposable fixtures and their backups remain under newly named `data/roadmap-*`, `data/scoped-*` directories.

### Seven exact reviews

`seeds/review/remaining-review.json` records seven separate concept decisions, exact candidate hashes, individual question evidence, and internal primary references. `catalog.remaining.candidate.json` retains pending review status; it is not an activation seed. The six wording holds required **29 patches**; `thread-safety` required a separate recheck and approval of its corrected prerequisite. The preceding 51 patches remain unchanged, giving **80 prepared patches across 29 concepts** in the complete exercise.

* Pagination now qualifies index/query-plan requirements, unique ordering, mutable sort keys and snapshot consistency.
* Webhook material distinguishes provider-specific authentication, delivery/retry policy, durable acceptance and asynchronous processing.
* Retry advice permits documented credential refresh after a 401 and separates transient status from retry safety.
* Linked-list material includes predecessor/location search cost and avoids universal cache/performance claims.
* Atomics distinguish indivisibility, lock-free implementation, performance and multi-value invariants; the MCQ explicitly states its execution assumptions.
* Optimistic locking treats zero updated rows as no matching ID/version, including deletion/absence, and requires appropriate handling.
* Thread-safety remains gated on active prerequisites and does not equate individual atomic calls with an atomic compound operation.

`reviewed_update.py` selects the additional reviewed candidate only for concepts with these new exact patches. Its existing fresh-preview, explicit reviewer/evidence, no-learner-reference and atomic audit gates still apply. No blanket activation was added. References remain internal and unchecked source URLs are not silently marked verified. These local reviewer assertions are not authenticated certification.

Run `python seeds/exercise_roadmap.py` for an isolated reproduction. [The final receipt](roadmap-exercise.json) records **109 concepts: 20 original + 89 individually approved additions, zero pending**, **681 question rows** (327 original + 87 corrected pending revisions + 267 approved revisions), **118 seed-review receipts**, and **227 content revisions** at the source. All 327 original question payloads and the original learner cards/pending answer remain unchanged. Imported target catalogs retain source history and add their own 89 concept revisions and one import receipt; their revision counts intentionally differ. No synthetic question import is included in that exercise; the dedicated tests separately roundtrip a synthetic question-import receipt.

### Scope contract

The backup screen defaults to `full` and sends an explicit scope on download. ZIP/JSON retain the existing `study-poc-backup` v1 envelope and schema 6, with a strictly versioned `portable_extension`; CSV/Markdown remain human-readable exports. Existing unscoped ZIP/JSON archives and Python/API calls without a scope retain their previous format. Older application versions cannot consume the new extension; import with this application version. Stable concept/question/attempt IDs and stored option snapshots survive transfer.

| Scope | Included | Apply behavior |
|---|---|---|
| `content` | Catalog, immutable questions, historical concept revisions/import receipts, seed correction/approval receipts, question-import receipts, curriculum priorities, allowlisted refill settings | Adds content/history using the selected conflict policy; preserves existing learner rows. Newly active concepts receive empty study cards. |
| `learner` | FSRS cards, attempts and question references, theory views, extra sessions, tutor notes, batches/items, usage counters, daily limit, metadata/hashes for required concepts/questions | Requires matching active content first; preview warns and application fails without it. Ships no theory or catalog question payloads. Attempt snapshots necessarily retain the question/options actually presented. |
| `full` | Both scopes | Learner restore replaces the included learner records; content and audit history remain additive. |

Settings use an explicit allowlist: `daily_new_limit` and `content_refill`. Provider/auth settings, environment variables, credentials, tokens and auth files are neither exported nor replaced. The scoped parser also rejects credential-key fields in structured historical receipts. Usage includes numeric token counts and `reported`/`unavailable` metadata, not authentication tokens. Free-form learner text is not a secret-scanning service. Raw content-generation proposals and their provider/error payloads are excluded; retain verified SQLite backups if those artifacts are needed. Existing approval receipts in `seed_reviews` and question-import receipts are portable historical assertions, never a new approval.

### Preview, conflicts and recovery

Preview is read-only and bound to the complete local snapshot, DB path and a 15-minute expiry. The UI requires a policy selection; scoped API apply rejects an omitted policy. Apply rechecks the snapshot under `BEGIN IMMEDIATE`; changes after preview require a new preview. Required concepts, active prerequisites, stable question fingerprints, batch/attempt references and all allowlisted table fields are checked before commit.

`keep_local` keeps differing local content/settings; `prefer_backup` can replace unreferenced concept metadata and mutable learner/settings rows. Existing learner-progress merge rules still prefer greater review counts and more advanced attempt states before resolving ties by policy. Same-ID differing immutable questions, audit receipts and referenced concept rewrites are blocked for manual reconciliation. Content is never silently removed, including during restore. Repeated import of an unchanged package deduplicates by stable keys. Preview reports incoming/local counts, conflicts, chosen resolutions and missing dependencies.

Every apply first writes a full protective scoped backup when scoped data is being applied; legacy imports also protect newer auxiliary state when present. The bytes are read back, reparsed, checksum/schema/count validated, compared with the original snapshot, atomically renamed and reread **before any data mutation**. Backup failure aborts application. Content, settings, learner rows and portable audit rows commit in one SQLite transaction with integrity/reference checks; injected failures roll back all DB changes while retaining the recovery backup.

Legacy unscoped archives contain no batch state. Restoring one while current batches exist is explicitly blocked in preview/UI and under the write lock, preventing dangling or misleading batch progress; legacy merge remains available. Export a scoped full archive to restore complete current state.

### Validation receipts

* Complete offline run after legacy protection: **179 tests, 178 passed, one expected network-install skip**, `roadmap-offline-verified.log` (114.457 seconds); outbound sockets were blocked and the real DB fingerprint was checked. This includes fresh/legacy migration, approval and prerequisite gates, adaptive MCQ/written/application behavior, option snapshots, HTTP/MCP transport, portability and malicious ZIP/JSON checks. Provider URLs in test logs are MockTransport fixtures. The earlier integrated checkpoint was 177 tests with one expected skip (`roadmap-offline-final.log`).
* The final scoped tests also exercise all three scopes in ZIP and JSON, restore/merge deduplication, six atomic rollback combinations, persisted recovery-backup validation, missing-content warnings, immutable conflicts, stale/expired previews, credential exclusions, local provider-setting preservation and legacy batch protection. Follow-up counts are recorded separately below and overlap the integrated suite; do not sum runs.
* Final affected implementation check: **61 passed**, `roadmap-final-affected.log` (16 scoped tests plus existing backup/catalog/lean suites), with outbound sockets blocked. The preceding scoped-only checkpoint was **15 passed**, `roadmap-scoped-final.log`; it predates the additional legacy-batch regression.
* Final preview-policy clarification: **16 scoped tests passed**, `roadmap-scoped-verified.log` (20.454 seconds). Global warnings now contain only problems both policies block; policy-specific full-import conflicts appear under the selected policy, avoiding a misleading content-first warning when incoming content resolves the conflict.
* Final isolated 109-concept rollout and all three scope roundtrips/dedup checks: `roadmap-exercise.json`, with stdout in `roadmap-exercise-final.stdout.json`.
* Actual Orca browser on isolated **8801**: full and learner previews, selector links, explicit policy gating, restore confirmation, successful fixture restore with an automatic backup, 89 cross-PC missing-content warnings with Apply disabled, and mobile width **390/390** (no page overflow). Evidence: `roadmap-browser-preview.json`, `roadmap-browser-missing-content.json`, `roadmap-browser-mobile.json`. No inference control was used. The fixture server was stopped through its own shutdown endpoint.
* `node --check static/app.js` and `node --check static/curriculum.js` passed. A test-client lifecycle collision in the initial combined run was fixed in the new test fixture; the corrected integrated run passed.

Follow-up implementation changes: `backup.py`, `portable.py` (new), `reviewed_update.py`, `server.py`, `static/app.js`; added `verify_scoped.py`, `e2e_scoped_server.py`, `seeds/exercise_roadmap.py`, `seeds/review/build_remaining.py`, the two remaining-review JSON artifacts and the receipts above. No existing learner database or frozen seed was migrated or activated. Deployment/live application remains outside this task.
