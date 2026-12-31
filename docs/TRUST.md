# Trust

If Evident doesn't know, it says so instead of pretending it does.

Read this before installing Evident on a private repository. It's one page on purpose: what Evident promises, what it doesn't, and where the proof lives. The details are in the linked docs; this page doesn't repeat them.

## What Evident guarantees

- **Your code is never run.** Evident parses files as text with tree-sitter. No installs, builds, scripts or git hooks.
- **Nothing from a private repository goes to an LLM.** GitHub App analysis runs with the model switched off.
- **Nothing from a private repository is kept.** Each job fetches the two commits it needs into a temporary folder that is deleted when the job ends. The result goes only to the check run, the PR comment and up to 5 notes on changed lines, which quote the few lines of code they point at.
- **Evident can't block a merge.** The check run is never marked as failed.
- **Every claim points to code.** Each affected route, command or model comes with the chain of file and line evidence behind it.
- **Risk is set by rules, not a model.** The same change always gets the same level, and the comment names the rules that raised it ([risk rules](risk-rules.md)).
- **Unknowns are reported.** When a relationship can't be followed (a dynamic import, an object of unknown type, a runtime registration), the comment says so, and the change can't be LOW.

## What Evident does not guarantee

- **That a change is safe to merge.** LOW means no existing code that runs was changed and every changed file was read. A new function nobody calls yet can still be wrong.
- **That it found every effect.** Evident misses real impact, and on unfamiliar code it misses a lot. What it reports is usually right; what it leaves out isn't proof of no effect.
- **That a behaviour changed.** Impact means a path exists in the code, not that the change breaks anything along it.
- **Business meaning.** A flag that changes refund rules can be fully resolved and still look harmless. Static analysis can't see that.

## Known limitations

- Supported: JavaScript, TypeScript and Python, through framework adapters ([supported stacks](../README.md#supported-stacks)). Other languages are listed as files not read.
- Dependency injection, plugin registries, reflection and config loaded at runtime usually can't be followed. They're reported as unknowns.
- Values passed through saved data aren't followed: when one function writes to the database and another reads it, with no call between them, a change to the first doesn't list the second. Evident doesn't report this as an unknown.
- **The GitHub App has size limits today:** 10,000 source files (tests and build output don't count), 200 MB of files in the pull request's head commit, 300 seconds of analysis, and 768 MB of memory. Memory can run out first: in our own measurements, outside the server, repositories with 4,000 to 5,000 source files needed between 290 and 820 MB. Over a limit, nothing is analysed, and the check run says which limit was hit. In the terminal, `evident diff` has the same limit on source files, refuses more than 200 MB of them, and has no time or memory limit of its own.
- Destructive migrations, authorization logic beyond middleware, and test coverage of a changed function aren't assessed yet ([risk rules: not yet](risk-rules.md#not-yet)).
- **The labels aren't independent yet.** The benchmark labels were written by an AI assistant that also worked on the engine. Owner or third-party review is pending ([methodology: limitations](benchmark-methodology.md#8-limitations)).

## The benchmark

The one failure that matters most is a **silent LOW**: Evident calls a change LOW when it does affect a route or start-up. We report it first, before recall and precision.

- **Architecture map:** precision and recall per category on repositories Evident wasn't developed on, with every miss and its cause, are published in the [README](../README.md#architecture-map-accuracy) and [held-out results](../benchmark/held-out/README.md).
- **Change impact (pull requests):** scored blind, on labels committed before each run. Blind runs have found silent LOWs. Each was fixed afterwards, and the original scores stand ([CHANGELOG](../CHANGELOG.md)). These results aren't public yet. **We will publish the change-impact benchmark, misses included, before calling Evident production-ready.**

## Proof

| Question | Where |
| --- | --- |
| How is it measured, and what can't be changed after a run? | [Benchmark methodology](benchmark-methodology.md) |
| How is each miss classified? | [Failure taxonomy](../benchmark/failure-taxonomy.md) |
| What sets the risk level? | [Risk rules](risk-rules.md) |
| What could go wrong with my code, and what prevents it? | [Security and threat model](security.md) |
| Why it works this way | [ADRs](adr/) |
| What changed, version by version | [CHANGELOG](../CHANGELOG.md) |

Found a wrong or missed result? Report it. It gets a class from the failure taxonomy and a place in the miss log.
