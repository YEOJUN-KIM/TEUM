# Phase 4: `seeds/catalog.v2.json` (developer-core-100)

> **Historical v2 delivery:** v2 remains frozen. The runtime now uses additive v3 (109 concepts), and pending concepts have an individual review/activation path. See [PHASE4_REMEDIATION.md](PHASE4_REMEDIATION.md) for current counts, source findings, explicit non-verification statements and tests.

The user authorized the initial 100-concept curriculum. This document records what was delivered, what was verified, and what was **not**.

## Contents

| Category | Existing (legacy-20) | New | Total | New questions (3/concept) |
| --- | ---: | ---: | ---: | ---: |
| Database | 4 | 11 | 15 | 33 |
| API | 2 | 10 | 12 | 30 |
| Web | 3 | 9 | 12 | 27 |
| Machine Learning | 3 | 9 | 12 | 27 |
| Security | 2 | 10 | 12 | 30 |
| Network | 2 | 8 | 10 | 24 |
| Algorithms | 2 | 10 | 12 | 30 |
| Tools | 1 | 7 | 8 | 21 |
| Concurrency | 1 | 6 | 7 | 18 |
| **Total** | **20** | **80** | **100** | **240** (+60 legacy = 300) |

* Categories and IDs are exactly those of `seeds/plan.v2.json` (the plan fixes nine categories; there are no separate OS, generative-AI or physical-AI categories in it, so none were invented). Existing 20 concept IDs, 60 question IDs and every legacy JSON value are byte-for-value identical to `seeds/catalog.v1.json`.
* New concepts: `order` 20..99 in the plan's flattened order; difficulty 1/2/3/4 = 15/38/25/2; 60 of 80 have prerequisites (80 edges, all pointing at existing or earlier planned IDs; the merged graph is a DAG).
* Every new concept has one MCQ (4 distinct options, correct slot balanced 20/20/20/20 deterministically), one written and one application question, each with its own substantive rubric (reasoning and misconceptions). Question IDs are `<concept>:<kind>:v1`.
* Korean text for summary/purpose/usage/example/caution/easy plus aliases and related terms. 87 source entries over 79 distinct URLs.

## Authoring/build

`seeds/authoring/<Category>.json` hold the new material (compact keys) and `seeds/build_v2.py` deterministically merges it with v1 into `seeds/catalog.v2.json` (offline; no model, network or DB). `verify_seed_v2.py` asserts the build equals the committed file. Edit authoring files and rebuild; do not hand-edit the generated JSON.

## Review and source status (important)

* All 80 new concepts and 240 questions are `factual_review.status = "pending"`, `reviewer = null`, `reviewed_at = null`. All 87 source entries are `verification = "pending"`.
* **Internal review only.** The content was written and consistency-checked by an AI worker (structure, schema, counts, rubric/option sanity, DAG). That is **not** factual verification by a human and **not** source verification. Nothing here claims otherwise.
* **Sources were not fetched or checked.** URLs are well-known primary documentation locations (MDN, RFCs, PostgreSQL/Python/scikit-learn/Git/OWASP/React docs) chosen from memory; they may have moved, and several give only topical (not claim-level) support. Titles carry no version claims. Known weak references: `least-privilege` cites only the OWASP Cheat Sheet Series index; `model-drift` cites scikit-learn's common-pitfalls page (not a drift reference); `api-idempotency-key` cites an IETF Internet-Draft (a draft, may change/expire); `linked-list`, `graph-traversal` cite Python `collections.deque` as an indirect reference; `api-versioning` cites MDN content negotiation. A human reviewer must replace or confirm these.
* No external/paid model, API or SIWC inference was used.

## Runtime behavior

* `catalog.SEED` now points at `seeds/catalog.v2.json`. Fresh installs import all 100 concepts/300 questions (`content_imports`: `developer-core-100` v1). Existing databases get an **additive** import on next open: new `content_imports` row, 80 concepts/240 questions inserted, legacy rows unchanged (`legacy-20` import row kept), no learner row rewritten, schema version unchanged so no extra backup is triggered. Reopening is idempotent.
* **Pending content is inert.** Learner-facing views (`catalog.views`) only contain `approved`/`legacy_unreviewed` concepts, so the 80 pending concepts get no study card and do not appear in the study catalog, dictionary, selection, batches or backups. `/api/curriculum` (`refill.inventory`) lists all 100 with `review_status` (`pending` ×80), `unseen=false`, `eligible=false`. Supporting code changes: `catalog.views/is_active`, `Store.import_content` (cards only for active concepts), `Store.set_curriculum_priority` (any concept ID), `refill.inventory` (tolerates concepts without cards), `backup.apply` (restore creates cards only for active concepts).
* Exact-value `catalog.v1.json` stays as the preserved legacy baseline; `data/catalog.seed.json` is untouched.

## Known limitation: no approval path for already-loaded pending seed concepts

The existing review flow (`refill.stage` → `approve`) imports **new** IDs only; it rejects IDs that already exist, and `import_package` forbids changing a stored question payload (immutable IDs). Because v2 now loads the 80 concepts as pending, there is currently **no UI/API to promote them** to `approved`. The owner must decide how to review and activate them (for example, a dedicated "approve existing pending concept" transaction that records reviewer/evidence per source and activates cards, or loading v2 only as a previewed proposal). Until then the 80 stay inert and the learner experience is unchanged (20 active concepts). This was deliberately not implemented here to avoid weakening the human-review contract.

## Verification performed (temporary DBs; real DB untouched)

* `catalogtool.py validate seeds/catalog.v2.json` → ok (100 concepts, 300 questions); v1 still validates.
* `verify_seed_v2.py` (10 tests): exact totals and plan IDs/orders, legacy equality, uniqueness, DAG, pending/unverified flags, one question per kind, distinct rubrics/prompts, MCQ shape, no verification claims in text, reproducible build, fresh-install import (100/300, inert), idempotent reopen, additive upgrade of a legacy-20 DB with synthetic learner history (learner tables and legacy content rows identical), and selection/adaptive question/priority/prerequisite-unlock behavior on a temp DB where the 80 are *hypothetically* marked approved (fixture only).
* Updated hard-coded 20-concept assertions in `verify_catalog.py` and `verify_refill.py` for the new seed; full regression (`verify`, `verify_catalog`, `verify_refill`, `verify_batch`, `verify_dictionary`, `verify_tutor`, `verify_ux`, `verify_extra`, `verify_backup`, `verify_theory`, `verify_instant`, `verify_portability`, `verify_siwc`, `verify_seed_v2`) passes.
* Browser check on a temporary DB (`e2e_server.py`, port 8795): curriculum view shows 100 concepts (API 12, Algorithms 12, Concurrency 7, Database 15, ML 12, Network 10, Security 12, Tools 8, Web 12) with 14 eligible new concepts; `/api/catalog` and the dictionary stay at 20 active concepts.
* Not done: real DB migration, live app restart, human factual or source review.
