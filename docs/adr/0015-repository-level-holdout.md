# 0015. Hold out whole repositories for the change-impact benchmark

- **Status:** Accepted. Replaces the repository pool in the [benchmark methodology](../benchmark-methodology.md) from pr-051 on. [ADR-0009](0009-held-out-benchmark.md) (structure benchmark) is unchanged.
- **Date:** 2026-12-10

## Context

The first 50 benchmark PRs come from six repositories that Evident was developed on. PRs were held out, repositories weren't. Of the 123 candidates left, 105 are from one repository. Another blind score from this pool would mostly measure how well Evident knows two codebases.

## Decision

- **The repository is the unit of independence.** Blind PRs come from repositories the engine has never been developed against, chosen by [`benchmark/repository-selection-v1.md`](../../benchmark/repository-selection-v1.md), which was committed before any candidate was looked at.
- **Reading a blind repository's failures uses it up.** All its PRs become regression data.
- **The engine is frozen before blind PRs are labelled,** because the labeller also works on the engine.
- **Reports weigh repositories, not only PRs:** the overall score, the average over repositories, every repository's own score, how many had no silent LOW, and 95% intervals that resample repositories.
- **Results are kept.** A blind score and its silent LOWs stay in the history after the engine improves.

## Consequences

- Scores will probably drop. The earlier blind scores came from familiar repositories.
- A cohort of seven repositories is expensive to label and can be used once.
- Intervals will be wide. With about 20 PRs, even zero silent LOWs only shows that the true rate is probably under 16%.

## Alternatives considered

- **More PRs from the current pool:** cheap, and it measures familiarity.
- **Reusing the structure held-out repositories:** they are kept unread for their own scoring.
- **Choosing varied repositories by hand:** better variety, but the choice would be ours.
