# Benchmark methodology

How Evident measures itself, and what the numbers don't say. A tool that asks reviewers to rely on it should be unusually open about how it's graded, so this page is public and changes only through a commit that says why.

There are two benchmarks:

| Benchmark | Question | Data |
| --- | --- | --- |
| **Structure** (`benchmark/repos.yaml`, `benchmark/held-out/`) | Does Evident find the routes, models, services and route→model edges a codebase really has? | Hand-labelled repos at pinned commits. Development set (19 repos, used while building) and held-out set (21 repos, scored once). See [ADR-0009](adr/0009-held-out-benchmark.md) and the [labelling guide](labelling-guide.md) |
| **Change impact** (`benchmark/prs/`) | Given a real merged change, does `evident diff` find what the change affects, without noise, and say honestly what it can't see? | Historical merged PRs, labelled before Evident runs on them |

The rest of this page is about the change-impact benchmark. Its rules were committed before any PR was chosen.

## 1. Repository pool

**From pr-051 on, whole repositories are held out** ([ADR-0015](adr/0015-repository-level-holdout.md)). The rule is [repository-selection-v1.md](../benchmark/repository-selection-v1.md): seven repositories Evident was never developed on, three PRs each, in an order seeded by the commit that added the rule. The rest of this section is how pr-001 to pr-050 were chosen.

- The **development set**: repos in `benchmark/repos.yaml` with `status: labelled`.
- **Not** the held-out set. Reading held-out history would expose those repos before their scheduled scoring.
- Clones are full history but blob-less (`--filter=blob:none`): read-only, hooks off, no submodules, no LFS. Repo code is never installed or run.

## 2. PR selection (fixed before looking at any PR)

1. **Candidates**, newest first, from the first-parent history of each repo's pinned commit:
   - a merge commit whose message is `Merge pull request #N …`: base = first parent, head = second parent, diff = merge base → head;
   - or a squash commit whose subject ends `(#N)`: base = its parent, head = the commit.
