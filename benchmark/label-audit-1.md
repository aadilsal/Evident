# Label audit 1: blind cohort 1

**2026-12-11 · pr-051 to pr-071 · audited by the labeller, who also works on the engine.** That isn't independent. A review by the owner or a third party is still needed.

## Why

The blind report of cohort 1 counted 31 false claims and said 15 of them looked right: the labels had missed real dependents. This audit checks each one, without changing the score.

## How

- The [labelling rules](../docs/benchmark-methodology.md#4-labelling) decide, as written before the run: **affected means "depends on", up to four hops, not "will break"**. Every path was read in the source at the head commit.
- `impacted.yaml` is untouched. What was accepted is in `corrections.yaml` next to it, with the reason and who found it.
- Both scores are reported, the original first.

## Verdicts

| PR | Claims | Verdict | Why |
| --- | --: | --- | --- |
| pr-056 | 5 | Label was incomplete | Five functions of `ui/app.js` reach `clearEditor` or `loadTemplate` in three or four hops. Their siblings were labelled |
| pr-061 | 2 | Label was incomplete | `rate_limited` and its `decorator` build and return the changed wrapper |
| pr-063 | 1 | Label was incomplete | `write` reads the old file through `load`, whose other callers were labelled |
| pr-067 | 7 | Label was incomplete, narrowly | They reach `load_core_settings`, which was labelled, in four hops or fewer. The new setting changes nothing they do. Under "depends on" they count; under "will notice" they wouldn't |
| **Disputed in the blind run** | **15** | **15 accepted** | |
| pr-052, 053, 056, 059, 065 | 30 | Label was incomplete | Found while checking the next engine. Mostly callers of code already labelled: pages that render `Trans`, readers of `orgSettingsStore.get` |
| **All** | **45** | | No label was removed |

The other 16 false claims of the blind run stay false.

## What this says about the labels

- **45 of 278 dependents (16%) were missing from the first labels.** Recall and precision from a single labeller carry an error of that order.
- The audit only looked where Evident had made a claim. Dependents that both the labeller and Evident missed are still unknown, so corrected recall is a ceiling.
- 30 of the additions were found by the newer engine. Its corrected precision is circular and isn't quoted as a result.
- **For the next cohort:** list every caller up to four hops with a text search first, then trace. pr-067 also shows the rule itself is debatable. "Depends on" stays for comparability; whether reviewers want it is a question for users.

## Trial with a second label set (2026-12-11, pr-033)

Before cohort 2, an external contributor supplied a second set of labels for one regression PR, made without seeing the first labels. How that set was produced couldn't be verified, so it's used only to find disagreements, and each one is checked in the source.

| | First labels | Second labels | Both |
| --- | --: | --: | --: |
| Routes | 11 | 11 | **11** |
| Functions | **0** | 16 | 0 |
| Agreement, as defined in the [labeller guide](labeller-guide.md) | | | **0.58** |

**The second set was right.** All 16 functions depend on the change within four hops, and every line it gave was checked in the source. The first labels listed the routes and skipped the functions between, although the rules ask for both. The 16 are in `corrections.yaml`.

So the first labels have a systematic gap, not only slips: **functions between the change and the route can be missing.** Recall on the earlier sets may be flattered by it. On this PR, Evident's recall falls from 100% to 59%.

For cohort 2, every function is listed, by searching for each name step by step. Module-level objects and the changed code itself aren't compared, because the scorer doesn't count them.
