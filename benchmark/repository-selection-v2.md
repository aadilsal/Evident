# Repository selection v2

How blind cohort 2 of the [change-impact benchmark](../docs/benchmark-methodology.md) is chosen. Committed before any candidate was looked at. Carried out by [`blind/select_repos_v2.py`](blind/select_repos_v2.py); where this page and the script differ, that is a bug to report, not a choice.

[Version 1](repository-selection-v1.md) stays as the record of cohort 1. Everything it says about the unit of independence, eligibility, random order and the order of work still holds. This page lists only what changes.

## What changes, and why

| Change | Why |
| --- | --- |
| **Applications and libraries are two groups, scored separately** | Cohort 1 picked two libraries by accident. They fail differently: a library's users are outside the repository. Neither group is dropped |
| **An application must build its app outside example, demo, docs and test folders** | That's how the two libraries got in |
| **16 repositories, 5 PRs each: 80 PRs** | Cohort 1 had 7 and 21, too few to say anything firm. The target is at least 75 PRs from at least 10 repositories |
| **Six of the twelve applications are React-heavy** (three Next.js, three single-page apps) | The two React-heavy repositories in cohort 1 scored 20%. One or two more wouldn't show whether that's fixed |

## The slots

| Group | Slot | Repositories |
| --- | --- | --: |
| Application | Express, NestJS, Fastify, FastAPI, Flask, Django | 1 each |
| Application | Next.js | 3 |
| Application | React single-page app: `react` in a manifest, no `next`, mounts a root, at least 30 `.jsx` or `.tsx` files | 3 |
| Library | Topic `react-component`, `npm-package`, `python-library`, `pypi` | 1 each |

- A **library** has a manifest that publishes a package (`main`, `module` or `exports` and not `private`; or a `build-system` in `pyproject.toml`) and builds no app outside example, demo, docs and test folders. It needs 15 source files instead of 30, and no routes.
- **No more than six of one size class.** The rest of version 1's eligibility table applies as written.
- A slot with no match stays empty and is reported. Fewer than 10 repositories or 75 PRs means the cohort is topped up by the same rule with more PRs per repository, decided before any PR is labelled.

## What is reported

For applications and libraries separately, then together:

- recall, firm recall and precision, over all PRs and as a plain average over repositories, with 95% intervals;
- silent LOWs, as a count and with the interval;
- how many PRs were LOW at all. Zero silent LOWs means little if nothing is ever LOW;
- every repository's own score.

The labels are audited after the run. Corrections go into a separate file and a separate score, and never replace the first one ([label audit 1](label-audit-1.md)).

## Known weaknesses

Version 1's list still applies. Five PRs from one repository also tend to fail together, so 80 PRs count for less than 80 independent ones. The intervals resample repositories for that reason.

## Amendments

- **2026-12-11, during selection, before any PR was read:** some repositories in application slots look like libraries by name (`fuma-nama/fumadocs`, `gpbl/react-day-picker`). They passed the rule, so they stay and keep their slot. But a library's score inside the application score would hide both. So every repository is also checked against the public registries: **it counts as published if npm or PyPI has a package under a name from its own manifests that links back to the repository.** Reports then show applications that aren't published, applications that are, and libraries. No repository is added, dropped or moved.
- **2026-12-11, result of that check, before any PR was read:** 4 of the 12 applications are published: `kanbn/kan` (`@kan.bn/mcp`), `fuma-nama/fumadocs` (`fumadocs-core`), `gpbl/react-day-picker` (`@daypicker/buddhist`) and `arco-design/arco-design` (`@arco-design/web-react`). That leaves 8 unpublished applications, 4 published ones and 4 libraries. `kan` is an application that also ships a small package; the rule counts it as published, and it stays there.
- **The selection script ran twice.** The first run was cut off after 10 repositories and had saved nothing. The second, with the same seed, chose the same 10 and went on.
