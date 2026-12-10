# Repository selection v1

> Used for cohort 1. Later cohorts follow [version 2](repository-selection-v2.md).

How repositories enter the blind cohorts of the [change-impact benchmark](../docs/benchmark-methodology.md). Decided in [ADR-0015](../docs/adr/0015-repository-level-holdout.md) and committed before any candidate was looked at. Carried out by [`blind/select_repos.py`](blind/select_repos.py); where this page and the script differ, that is a bug to report, not a choice.

## The unit is the repository

A blind PR from a familiar repository isn't blind: the engine was built on that codebase's habits. So whole repositories are held out.

| Role | Repositories | Rule |
| --- | --- | --- |
| **Development and regression** | `repos.yaml` | Read freely. Failures are diagnosed and fixed here |
| **Blind** | `blind/cohort-N.yaml` | Nothing in them is read until the engine is frozen. Scored once |
| **Structure held-out** | `held-out/repos.yaml` | Serves [ADR-0009](../docs/adr/0009-held-out-benchmark.md) only. Never used for PRs |

**A blind repository is used up by looking at it.** Once its misses are read, the whole repository becomes regression data, all its PRs included, whether or not a fix followed. It never goes back.

## Eligibility

| Criterion | Rule |
| --- | --- |
| Visibility | Public on GitHub, not archived, not a fork, with a recognised licence |
| Language and framework | TypeScript, JavaScript or Python, with the framework's GitHub topic and the framework in a dependency manifest |
| Popularity | 50 to 20,000 stars, from the 300 most starred matches per framework |
| Activity | Pushed to since 2026-06-01, and at least 15 merged PRs in the 24 months before selection |
| It's an application | Builds an app and has at least 10 route registrations (text search) |
| Size | 30 to 3,000 source files. Small is under 150, medium under 600, large from 600 |
| Not teaching material | Name or description doesn't say boilerplate, template, starter, example, sample, tutorial, course, demo, awesome or playground |
| Not seen before | Not in `repos.yaml` or `held-out/`, not on the list of inspected repositories, and no repository of an owner already in any set |

The checks are text search and git metadata. Evident never runs during selection.

## Order

Per framework, eligible candidates are walked in the order of `sha256(seed + name)`. The seed is the hash of the commit that added this page, so nobody could choose it or know the order in advance. The first repository that passes is taken.

- **One repository per framework:** Express, NestJS, Next.js, Fastify, FastAPI, Flask, Django. Seven in all; a cohort needs at least five to be scored.
- **No more than three of one size class,** so a cohort can't be all small.
- If no candidate passes for a framework, it stays empty and that is reported. The rule isn't loosened.

## Pull requests

Three per repository, from the merged PRs of the last 24 months, in the order of `sha256(seed + repository + number)`. The first three that pass the [PR rules](../docs/benchmark-methodology.md#2-pr-selection-fixed-before-looking-at-any-pr) are taken. Random order rather than newest first, so features, fixes, refactors and configuration turn up as often as they really happen.

Three per repository and not more, because PRs from one codebase fail together: another repository says more than another PR.

## Order of work

1. This page is committed, then the script runs and its output is committed. The output holds names, commits and counts, and no PR titles.
2. The engine is developed on regression repositories only.
3. The engine is frozen at a commit.
4. The PRs are labelled from the diff and the source, and the labels are committed. Labelling comes after the freeze because the labeller also works on the engine.
5. Evident runs once. The full result is recorded, whatever it is, and is never replaced by a later one.

## Amendments

- **2026-12-10, cohort 1, before any PR was read:** the search API answered the Fastify query with an empty page, although 144 repositories match, so the script recorded no Fastify repository. A short answer is now an error that is retried, and `--fill fastify` ran the same rule with the same seed for that framework only. The other six picks stand.
- **Noted, not changed:** two picks (`next-translate`, `dynaconf`) are libraries whose examples and tests register routes, so they passed the application check. Replacing them after seeing their names would defeat the rule. A later version should check for this.

## Known weaknesses

- The labeller works on the engine and isn't independent.
- Starred repositories with topics and merged PRs aren't a random sample of the world's code. Private company code probably differs.
- The checks search for route registrations written in common ways. A repository that registers routes unusually may be rejected, which favours Evident.
- Seven repositories give wide intervals. They show whether Evident works beyond the code it was built on, not its accuracy on one framework.
