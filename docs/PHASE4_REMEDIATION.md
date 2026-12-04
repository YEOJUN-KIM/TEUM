# Phase 4 foundations and individual seed review

Current deliverable: **109 concepts, 327 initial questions, 12 categories** in `seeds/catalog.v3.json`, release `developer-foundations-109` version 1. The frozen v2 seed and plan remain intact. This document supersedes earlier statements that v2 is the runtime seed or that loaded pending seeds cannot be approved.

## Coverage and preservation

The original 20 concepts and 60 questions retain every JSON value. All original 80 additions and 240 questions also retain their existing IDs, content, prerequisites and pending flags. Nine concepts add foundations without repurposing a potentially installed ID:

| Area | New stable IDs | Concepts | Questions |
| --- | --- | ---: | ---: |
| Operating Systems | `os-process`, `os-virtual-memory`, `os-files` | 3 | 9 |
| Generative AI | `genai-subword`, `genai-transformer`, `genai-rag` | 3 | 9 |
| Physical AI | `physical-feedback`, `physical-frames`, `physical-sim2real` | 3 | 9 |

These are introductory foundations, not exhaustive courses. Existing concurrency and ML concepts complement them. RAG covers grounding limitations; feedback covers sensors and actuators; physical frames and sim-to-real introduce spatial reasoning and transfer limits.

**Why 109 rather than 100:** v2 was already a runtime seed, and this phase cannot assume its pending IDs are unreferenced in every installation. Removing/relabeling nine concepts to meet a count would risk existing content and references. No replacement of the pending 80 was justified. Additional coverage is safer than silently removing IDs.

`seeds/build_v3.py` builds v3 from the unchanged v2 package offline. `catalog.install_seed` adds absent IDs only, preserves existing concept/category/question payloads, retains old import receipts, and fingerprints the full seed under the new release. It deliberately does not supply missing seed questions to an existing locally revised concept. A repeat install is inert. Store initialization creates cards only for active concepts; all 89 new concepts remain pending, so a fresh temporary database still exposes only 20 learner concepts/cards. A database whose owner previously activated content retains that content on reopen.

No real learner DB was opened through Store, migrated, imported, approved or restarted in this phase. Testguard checked the real DB and sidecar byte hashes and timestamps during tests. Existing uncommitted files were edited narrowly; there were no Git, administrative, force-kill or explicit cleanup commands. Test frameworks used disposable fixture DBs and their normal temporary-file cleanup.

## Individual review and activation

In **커리큘럼 → 개념별 준비도·선수 개념·우선순위**, a pending concept now has **개별 검토**. It displays the exact concept, source metadata, all three original questions/answers/rubrics and preview hash. Reviewers must enter their identity, concept evidence, separate evidence and check time for every source URL, and separate evidence for every exact question ID. Each source checkbox is independent. Confirmation approves that one concept only; fields are never prefilled with verification claims.

The API is:

* `GET /api/curriculum/seed-review/{concept_id}`: consistent read-only preview with `sha256` and catalog hash.
* `POST /api/curriculum/seed-review/{concept_id}/activate`: exact arguments below, strict boolean `confirm`, no bulk list.

```json
{
  "sha256": "<exact returned preview hash>",
  "reviewer": "<actual reviewer>",
  "concept_evidence": "<30..4000 characters comparing theory, example, caveats and prerequisites>",
  "source_reviews": {
    "https://<exact candidate URL>": {
      "status": "checked",
      "checked_at": "<actual ISO timestamp with timezone, not in the future>",
      "evidence": "<30..4000 characters: exact source location, supported claims and limitations>"
    }
  },
  "question_reviews": {
    "<exact question ID for each of the three kinds>": "<30..4000 characters reviewing prompt, answer, distractors and rubric>"
  },
  "confirm": true
}
```

This is an argument schema, not an approval receipt. Placeholders must never be submitted as purported evidence. Identity/evidence are local reviewer assertions, not authenticated certification or an automatic source checker. Knowing a URL or receiving HTTP 200 does not justify checking it as reviewed.

An explicit local CLI also exists: `python seedreview.py preview <concept_id> --db <existing-offline-copy.sqlite3>` opens SQLite read-only without Store initialization. `python seedreview.py activate <concept_id> --db <offline-copy.sqlite3> --review <actual-review.json>` requires the same arguments. Activation initializes Store for the explicitly supplied target, so it is a write operation; no such command was run on a real learner database here.

Under `BEGIN IMMEDIATE`, activation validates the current exact preview/catalog hash, pending status, nonlegacy identity, exactly three pending question kinds, complete source/question evidence and timestamps, and **already active prerequisites**. It rejects any unexpected learner reference in cards, attempts, theory views, batch items or tutor notes. Study selection still separately requires learned prerequisites at level 3; approval does not bypass that readiness gate.

