# Phase 1: durable curriculum and adaptive selection

**Current extension:** phases 2/3 now add explicit reviewed refill and curriculum management. See [the phase 4 integration contract](PHASE4_CONTRACT.md) for schema 5, current endpoints, limits, seed paths, review workflow and remaining export limitations. The phase-one scope and deferred-feature statements below describe the original phase-one boundary.

## Scope and runtime boundary

This phase contains the current **20 concepts and 60 original questions**, not a new 100-concept curriculum or a live generation service. There is no new model call, refill timer, external search, or automatic source verification. Today still shows theory, Problems starts/resumes quizzes and reviews, and Dictionary browses content independently. No static UI assets were changed.

The live server was not restarted and its real database was not opened for development writes. These Python changes take effect when the owner next restarts the service. That future first learner-store initialization performs the v4 migration and writes a verified backup first. Dictionary-only requests read existing content through SQLite `mode=ro`, falling back to the repo seed when the catalog has not yet been initialized; they never initialize or migrate learner storage.

## Storage and identity

`data/catalog.seed.json` is the versioned, editable source package. `content.py` exposes compatibility views for older imports. Store instances obtain their curriculum from their own SQLite database rather than process-global mutable content. Editing or adding content requires a JSON package, not Python changes. The legacy `curriculum.py` remains untouched as historical source; it is no longer the runtime catalog.

SQLite `user_version=4` adds these tables:

| Table | Key / purpose |
| --- | --- |
| `content_categories` | stable category ID and JSON payload |
| `content_concepts` | stable concept ID, current authored payload |
| `content_revisions` | `(concept_id, release, version)`; retained concept revisions |
| `content_questions` | stable question ID, concept ID, type, immutable payload |
| `content_prerequisites` | `(concept_id, prerequisite_id)` with active flag; removed edges are retained as inactive |
| `content_imports` | `(release, version)` and canonical SHA-256 receipt |
| `curriculum_priorities` | concept/category target, priority 0–100 |

`attempts.question_id` is a nullable additive column. Existing attempts are never rewritten to populate it. Their frozen legacy question is resolved as `<concept_id>:<kind>:v1`, while their original question text, answer, FSRS JSON/log, grade, timestamps, provenance and attempt ID remain unchanged. New attempts persist an exact question ID; resuming and grading use that immutable question's options, answer and rubric even after newer questions arrive. The old MC grading cap remains level 3: MC-only performance cannot produce level 4.

Concept IDs denote the same concept forever. Never reuse an ID for a different meaning, rename a historical ID, or remove a concept referenced by history. Corrections to concept explanation/metadata create a retained concept revision. **Any question payload change, including review metadata, requires a new question ID.** An optional positive integer `revision` chooses newer approved questions numerically; ties use stable question ID ordering. Imported older questions remain resolvable indefinitely.

The migration uses SQLite's backup API, verifies backup `integrity_check`, schema version and every existing table's row count before any schema alteration, then performs additive schema creation, nullable-column addition, seed import and version bump in a transaction. A failed import rolls back that transaction. Schema versions newer than this app are refused. Existing cards, attempts, batches/items, theory views, extra sessions, settings, tutor notes and usage rows are not replaced. `INSERT OR IGNORE` only creates cards for newly introduced concepts. Fresh DBs need no pre-migration backup; successful v4 startup does not create repeated backups.

## Package schema v1

The top-level keys are exactly `schema_version`, `release`, `version`, `categories`, `concepts`, and `questions`. `schema_version` is 1. `release` is a stable namespace; `version` is a positive monotonically increasing integer within it. Arrays contain unique stable IDs. Reimporting identical canonical content for an existing release/version is a no-op; different bytes under the same identity and version rollbacks are rejected. Packages are additive against the stored union: they may contain only new/updated records, but may not silently overwrite question IDs.

A category is `{id, title}`. Existing category IDs are Database, API, Web, Machine Learning, Security, Network, Algorithms, Tools and Concurrency; additions need no code change.

A concept has exactly these fields:

