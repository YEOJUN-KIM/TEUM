# Question-intent mix candidate (isolated; not integrated)

Base: Study_Poc main b56beab. Candidate dir: this folder. Original, real DB and server untouched.

## Findings (original)
- Served question *kind* is a format ladder only: level<=2 -> mcq, 3 -> written, 4 -> application (catalog.adaptive_kind),
  at 3 call sites (next_question, problem_state, extra pool). Nothing models what a question *asks*.
- Theory "understood / not understood" never produces a graded attempt -> never changes cards.level/FSRS, so it is not
  mastery evidence. cards.level is the last grade (new card = 1; a correct MCQ = 3, wrong = 1; MCQ can never give 4).
- Existing `mcq` slot mixes meanings: of 109 MCQ concepts, 68 ask concept/definition/fact, 22 ask principle/comparison/
  trade-off, 19 are scenario ("situational") questions. written is always explain-purpose/difference, application is
  always a scenario. Of the 20 active legacy concepts only 5 have a concept-form MCQ (react-state, rest, password-hashing,
  big-o, git-branch).

## Design (minimal)
- `app/intent.py` (pure): intent per question from `seeds/review/question-intent.v1.json` (mcq by concept lineage,
  written=understanding, application=practical, `by_question` override). Tiers none/low/mid/high from graded attempts +
  FSRS card; ratios 100/0/0, 70/25/5, 40/40/20, 20/35/45. Deterministic draw keyed by (concept, reviews, last_review).
- `store.py`: `_pick()` replaces `adaptive_kind` at the 3 sites; format inside an intent follows level
  (open-ended understanding at level>=3, application at level>=4, else autograded MCQ). Explicit practice `kind` and
  extra "applied" mode behave as before. Attempt rows/schema/FSRS/grading/backup are unchanged; the question is frozen at
  attempt creation exactly as before (resume returns the stored attempt).
- First learning (reviews==0) is concept-only. A concept with no concept-form question is held (`_unseen`, `_candidate`,
  problem queue skip it; `counts.content_needed`), never quizzed with a scenario. Reviewed cards with a supply gap use the
  existing question and are flagged (`_pick()['fallback']`, `intent_report()`).
- `STUDY_INTENT_GAP_POLICY=serve_existing` is an explicit, temporary rollout switch (default `hold`).

## Content
`seeds/review/concept-mcq-candidates.v1.json`: 15 pending concept-form MCQ drafts for the active legacy gap concepts +
26 more concepts listed with proposed focus. Pending = never served; needs human fact approval.

## Concept-form supplement (41 candidates, formal path; still inert)
- `app/seeds/review/concept-mcq-candidates.v2.json` holds all 41 concept-form MCQs (15 reviewed v1 drafts, 6 with documented
  option edits, + 26 new definition/purpose/feature questions). v1 file is kept unchanged. Together with the 68 existing
  concept-form MCQs this covers all 109 concepts. Each candidate carries an official-source URL, the claim to verify,
  the automated fetch result (keyword presence only, not human verification), a duplicate check and a content sha256.
- `app/concept_supply.py` (`status` / `preview` / `activate`): candidates are never put in the DB; `activate` needs a local
  reviewer, `confirm:true`, specific evidence and the exact preview sha256, then adds one NEW approved row
  `<concept>:mcq:concept-v1` + a `seed_reviews` receipt (`external_sources_checked:false`). No schema/engine change.
  The concept itself must already be approved/legacy (fresh install: seedreview first).
- Minimal engine touches: `intent.intent_of` classifies `:mcq:concept-v<N>` as `concept`; `catalog.serving_rank` keeps the
  main MCQ lineage as the default for explicit practice / lesson view (a supplement is reachable only via the intent mix).
- Review artefacts: `docs/concept-mcq-approval-packet.md` (exact text, sources, hashes, checklist) and
  `docs/intent-tag-review.json` (all 109 tags reviewed; 10 concept-tagged items are borderline, none re-tagged).
- Tests: `tests/verify_concept_supply.py` (synthetic DBs only).
