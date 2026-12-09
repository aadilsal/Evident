# 0011. Report risk levels and evidence coverage, not a confidence percentage

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

A PR analysis needs a headline. The obvious one is a score such as "Merge confidence: 87%". Nothing would back that number: we have no data linking our findings to merged PRs that later broke. The first question a customer asks is "87% based on what?". Worse, with today's recall a high score would sometimes describe a change whose real dependents the engine missed, and that false confidence is how an outage gets blamed on the tool.

The engine _can_ count what it resolved out of what it saw: routes with a static path versus dynamic ones, ORM calls bound to a model versus unbound, first-party imports resolved versus not, files parsed versus skipped. That isn't recall (recall needs hand labels, which exist only for benchmark repos), but it tells a user how much of their code Evident understood.

## Decision

- Every analysis has a **risk level, LOW / MEDIUM / HIGH**, set by the highest level among deterministic rules that fired. Each rule's finding carries evidence and, where it's about reach, the dependency path. The initial rules are listed in the [PRD](../PRD.md) §11.
- Every graph and every diff reports **coverage** per category (`routes`, `database`, `dependencies`, `files`, and for diffs `changedSymbols` and `ownership`) as `{resolved, total}` pairs. Coverage is shown as ratios, labelled **analysis coverage**, never merged into one score, and never called accuracy.
- **LOW needs at least 90% of changed symbols mapped.** If fewer than 90% of changed symbols map to nodes, the level can't go below MEDIUM, and the output says what wasn't analysed.
- No confidence percentage until it can be calibrated against real outcomes, such as reverted or incident-linked PRs. A calibrated score needs a new ADR.

## Consequences

- Every headline can be explained by pointing at rules and lines.
- Coverage is a new, additive field on the graph: `schemaVersion` 1.1.0 → 1.2.0.
- Unsupported stacks and dynamic code produce MEDIUM more often. That's intended: unknown is said out loud.
- A less catchy demo headline than a big percentage.

## Alternatives considered

- **Confidence percentage now:** false precision; no data to calibrate it.
- **No headline, findings only:** harder to scan in a busy PR list; reviewers asked for a summary.
- **Show held-out benchmark recall as the confidence:** it describes the engine across many repos, not this repo or this change. It's linked from the coverage section instead.
