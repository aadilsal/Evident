# Guide for the independent labeller

> For cohort 2, how the second set was produced couldn't be verified. It's used only to find disagreements to check in the source, not as independent labels ([methodology §5](../docs/benchmark-methodology.md#a-second-label-set)).

Thank you for helping. You'll read 15 pull requests and write down what each one can affect. Your list is compared with another labeller's, and both are used to score Evident, a tool that tries to do the same thing.

**Your value is that you haven't seen the tool's answer.** Please don't run Evident on these PRs, don't look at the other labels, and don't use an AI assistant to decide what is affected.

## For each PR

1. Open the PR and read the diff.
2. Check out or browse the code at the PR's last commit. You only need to read it. Don't install or run it.
3. For each function, class or component that changed, search for its name. Write down everything that uses it.
4. Do the same for those, up to **four steps** from the change.
5. When you reach an API route or page, write it down too.

**Counting steps:** one step is one piece of code using another. Start at the change and count outwards. If `save` changed, `checkout` calls `save` (step 1), and the code of `POST /checkout` calls `checkout` (step 2), the route is two steps away. The changed code itself is step 0. A route and the function that handles it count as one thing, so a route is as far away as its handler, even when the handler is at step four.

**What to list:** every function, method and class on the way, as well as the routes at the end. Leave out the changed code itself, and plain variables or aliases.

**Indirect use counts.** If you can follow the connection by reading, it's affected, even without a direct call: a FastAPI `Depends(...)`, a function passed by name, a shared object created at start-up and the code that uses it. Use `unknowable` only when you can tell something is connected but can't see how or to what.

**Affected means "depends on the change".** It doesn't have to break. Formatting, comments and unused imports affect nothing. Skip test files.

If you can see that something is affected but can't follow how, list it under `unknowable` and say why. If the rules don't cover a case, note it: unclear rules are a result too.

## What to write

One file per PR. The id is the file and the name, or the route's method and path.

```yaml
affected:
  - id: sym:src/billing.py#send_invoice
    reason: calls the changed total()
    path: [src/billing.py:42]
  - id: route:POST /checkout
    reason: its handler calls send_invoice
    path: [src/api.py:18, src/billing.py:42]
unknowable:
  - what: plugins loaded by name
    reason: chosen at runtime
minutes: 25
```

- `path` lists the lines you followed, starting furthest from the change.
- Write route parameters as `:id`.
- `minutes` is how long it took. A rough number is fine.

## What happens with it

Decided before anyone labels:

1. **The 15 PRs are drawn at random** from the cohort's seed by [`blind/independent.py`](blind/independent.py). Nobody picks them.
2. Both labellers finish and commit their files before either sees the other's. Yours is `prs/<id>/independent.yaml`, and it's never edited afterwards.
3. **Agreement is calculated first:** twice the items both listed, divided by all items listed by either. It's reported whatever it is.
4. The two labellers then go through the differences with the [labelling rules](../docs/benchmark-methodology.md#4-labelling). The result goes in `prs/<id>/agreed.yaml`, with the reason for each decision.
5. Only then does Evident run, once. These 15 PRs are scored against the agreed labels, and also against yours alone. The other PRs have one labeller, and the report says so.

## Who can do it

An experienced backend or full-stack engineer who reads TypeScript and Python, reviews pull requests regularly, and has had no part in Evident or its benchmark. The owner doesn't qualify: they know which patterns the engine was built to find. If the work is paid, the fee is fixed before it starts and doesn't depend on the result.

## If nobody is found in time

The benchmark run and the GitHub App don't wait. Then:

- Evident is scored on the first labels alone, and every report says: *"The labels aren't independent yet. An AI assistant that also works on the engine wrote them by reading each change and its source, under the project author's direction. An external engineer will label a random subset before any result is published."*
- The independent labelling happens later, by the same steps, with a labeller who hasn't seen any result. Agreement and the score against their labels are added next to the first score, which doesn't change.
- **No cohort 2 number is published before that.**
