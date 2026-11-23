# 0009. Report accuracy on a held-out benchmark

- **Status:** Accepted. Changes what "published accuracy" means in [PRD](../PRD.md); the existing 15 repos stay as a regression gate.
- **Date:** 2026-11-23

## Context

The 15 benchmark repos score 100% precision and recall in every category. The engine was fixed on each of them until it did, so that number says the engine fits those repos, not how it does on a new one. Run on nine well-known apps outside the benchmark, engine 0.3.0 got the full route paths essentially right on three. Every label was written by an AI assistant, and two scoring rules are lenient: optional labels can be missed for free, and engine-marked dynamic routes cost no precision.

## Decision

Two sets, with different jobs:

| | Development | Held-out |
| --- | --- | --- |
| Where | `benchmark/repos.yaml`, `benchmark/ground-truth/` | `benchmark/held-out/` |
| Used for | Fixing the engine; CI gate on a 2 point drop | The published accuracy |
| Run | Every PR | Once per release, on a frozen engine commit |
| Looking at failures | Always | Only after the score is recorded |

The nine apps named in the 0.4.0 changelog, plus `documenso/documenso` and `getredash/redash`, have been inspected, so they can't enter the held-out set.

**Selection** is done by `benchmark/held-out/select_repos.py`, committed before it is run. Per framework, GitHub repos are walked in star order and the first three that pass every check are taken. The checks are text search on the clone, never Evident: uses the framework and a supported ORM, builds an app (at most three times), 10–150 source files, 8–80 route registrations, an open licence, small enough to clone. At most one repo per owner. Every rejection is logged with its reason in `selection.json`.

**Labelling** follows the [labelling guide](../labelling-guide.md) without running Evident. Routes, models and services are labelled for every repo; route→model edges for the first repo of each framework. Labels are committed before the engine is run on any held-out repo.

**Scoring** runs once on the frozen commit and records the result whatever it is. It reports, per category: micro precision and recall, a 95% interval (bootstrap over repos, because errors cluster by repo), the per-repo spread, and a **strict** score in which optional labels are required and dynamic predictions count. After scoring, a label may only change if it breaks the guide; each change is listed with its reason, and both scores are published.

**Afterwards**, a repo whose failures drove an engine fix moves to the development set and is replaced by the next repo in star order.

**Overfitting test:** development minus held-out. Target: held-out precision ≥ 90%, recall ≥ 85%, gap ≤ 5 points.

### Amendments (made before any held-out repo was scored)

- **Fastify:** no repo in the first 100 passed, mostly for want of a supported ORM. The ORM check is waived for Fastify only (`--no-orm fastify`), so its repos may have no models or edges. (The rerun was started before this amendment was committed, because a formatting hook rejected the commit; the rule did not change in between.)
- **Edge labels** go to the first repo of each framework that has models, because `golevelup/nestjs` has none.

### Second cycle (engine 0.5.0, frozen at `ae53693`)

Four repos drove fixes and moved to development: one each for Flask, FastAPI, NestJS and Express. `select_repos.py --replace` takes the next repo in star order that passes the same checks, and their route→model edges are labelled when they have models. The other 17 repos are unchanged and no fix was made against them, but their 0.4.0 misses have been read, so the four replacements are also reported separately as the only fully unseen part.

## Consequences

- The published number will be lower than 100% and believable, with the failures listed.
- **Cost:** about 21 repos to label per cycle, and a held-out repo is used up by looking at it.
- **Known weaknesses, stated wherever the number is:** the labeller is an AI assistant that also worked on the engine, so labels may share its blind spots until the owner reviews a random 20%; repos are small to medium, starred, and tagged with a framework topic; three repos per framework make per-adapter numbers rough.

## Alternatives considered

- **Keep adding repos to one set and fixing until it's 100%:** that is how the current number came about.
- **Cross-validation over one set:** the engine is rules written by people who have seen every repo, so no fold is unseen.
- **Runtime ground truth (start the app, list its routes):** more objective, but executes repo code, which rule 1 forbids.
