# Repository content seeds

The current lean review/update, reusable answer pool and licensed-question import workflow is documented in [LEAN_CONTENT_WORKFLOW.md](../../docs/LEAN_CONTENT_WORKFLOW.md). Frozen v1/v2/v3 seeds remain unchanged; prepared corrections are applied explicitly to an offline pending catalog using new question revisions.

> **Current:** runtime is `catalog.v3.json` (`developer-foundations-109`, 109 concepts / 327 questions). It preserves v1 and v2 payloads and adds nine pending OS, generative-AI and physical-AI foundations. See [current review/activation contract](../../docs/PHASE4_REMEDIATION.md). Earlier runtime statements below are historical; repository seed proposals can no longer be blanket approved.

`catalog.v1.json` is the runtime seed: the original 20 concepts and 60 questions, copied unchanged from the ignored `data/catalog.seed.json`. The original remains in place; this directory is trackable under the repository's current ignore rules.

`plan.v2.json` reserves the next full seed's 100 concept IDs and category totals. It contains no new teaching material and cannot be imported. The next worker should create `catalog.v2.json` according to [the exact seed/review contract](../../docs/PHASE4_CONTRACT.md), preserving every original concept/question value. New content starts pending and is reviewed through the curriculum UI before import.

Validate an actual package without opening learner storage:

```text
.venv\Scripts\python.exe tools\catalogtool.py validate app/seeds/catalog.v1.json
```

## v2 (developer-core-100)

`catalog.v2.json` is now the runtime seed (`catalog.SEED`): the 20 legacy concepts unchanged plus 80 new **pending, source-unverified** concepts. It is generated from `authoring/*.json` by `tools/seeds/build_v2.py`; see [PHASE4_SEED_V2.md](../../docs/PHASE4_SEED_V2.md) for counts, review status and limits.
