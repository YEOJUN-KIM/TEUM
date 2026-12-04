# Phase 4 integration contract

> **Current superseding contract:** [PHASE4_REMEDIATION.md](PHASE4_REMEDIATION.md) documents the additive 109-concept v3 runtime seed, per-concept pending-seed approval, atomic audit/revision behavior and actual source-review scope. The historical v2 and bulk seed-approval statements below are superseded. No real DB activation or service restart was performed.

> **Update:** `seeds/catalog.v2.json` has since been authored and is now the runtime seed (user-authorized). See [PHASE4_SEED_V2.md](PHASE4_SEED_V2.md). Statements below that the 80 concepts are unauthored, or that `catalog.SEED` must not point at the 100-record package, describe the earlier handoff state.

This is a handoff specification. The 80 additional real concepts have **not** been authored or generated. No live inference, real source verification, credential access, live DB writes, Git operation, or live server restart was performed for phases 2/3.

## Versioned seed delivery

The runtime seed is now `seeds/catalog.v1.json`: an exact copy of the original `data/catalog.seed.json`, with the same `legacy-20` release/version and all original JSON values. The old file remains in place. `seeds/` is outside the `data/` ignore rule and no ignore exception or destructive move is needed.

The next author should create **`seeds/catalog.v2.json`**, following **`seeds/plan.v2.json`**. That plan fixes all 100 IDs, category totals, the 80 new IDs, authored order, and question-ID convention. It is a plan, not an importable content package. Existing IDs and payloads must remain exactly equal to v1; do not relabel the original legacy records approved. New material must be `pending`, with null reviewer/time and candidate sources marked `pending` until a real reviewer checks it.

| Category ID | Existing | New | Total |
| --- | ---: | ---: | ---: |
| Database | 4 | 11 | 15 |
| API | 2 | 10 | 12 |
| Web | 3 | 9 | 12 |
| Machine Learning | 3 | 9 | 12 |
| Security | 2 | 10 | 12 |
| Network | 2 | 8 | 10 |
| Algorithms | 2 | 10 | 12 |
| Tools | 1 | 7 | 8 |
| Concurrency | 1 | 6 | 7 |
| Total | 20 | 80 | 100 |

Use `schema_version: 1`, `release: "developer-core-100"`, `version: 1`. Filename v2 means the second repository seed, not version 2 of the existing `legacy-20` namespace. The top-level keys are exactly `schema_version, release, version, categories, concepts, questions`.

A category is exactly `{id: string, title: nonempty string}`. Copy the 9 v1 category rows.

Every concept has exactly:

```json
{
  "id": "sql-select",
  "category": "Database",
  "difficulty": 1,
  "order": 20,
  "prerequisites": [],
  "related_terms": [],
  "lesson": {"id":"sql-select","category":"Database","title":"...","note":"..."},
  "theory": {"summary":"...","purpose":"...","usage":"...","example":"...","caution":"...","easy":"..."},
  "meta": {"en":"...","abbr":[],"aliases":[],"added":"2026-12-03"},
  "sources": [{"title":"...","url":"https://...","authority":"primary","verification":"pending"}],
  "factual_review": {"status":"pending","reviewer":null,"reviewed_at":null}
}
```

The ellipses illustrate fields, not acceptable final content. IDs match `[A-Za-z0-9_.:-]{1,100}`. Difficulty is an integer 1..4, authored order an integer. Use the plan's flattened category/new-ID order starting at 20. Aliases/abbreviations/related terms are string arrays. All six theory fields and both lesson title/note are nonempty strings. `meta.added` is an ISO date. Sources use HTTPS and exactly the four shown fields. `lesson` can additionally carry the legacy compatibility fields `question, options, correct, explanation, written, application, rubric`; new records should omit those and use canonical questions. Unknown nested fields are rejected. The full merged prerequisite graph must be acyclic and reference existing/earlier planned concepts. Root concepts are allowed; no artificial chains just to satisfy a quota.

Every new concept requires exactly one question of each kind. Written/application questions have exactly `id, concept_id, kind, prompt, rubric, factual_review`, optionally a positive integer `revision`. MCQ additionally has `options, correct, explanation`. Question IDs are `<concept_id>:<kind>:v1`; kind is `mcq`, `written`, or `application`. `options` is at least two distinct nonempty strings and `correct` is a zero-based integer index (booleans rejected). Prompt, rubric and MCQ explanation are nonempty strings. Rubrics must explain the required reasoning and misconceptions, not merely say “correct answer.” Reviews begin pending as above. Preserve all original 60 question payloads and IDs, producing exactly 300 questions in the full seed.

Validation without learner writes:

```text
.venv\Scripts\python.exe catalogtool.py validate seeds/catalog.v2.json
```

In the curriculum UI, choose the full seed JSON and click **Seed 미리보기**. The endpoint accepts at most 2,000,000 bytes, compares retained existing IDs for exact equality, removes unchanged existing records from the proposal, assigns a separate `review-seed-<uuid>` import namespace, and stages only the 80 additions. Previewing never adds cards/content. Review all text, keys, rubrics, sources, prerequisites, and duplicate flags. Approval needs a reviewer name and 10..2000 characters of reviewer evidence **for every distinct source URL**. The checkbox is an explicit human assertion, not an automated fact check. Original legacy status and immutable questions remain unchanged.