2. **Keep** a candidate when:
   - it changes at least one source file Evident analyses (tests and bundles don't count);
   - it changes at most 30 files and at most 800 lines (larger ones can't be labelled reliably, and that also excludes mass renames);
   - its subject or author isn't a dependency bot or bump (`dependabot`, `renovate`, `bump`, `deps`, `chore(deps)`);
   - it isn't whitespace-only (`git diff -w` is empty) and doesn't only touch lockfiles, docs, CI, config or generated files.
3. **Order:** round-robin across repos in `repos.yaml` order, one PR per repo per round, newest first.
4. **Target 30.** The first milestone is the first 10 in that order.
5. **Owner repos without PRs** are skipped by this rule; a later commit-range rule may add them, decided before looking.

## 3. Tiers (assigned from the diff, before Evident runs)

| Tier | Meaning |
| --- | --- |
| easy | One or two files; direct calls; an obvious route or service change |
| medium | Several files or services, ORM models, shared utilities, async workers |
| hard | Framework magic, dependency injection, dynamic patterns, decorators or config doing the wiring |

The target is 10 of each across the 30. Tiers come from reading the diff, not from Evident's output.

## 4. Labelling

For each PR, from the diff and the source at the head commit, before Evident runs on it:

| File | Contents |
| --- | --- |
| `changed.yaml` | The changed symbols (functions, methods, classes) and route/model definitions, with file and line |
| `impacted.yaml` | What the change can affect: callers (direct and transitive, up to four hops) and routes, each with the path the labeller traced (`file:line` per hop). Includes impact through mechanisms Evident may not read (DI, events, framework wiring): those are exactly what the benchmark must catch |
| `outcome.yaml` | What happened after the merge, from later history: a revert, a follow-up fix to the same lines, or `unknown` |

Rules settled before the second validation set (pr-031 onward), so labels stay comparable:

- A middleware registered with `app.use` affects every route behind it.
- Affected means "depends on", up to four hops, not "will break": a route whose handler changed is affected even if the change looks harmless. A formatting or import-only change affects nothing.
- A nested function that makes the call is listed as well as the function around it. Both depend on the change.
- Every function between the change and the route is listed, not only the route. (Always the rule; made explicit on 2026-12-11, because a second label set found 16 of them missing on pr-033, each confirmed in the source.)
- Code that runs once when the app starts goes in `startup:`. Its routes are listed only when they use the changed value while serving a request.

Ids use Evident's documented format (`route:METHOD /path` with `:param`, `sym:<file>#<Qualified.name>`): a naming convention, not Evident's output.

**Order is enforced by git:** labels are committed before any `evident diff` run on their PRs, and the run's results are committed after. Any label changed after a run is recorded under "Label changes" with the reason.

## 5. Sets

| Set | PRs | Rule |
| --- | --- | --- |
| **Regression Set v1** | pr-001 to pr-010 | Frozen for good on 2026-12-09. Never removed, never relabelled except for documented factual mistakes. They exposed the first failure classes, so their numbers answer "did we break something we fixed?", not "does it generalise?" |
| **Regression Set v2** | pr-011 to pr-030 | The first validation set. Scored blind once (v0.2, 2026-12-09), then frozen here on 2026-12-10: its misses were read and drove fixes, so it can't measure generalisation again. All 20 moved, not only the PRs that led to a fix, because all 20 had been read |
| **Regression Set v3** | pr-031 to pr-050 | The second validation set. Scored blind once (v0.3, 2026-12-10) with two silent LOWs, then frozen here |
| **Blind cohort 1** | pr-051 to pr-071 | Seven repositories, scored blind once (2026-12-10) with two silent LOWs. Its misses have been read, so it's regression data from here on |
| **Blind cohorts** | pr-072 onward | From repositories never used for development, with applications and libraries as separate groups ([selection v2](../benchmark/repository-selection-v2.md)). The engine is frozen, then the PRs are labelled, then Evident runs **exactly once**. A scorer bug found afterwards versions the scorer, never the labels |

Every release reports the sets side by side. Only a blind cohort's first run is a score; the others are checks. Reading a cohort's failures turns its repositories into regression data. Past blind scores, silent LOWs included, are never replaced.

### A second label set

The primary labels are written by an AI assistant under the project author's direction, not by hand. From cohort 2, an external contributor supplies a second set of labels for 15 PRs drawn at random. Agreement is calculated before the differences are discussed and before Evident runs, and it's always reported. Rules: [labeller guide](../benchmark/labeller-guide.md).

For cohort 2, how the second set was produced couldn't be verified. It is used to find disagreements, and each one is checked in the source. An item the source confirms is added to the checked set, with the reason; nothing is added because the second set says so. It isn't treated as an independent human annotation set, and agreement with it isn't inter-rater agreement.

### Corrected labels

Labels have errors too. After a cohort has been scored and read, its disputed items are audited against the rules in §4. `impacted.yaml` never changes. What the audit adds goes into `corrections.yaml` next to it, with the reason and who found it, and is scored separately. **Every report gives both scores, the original first.** An audit that starts from Evident's own claims can only find what Evident found, so corrected precision of the engine that raised the claims isn't evidence. Log: [label audit 1](../benchmark/label-audit-1.md).

## 6. Metrics

Defined in [impact-taxonomy.md](impact-taxonomy.md) and computed by `evident.bench.score_pr`:

- **Impact recall:** labelled impact that Evident reports, at any confidence
- **Impact precision:** Evident's high and medium claims that the labels confirm (low items are possibilities)
- **Path quality:** of correctly reported items, the share whose evidence path matches the labelled path hop for hop
- **Firm recall:** the same, counting only high and medium claims. **Possible precision:** how often the low ones are right. Together they show whether recall is bought with guesses
- **Over repositories:** every repository's own scores, the plain average over them, and how many had no silent LOW, so one large repository can't carry the result
- **95% intervals**, by resampling repositories, from five repositories up. The silent LOW rate has one at any size, because 0 of 20 doesn't mean never
- **Unknown rate:** changed symbols with at least one unresolved relationship
- **Risk distribution:** how many PRs were assessed LOW, MEDIUM and HIGH, next to how many the labels show have route impact, so MEDIUM can't quietly become the default
- **LOW precision:** of the PRs assessed LOW, the share whose labels list no affected route. When Evident says LOW, is it really safe?
- **Silent LOW:** PRs assessed LOW whose labels list an affected route (the failure that matters most)
- **Risk calibration (collected, not yet scored):** the risk level against `outcome.yaml`; it needs many more PRs with known outcomes before it means anything

Every miss gets a class from the [failure taxonomy](../benchmark/failure-taxonomy.md). The ones still open are listed one by one in [miss-log.yaml](../benchmark/miss-log.yaml), each with evidence and the kind of gap: framework, relationship, or outside what Evident reads.

## 7. Integrity rules

- No engine change is made in response to a single PR's result while that PR is still in the scored set. A miss that leads to a fix moves the PR to a regression set, and a new PR replaces it by the same rule (as with the held-out benchmark).
- Results are reported in full: every miss, false claim and unknown, not only the averages.
- **Scorer changes are methodology changes.** They're committed with the reason, reported next to the previous scorer's numbers for the run that exposed them, and apply from the next run.

### Scorer history

| Version | Change | Why |
| --- | --- | --- |
| v0.1 | Initial `score_pr` | — |
| v0.6 (2026-12-11, before blind cohort 2) | A removed route (`removed` row with an id) counts as found when labelled, like an edited one. Reports carry a second summary with corrected labels. PRs with two labellers are scored against the labels both settled on, and applications and libraries also get their own scores | The engine reports removed routes now. No earlier score changes |
| v0.5 (2026-12-10, before blind cohort 1) | Adds firm recall, possible precision, per-repository scores, averages and intervals. Module-level objects (`db`, `settings`) aren't scored, like modules: labels don't list them | The engine now reports low-confidence impact through shared objects and model fields, which could raise recall without being right. Earlier scores don't change |
| v0.4 (2026-12-10, before the second validation run) | `impacted.yaml` may carry `startup:`, for a change to whether the app starts. A LOW on such a PR is silent, even with no route listed | Some changes (a config check that raises at import) alter no route's logic, and calling them LOW would still be wrong. Stricter than v0.3; recall and precision unchanged |
| v0.3 (2026-12-09, before the validation run) | Adds risk distribution, LOW precision and silent LOW, per set; scores unchanged | Requested before the validation set was labelled, to measure whether MEDIUM becomes a default |
| v0.2 (2026-12-09) | A route or symbol the change itself edits (`changed` row) counts as found, and as a confirmed claim when labelled; `module:` items aren't scored | Found in the first run: labelled routes whose registration line changed were counted as missed, and module-level callers (no label vocabulary) as false claims. Labels unchanged |

## 8. Limitations

- **The labeller isn't independent.** The first labels were written by an AI assistant that also built Evident. It knows how the engine resolves calls, even without seeing its output on a PR, and may unconsciously label in Evident's favour. Owner or third-party review of the labels is the real fix and is pending. The second label set (§5) doesn't replace it: its method couldn't be verified.
- **Small sample.** Cohort 1 had 21 PRs from seven repositories. Its intervals are wide.
- **Zero silent LOWs can be empty.** If nothing is ever LOW, the number can't fail. Reports state how many LOWs there were ([ADR-0016](adr/0016-a-low-must-be-earned.md)).
- **"Impact" is a judgement.** Labels say what *can* be affected, traced statically plus known runtime wiring. They don't prove behaviour changed.
- **Outcome data is thin.** Most PRs have no revert or incident record, so risk calibration waits for more data.
- **Pool bias.** The development repos are the ones Evident was built on, so the structure layer is at its best there. Impact numbers on unfamiliar code will be lower.