- `id`, `category`, `difficulty` (integer 1–4), `order` (stable authored integer).
- `prerequisites`: unique existing concept IDs. Self edges, missing references and cycles across the **whole merged graph** are rejected.
- `related_terms`: a string array for aliases, abbreviations and search-adjacent vocabulary.
- `lesson`: compatibility data, with matching ID/category, title and note.
- `theory`: nonempty summary, purpose, usage, example, caution and easy explanation.
- `meta`: dictionary metadata (English name, abbreviations, aliases and added date).
- `sources`: at least one primary authoritative reference with `title`, HTTPS `url`, `authority="primary"`, and `verification="pending"|"verified"`.
- `factual_review`: `{status, reviewer, reviewed_at}`. Status is draft, pending, approved, rejected, or legacy_unreviewed. Approval requires reviewer, reviewed timestamp and verified sources.

A question requires `id`, `concept_id`, `kind`, `prompt`, `rubric`, and `factual_review`; optional `revision` is a positive integer. Kind is `mcq`, `written`, or `application`. MC additionally requires unique nonempty `options`, an in-range integer `correct`, and `explanation`. Every concept must have all three types. Active concepts must have eligible reviewed questions in all three types. Unknown package/concept/question fields, duplicate IDs, wrong types, broken references, missing text/rubrics and malformed source/review data are rejected before writes.

**Legacy review status is honest, not certification.** The 20 original concept IDs and their v1 questions are explicitly grandfathered as `legacy_unreviewed` to preserve the current curriculum. Their source links are broad candidate references marked pending; no factual audit or source verification was performed in this phase. A new ID cannot use that status. New generated material must pass review and source verification before becoming eligible. Import validation checks metadata and structure; it cannot determine factual truth or authenticate a claimed human reviewer. The local import API is a trusted-author boundary, not an untrusted public generation endpoint.

## Deterministic daily and review policy

The default daily target remains five, capped by the existing daily-new setting and five-item batch maximum. A smaller eligible pool creates a smaller batch, rather than inventing content or relaxing prerequisites. One persisted batch is created per KST day. Incomplete batches resume across days/restarts before another batch is created; their persisted concept order does not change when priorities or content change.

New-concept candidates exclude previously learned/theory-completed concepts and reviewed cards. Legacy open/pending questions remain attached to their concept when it enters a first theory batch; the quiz gate resumes their exact attempt instead of creating another. Draft/pending/rejected content is not selected. Every prerequisite must already be learned and at understanding level 3 or 4. Same-day picks cannot unlock one another. Readiness is the minimum prerequisite level, or for roots the highest learned level with a baseline of 3. Difficulty may not exceed readiness; thus level-4 roots become eligible after a learned level-4 concept exists. Eligible concepts sort by:

1. Explicit concept priority, otherwise category priority, descending.
2. Readiness descending, then difficulty ascending.
3. Authored order and stable concept ID ascending.

Set priorities with `Store.set_curriculum_priority(target, integer_0_to_100)`. There is no model call or random sampling. Pure `catalog.select_new` calculates eligibility/order; Store persists the selected batch. Default first-day ordering still preserves the original five IDs.

Review uses existing deterministic FSRS cards and due dates, learned concepts only, excluding open attempts and concepts in active batches. Due ties use concept ID. Automatic review chooses MC for levels 1–2, written for level 3, and application for level 4. New batch quizzes also use that mapping. Explicit extra/applied practice preserves its existing quotas and no-repeat policy; extra review starts with the adaptive type and can use another unused type when today's preferred type was already used. Existing open questions resume without conversion. Grading and FSRS scheduling were not replaced.

## Local author workflow

Validate without opening learner storage:

```text
.venv\Scripts\python.exe catalogtool.py validate data/catalog.seed.json
```

An additive proposal can be validated against an explicitly named offline DB:

```text
.venv\Scripts\python.exe catalogtool.py validate proposal.json --db data/offline-copy.sqlite3
.venv\Scripts\python.exe catalogtool.py import proposal.json --db data/offline-copy.sqlite3
```

Import has no implicit DB target. These are author tools, not UI flows. For a repo-seed update, keep all historical IDs and immutable question payloads, add records/new question revisions, and increment the release version. Startup imports the package idempotently. `Store.import_content(package)` is the same transactional boundary used by the CLI. A running Store refreshes its views after its own import; separate long-lived Store instances require reopening to observe another process's import. Concurrent background import/invalidation is not built in phase 1.

## Generation and refill extension contract (design only)

A future producer receives a bounded request envelope:

