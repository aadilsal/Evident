# PR benchmark

Measures how well `evident diff` understands a code change: what changed, what it reaches, and what it couldn't see. It grows during development, so every engine change can be judged against it.

## Layout

```
benchmark/
  repos.yaml                 pinned repos (existing)
  prs.yaml                   one entry per change: repo, base sha, head sha, why it was picked
  prs/<id>/
    changed.yaml             changed files and symbols, checked by hand against the diff
    impacted.yaml            routes, models and services the change really reaches, each with the path a human traced
    outcome.yaml             what happened after merge: revert, follow-up fix, linked incident, or none
  failure-taxonomy.md        how every miss is classified (A–G, L)
  results/                   scores per engine version (existing)
```

## Selection rule

Fixed before looking at any engine output:

1. Repos: those already in `repos.yaml` or `held-out/repos.yaml` (supported stacks, labelled ground truth to build on).
2. Changes: merged PRs, newest first, that touch at least one source file Evident parses. Skip PRs that only change docs, lockfiles, CI or formatting.
3. Mix, across the set: at least a quarter touch a model or migration, at least a quarter touch a route or handler, at least a quarter touch shared code that no route calls directly (a utility, a service, a config module).
4. Repos without PRs (solo projects): use a commit range that forms one logical change, and set `number: null`.
5. Target 20–50 changes. Record why each was picked in `picked`.

## Labelling

Rules in [docs/benchmark-methodology.md](../../docs/benchmark-methodology.md) §4: labels are written from the diff and the source at the head commit, committed **before** `evident diff` runs on the PR. Ids follow Evident's naming convention (`route:METHOD /path` with `:param`; `sym:<file>#<Qualified.name>`).

```yaml
# changed.yaml
tier: easy | medium | hard        # from the diff, before any run
changed:
  - id: sym:shop/payment.py#PaymentService.process_payment
    file: shop/payment.py
    line: 17
removed:
  - id: sym:shop/plugins.py#legacy_fee

# impacted.yaml (scored)
affected:
  - id: sym:shop/checkout.py#checkout
    reason: calls the changed method
    path: [shop/checkout.py:7]                       # hop evidence, outermost first
  - id: route:POST /checkout
    reason: handler checkout_route calls checkout
    path: [shop/api.py:9, shop/api.py:11, shop/checkout.py:7]
unknowable:                                          # impact the labeller can't trace statically
  - what: plugins registered by name at startup
    reason: dynamic registration

# outcome.yaml
outcome: unknown | revert | follow-up-fix
evidence: <commit sha or note>
```

`affected` lists what can observe a behaviour change: callers up to four hops and the routes above them, plus anything reached through runtime wiring (DI, events, framework conventions) the labeller can trace by reading. Those are what the benchmark exists to catch. Code that only *uses* what the change uses (its callees, models) isn't impact.

## Metrics

| Metric | Meaning |
| --- | --- |
| Symbol discovery | Labelled changed symbols that are in the symbol inventory (found at all) |
| Detected changes | Changed symbols Evident mapped / labelled changed symbols |
| Symbol resolution | Labelled call/import relationships between changed and affected symbols that Evident has as edges (step 2B) |
| Impact precision / recall | Reported impacted routes, models and services vs `impacted.yaml` |
| Missed dependencies | Labelled impacts not reported, each classified with the [failure taxonomy](../failure-taxonomy.md) |
| False positives | Reported impacts or findings the labels say are wrong (class F) |
| Unknowns | Changes Evident marked as not analysed. Counted separately: an honest unknown isn't a miss, but too many make the tool useless |
| Level vs outcome | Risk level against `outcome.yaml`, once enough outcomes are known (Phase 2) |

**Human baseline:** an engineer new to the repo labels 5 of the changes with 30 minutes each, scored with the same metrics. The bar for Evident is to beat that.

Scoring is `evident.bench.score_pr(diff_json, impacted)`: impact recall, impact precision (high and medium claims only), path quality and unknown rate, as defined in [docs/impact-taxonomy.md](../../docs/impact-taxonomy.md). Label `impacted.yaml` as `affected: [{id, path: [file:line, ...]}]` with ids as `evident diff --json` writes them. CI gate (once PRs are labelled): no metric drops more than 2 points.