Activation marks only the selected concept approved, creates approved `:v2` question revisions (original `:v1` question payloads remain untouched), inserts its first card, stores the revision/import receipt, and writes a `seed_reviews` audit row containing original preview, approved package, reviewer/source/question evidence, question revision map, and before/after catalog hashes **in one transaction**. Failure rolls all of these back. Reopening preserves approved content; duplicate activation is rejected. The original pending questions remain inert historical records. Thus question count increases by three per later activation; 327 is the initial pending-seed count.

The old proposal endpoint **rejects blanket approval of repository seeds**. Existing generated-proposal behavior remains separate. Seed upload previews are inert; loaded pending content uses individual review. There is no inferred factual approval in initialization, browsing, building or report generation.

## Source/content review evidence

* [Per-concept ledger](phase4-concept-source-review.json): one row for every concept, exact payload hash, candidate URLs, actual retrieval status, browser inspection scope, findings and explicit hold decision.
* [Direct retrieval receipts](phase4-source-retrieval.json): 88 distinct candidate URLs across the 89 additions, **74 retrieved / 14 failed**. Bodies were bounded, hashed and discarded; titles, redirects, truncation and errors remain. This checks availability only. The failed direct requests include local TLS trust errors and HTTP errors; TLS verification was not disabled.
* Public browsing separately inspected 16 concepts' relevant pages/sections. This includes four research abstracts that failed direct TLS retrieval, three OSTEP chapter text extractions, two Modern Robotics transcripts, PostgreSQL SELECT/constraints, Git merge flags, OWASP Authorization, scikit-learn common pitfalls and the IETF draft status. The ROS tutorial attempt failed and was not used as a verified source. Paper abstracts are not full-paper reviews; extracted PDF text is not diagram verification.
* Legacy 20 were preserved, not re-certified. Existing 80 received summary/source-risk screening and availability checks; **complete independent lesson/question/rubric verification is outstanding**. Newly authored nine received author-worker internal checks against the stated primary-source scope, not independent review.

The ledger flags specific corrections before approval: SELECT read-only wording, nullable foreign keys/UNIQUE semantics, Git merge flags, indirect algorithm sources, drift reference mismatch, community cppreference primary-authority labeling, NAT versus port translation, and other scope limitations. The idempotency-key reference was actually checked as active Internet-Draft -09 dated 2026-11-21, **not** an RFC. The OWASP index and MDN content-negotiation links remain inadequate direct support for their concepts. These frozen v2 issues were **not** silently edited over potentially installed content. Corrected reviewed content revisions need an explicitly reviewed update workflow; the new activation path deliberately cannot rewrite lesson/question text.

**Actual activations: 0. Independently verified new concepts: 0. Pending: 89.** Source retrieval and limited AI self-review are not sufficient to claim an independent factual pass. Independent Claude review is the next gate; it should review content findings and code before any owner deployment or activation.

## Audit portability limitation

SQLite backups preserve `seed_reviews` along with all other tables. The existing learner ZIP/JSON export still is not a complete database export: it omits proposal receipts, priorities, usage and the new seed-review audit table. It may carry imported content through `content_extension`, but this is not equivalent to carrying its factual-review provenance. No full-export claim is made here. Keep SQLite backups when transporting audit history; scoped export integration remains an existing next-phase requirement.

## Service ownership and validation

Orca worker inventory showed this task as the only in-progress worker attached to this workspace; an unrelated unverifiable historical entry had no workspace. Port **8795** is listening under PID **34332**, command `D:\SourceBank\Study_Poc\.venv\Scripts\python.exe e2e_server.py 8795`, parent PID 13320. That establishes a test-server command, not reliable worker ownership. `e2e_server.py` exposes no graceful shutdown endpoint. No stop signal, termination or live restart was attempted; the coordinator/owner must handle it if needed.

Validation used temporary databases only:

* 48 seed-v2, seed-review, catalog and refill tests passed at the integration checkpoint.
* Final affected seed-review, frozen-v2, catalog and refill suites passed together: **50 tests**, including strict API confirmation, read-only CLI preview and disabled blanket repository-seed approval. An initial combined run exposed duplicate process-wide MCP lifespan startup in the new test fixture; the route test now avoids starting that shared lifespan and the combined suite passes.
* Broader offline regressions: 125 tests passed (one existing skip), with mock SIWC/provider transport and no live inference.
* `node --check static/curriculum.js` passed. No browser session or live service deployment was needed or performed.

Logs: `phase4-remediation-tests.log`, `phase4-review-final.log`, `phase4-remediation-offline.log`. The Windows sandbox initially prevented SQLite from reopening newly created temporary directories; rerunning isolated tests outside that filesystem sandbox passed. Direct source checks were explicitly rerun with authorized network access, without disabling TLS checks.