```json
{
  "contract": "study-content-generation/v1",
  "request_id": "stable-idempotency-id",
  "catalog_sha256": "hash-of-canonical-content-snapshot",
  "targets": [{"concept_id": "existing-id", "kinds": ["written", "application"], "count_per_kind": 2}],
  "limits": {"max_questions": 4, "max_model_calls": 1},
  "allowed_source_urls": ["https://authoritative.example/reference"],
  "output_schema": "content-package/v1",
  "initial_review_status": "pending"
}
```

The producer returns a versioned package with fresh IDs plus provenance keyed by request ID (provider/model, source passages, generation timestamp and reviewer evidence). A proposal is inert until structural validation, deduplication, factual/source review and approval. Provider adapters must never alter cards/FSRS, choose the daily curriculum, overwrite historical IDs, or mark their own output approved. Source retrieval and generated text are untrusted data. Store imports only the reviewed resulting package.

A future local refill planner receives a catalog snapshot, approved question inventory, used question IDs, target stock per concept/type and an explicit generation budget. It returns `ready`, `deficits`, `blocked_prerequisites`, and `review_pending`, plus an optional request envelope. It must be deterministic and make zero inference calls. The UI can surface a shortage; only a separately authorized executor may invoke a producer. Retries reuse request IDs; imports use release/version digests. Exhaustion never substitutes unreviewed material or changes an existing batch. Scheduling, generation execution, stock rotation and semantic duplicate detection are deferred.

## Export extension contract and current compatibility

The existing schema 1–3 learner archives remain accepted. Schema 4 archives preserve the existing learner export layout and add `content_extension` only when the persisted catalog differs from the seed or nonlegacy question references are required. It contains a validated catalog snapshot and attempt-to-question reference map, covered by the archive checksum. Dynamic concepts and immutable question revisions therefore round-trip. Import verifies question reference concept/type/prompt, retains local historical content IDs, and refreshes Store views after commit. CSV/Markdown resolve dynamic titles from the embedded catalog. Existing backup behavior and conflict-policy UI remain in place.

The future portable scoped-export envelope is **specified, not implemented** in phase 1:

| Scope | Required contents | Deliberately excluded |
| --- | --- | --- |
| `content` | categories, concepts/revisions, questions, prerequisite graph, import receipts, source/review/provenance metadata | all personal study data |
| `personal` | cards/FSRS, complete attempts with question refs, theory views, batches/items, settings/priorities, extra sessions, notes, usage; required content IDs/checksums | provider secrets and auth tokens |
| `full` | content + personal in one consistent SQLite read snapshot, cross-reference validation, scoped per-section hashes and counts | provider secrets and auth tokens |

Envelope fields: `format="study-scoped-export"`, `format_version=1`, `scope`, `schema_version`, `created`, `content_sha256`, section `counts`, section `sha256`, and `data`. Full import must validate all sections before writes, take a verified pre-change backup, preserve stable IDs and report conflicts before replacement. Personal-only import must refuse missing content dependencies, rather than silently remap IDs. Unknown future versions must fail clearly. The current legacy backup is **not** a full export: it still omits batches/items, usage and curriculum priorities. SQLite migration backups do include every table. Implementing the full scoped format/UI is a later phase.

## Verification and limitations

`verify_catalog.py` adds temporary-DB tests for fresh seed/idempotence, durable JSON additions, invalid package rollback, global graph cycles, question-ID immutability/revision grading, readiness/priorities, incomplete/resumed batches, learned/due adaptive review, v3 migration/history preservation and verified backup, migration rollback, dynamic archive compatibility, and dictionary/local-tutor integration. Earlier v1/v2 migration, FSRS/concurrency, legacy backup/merge, tutor/usage and UI behavior checks remain in the offline runner.

`verify_ux_offline.py` imports testguard before server/store, blocks every non-loopback socket connect/connect_ex, and uses mocked tutor transport with synthetic credentials. HTTP-looking OpenAI URLs in test logs are MockTransport fixtures, not external calls. Real DB/WAL/SHM fingerprints are checked. No live browser/restart, real inference, credential/admin operation, Git command, or user-file deletion is part of this phase. Temporary test fixtures are cleaned by the existing test harness. See the final phase-one verification report for actual counts and results.
