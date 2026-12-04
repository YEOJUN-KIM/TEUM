# Phases 2/3 implementation results — 2026-12-03

Implemented explicit, bounded SIWC refill proposals, atomic reviewed import, curriculum management, and the phase 4 seed/export handoff contract. Automatic generation defaults off and no automatic executor, timer or background daemon exists. The remaining 80 actual concepts were not authored/generated.

## Preservation and scope

Before edits, Orca worker/agent listings showed no other in-progress worker in this checkout; prior study workers were settled. Existing phase-one, UI and SIWC work was extended in place without reverting it. No Git command, admin action, real credential operation, paid fallback, live inference, live database write or live server restart was performed.

The original ignored `data/catalog.seed.json` remains untouched. `seeds/catalog.v1.json` is an exact byte copy, SHA-256 `d8a52e063c96f0d81e82eb6d1461e3587124b4672ccd0e82533f307c2d3708b9`. The new seed directory is outside the existing ignore rules; `.gitignore` was not changed. The current seed still contains 20 original concepts/60 original questions. `seeds/plan.v2.json` reserves exactly 100 unique concept IDs, including 80 new IDs, and validates category totals and legacy identity preservation.

Schema 5 adds `content_proposals`; existing DB versions receive the established verified SQLite backup before additive initialization. Review receipt, content import and new card creation commit together. Existing questions remain immutable, study batches resume in their persisted order, and rejected/failed/unapproved candidates do not enter study/dictionary content.

## Implemented behavior

- Inert planner: category totals, learned/unseen/eligible counts, per-concept readiness/prerequisites, concept/category priorities and shortage indication.
- Defaults: eligible-unseen threshold 15, batch 20, auto off, 3 requests per KST day, 24,000 maximum output tokens/request. Limits are validated/persisted separately from the existing daily-new setting.
- Explicit user consent plus manual button is required for one SIWC call. Persisted reservations enforce the daily cap across concurrent callers, including failed requests. No retry or provider fallback exists. Generation usage has its own feature counter.
- Context uses at most 500 concepts and 100,000 prompt characters. Output is bounded by a token cap and 600,000 streamed bytes. The producer receives curriculum IDs/titles/categories/prerequisites and a single schema example, without personal answers or FSRS state.
- Proposals retain AI-unverified provenance. Model review/source claims are reset to pending. Strict package/nested/question/source validation, fresh stable IDs, merged prerequisite DAG validation, aliases and lexical semantic-proxy duplicate flags run before staging. Duplicate JSON keys/nonfinite constants fail closed.
- Preview shows theory, all question types, correct options, rubrics, prerequisites, aliases, raw JSON and candidate source metadata. Approval requires the exact preview digest, unchanged catalog digest, reviewer name, duplicate acknowledgment and source-review evidence for every URL. This evidence is a human assertion, not automatic verification.
- Full repository seed upload supports 100 concepts, up to 2,000,000 bytes. Unchanged existing IDs are compared exactly and removed from the proposal; changed existing IDs are refused. New records require review before the atomic import. A synthetic full-100 package proved 80 additions can be approved without rewriting legacy content.
- Desktop UI adds a separate curriculum view; existing study/problem/dictionary/history/evaluation/backup surfaces stay available. Sidebar concept count and generation usage label reflect imported content.

## Actual checks

| Check | Result |
| --- | --- |
| Initial catalog/refill suite | 29 passed, `phase2-tests.log` |
| Existing offline regression suite | 108 passed, `phase3-regression.log` |
| Expanded default offline suite | 120 passed, `phase3-final-regression.log` |
| Final refill checks, including two added migration/seed-plan cases | 14 passed, `phase3-final-refill.log` |
| Mock SIWC transport/parser compatibility cases | 9 passed, `phase3-siwc-transport.log` |
| Final raw-upload/strict API check | 1 passed, `phase3-api-final.log` |
| JavaScript syntax | app.js, learn.js, curriculum.js passed `node --check` |
| Repository seed validation | `catalogtool.py validate seeds/catalog.v1.json` passed |
| Plan identities/totals | 100 unique IDs, exactly 80 new, all category counts correct, all legacy IDs retained |

The expanded run and final refill run overlap; these are actual per-run counts, not an additive total. The final refill suite includes approval fault injection after content writes (full rollback), stale catalog refusal, daily caps, no-consent refusal, 429/malformed/incomplete/oversize responses with no retry, exact seed counts, v4→v5 backup preservation and strict API types. Tests use temporary DBs and synthetic content. Logs showing OpenAI-looking HTTP URLs come from `httpx.MockTransport`. The offline runner blocks outbound sockets and verifies live DB/WAL/SHM fingerprints before/after.

The first sandboxed test attempt failed because its temporary directories could not be opened by SQLite and cleanup returned access-denied. Tests were rerun outside that sandbox with the same temporary-DB isolation and network guard, and passed. No user data cleanup was attempted.

## Orca browser verification

Used a separate `e2e_refill_server.py` on loopback port 8797 with a throwaway DB, in-memory synthetic SIWC credentials and MockTransport. The live server was not restarted. Browser checks exercised study navigation, curriculum category inventory, consent, one generated candidate, AI-unverified preview with 5 duplicate flags, synthetic human review/source evidence, approval/import, reload, settings persistence and dynamic sidebar count. The test server was stopped after verification.

Observed final fixture state: 21 concepts, 1 imported proposal, threshold changed through the UI to 16, automatic mode false, executor `not_installed`, exactly 1 mock response and exactly 1 generation usage row (30 fixture tokens). Settings/navigation caused no extra inference. The existing first theory remained the original transaction lesson after reload. Console entries were empty; horizontal overflow was false at 1394px desktop and 390px narrow width. Retained evidence: `phase3-browser-final.json`, `phase3-curriculum-desktop.png`. Earlier full browser evidence is `phase3-browser.json`; all are local test artifacts.

## Remaining work and limits

The exact schema, all reserved IDs/category totals, seed workflow and scoped-export integration contract are in `docs/PHASE4_CONTRACT.md` and `seeds/plan.v2.json`. The next worker must author the 80 real additions into `seeds/catalog.v2.json`, validate them offline, and leave them pending until actual review. No real source claims have been verified.

Semantic duplicate screening is a normalized-text proxy rather than embeddings; it can miss paraphrases or overflag similar material. Reviewer identity/evidence is not authenticated. The provider may reject the output-cap parameter or fail to finish a large batch; this has only been tested with mocks and results in safe failure. A crashed generation reservation stays inert and is not retried. Stale proposals require a fresh preview; there is no edit/reject UI. Separate long-lived Store instances require reopening to see imports from another instance.

Full scoped export is still a future implementation. Existing learner ZIP/JSON backups do not preserve proposals, usage, curriculum priorities, batches/items or refill settings; verified SQLite migration backups preserve every table. Auto-refill opt-in is only stored design/configuration, with no execution installed. The owner must decide when to restart/deploy the updated application; no live activation was attempted here.

## Files changed or added

`catalog.py`, `store.py`, `siwc.py`, `server.py`, `refill.py`, `static/app.js`, `static/learn.js`, `static/index.html`, `static/style.css`, `static/curriculum.js`, `verify_refill.py`, `verify_ux_offline.py`, `e2e_refill_server.py`, `seeds/catalog.v1.json`, `seeds/plan.v2.json`, `seeds/README.md`, `docs/CONTENT_CATALOG.md`, `docs/PHASE4_CONTRACT.md`, and this report. Logs/screenshots/browser JSON listed above are local verification artifacts, not application content.