Do not point runtime `catalog.SEED` at the 100-record package or import it into the live DB as part of authoring. Keep pending content inert until reviewed. Use a temporary `Store` DB to test the eventual full seed. Only the owner should decide when to deploy/restart and review/import actual material.

## Phase 2/3 API and persistence

The new schema version is **5**. Existing DB versions get the established verified SQLite backup before additive initialization; no existing learner row is rewritten. `content_proposals` stores `id, created, status, catalog_sha256, package, provenance, flags, review, error`. Statuses are `generating`, `pending`, `failed`, `imported`. A crash during generation can leave `generating`: it stays inert, consumes the day's reservation, and is never retried automatically. The original pending proposal is retained after import alongside its human review receipt; actual content tables contain the approved revision. Provenance records origin/provider/model/time and the original AI-unverified state.

`settings.content_refill` is independent of the existing daily-new setting. Defaults: `threshold=15`, `batch=20`, `auto_enabled=false`, `max_calls_per_day=3`, `max_output_tokens=24000`. Bounds: threshold 1..100, batch 1..20, calls/day 1..10, output tokens 1000..24000. Request reservations are counted by KST day, including failures, so concurrency cannot overspend the configured call count. Token upper bound is calls/day × output-token cap, not a claim of actual token usage. Actual provider-reported usage is under `usage_log.feature=content_generation`; missing token metadata is unavailable, never estimated.

| Endpoint | Contract |
| --- | --- |
| GET `/api/curriculum` | inert categories, concepts/readiness, eligible-unseen count, shortage, settings, recent proposal summaries, current catalog hash |
| POST `/api/curriculum/settings` | all five strictly typed fields; persists explicit future auto opt-in and limits; executes nothing |
| POST `/api/curriculum/priority` | `{target, priority}`; concept/category target, integer 0..100 |
| POST `/api/curriculum/generate` | `{request_id:"gen-<32 hex digits>",category,confirm:true}`; one SIWC request, no retry/fallback |
| POST `/api/curriculum/seed-preview` | full package JSON, bounded streaming read; no inference |
| GET `/api/curriculum/proposal/{id}` | full inert package, provenance, duplicate flags and canonical proposal digest |
| POST `/api/curriculum/approve` | `{request_id,sha256,reviewer,source_evidence:{url:evidence},acknowledge_flags:true,confirm:true}` |

Approval compares the exact preview digest and the entire persisted catalog hash, then imports all content, creates new cards, and marks the proposal imported in **one transaction**. A catalog change makes the old preview stale; upload/create a fresh proposal. No partial import occurs on validation/SQLite failure. Priorities, settings, study progress and a pending batch do not change the content hash. Existing persisted batch order stays unchanged.

Generation context is capped at 500 catalog concepts and 100,000 prompt characters, includes a single schema example plus IDs/titles/categories/prerequisite edges, and contains no learner answers, FSRS state or credentials. Output is capped at 600,000 streamed bytes plus `max_output_tokens`. Generated packages cannot change categories or collide with stored IDs. All model review/source claims are reset to pending. Duplicate JSON keys, nonfinite JSON constants, unknown fields, bad question keys/rubrics and invalid DAGs fail closed. A semantic-proxy flag is deterministic normalized-text similarity, **not embeddings or proof of semantic equivalence**; aliases are also checked. All flags need human attention.

The **auto executor is deliberately absent**, even after future opt-in. There is no timer or daemon. A future executor must honor explicit opt-in and the same persisted reservations/bounds, create proposals only, and still require review/approval. It must not turn ordinary study/dictionary requests into inference. Retrying a failed ID is prohibited; another deliberate click needs a fresh ID and consumes another reservation.

## Scoped export integration

The phase-one `study-scoped-export` contract in `CONTENT_CATALOG.md` remains the target; scoped export is not implemented here. For schema 5 full exports include `content_proposals` (pending and imported packages plus review/source evidence), `settings.content_refill`, `curriculum_priorities` and `usage_log` alongside all earlier content and learner tables. Preserve proposal import receipts and catalog hashes; never silently promote pending material. Content-only exports should carry imported content and its provenance/review evidence, with explicit handling of reviewer personal information; personal-only imports need exact content dependencies. Exclude credentials/auth tokens in every scope.

Existing ZIP/JSON learner backups still omit batches/items, usage, priorities and proposals, and do not preserve the refill setting. They are not a full database export. SQLite migration backups do preserve all tables. Do not claim that the existing backup UI implements full scoped export. The next implementation should validate all sections and cross references before writing, use a consistent snapshot and per-section hashes/counts, retain immutable question IDs and take a verified pre-change backup.

## Known limits

Human reviewer identity and source evidence are local assertions, not authenticated certification. No retrieval/source verification, embedding service, real provider compatibility test, paid fallback or automatic retry exists. The actual provider may reject the output-cap parameter or fail to finish a large 20-item batch; the app stops without import and the user can explicitly lower the batch. Separate already-open Store instances still require reopening to see another process's content imports. Duplicate screening can miss paraphrases or overflag similar teaching material. Proposals cannot currently be edited/rejected in the UI; stale/failed proposals remain visible as inert audit history.
