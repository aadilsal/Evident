# 0016. A LOW must be earned

- **Status:** Accepted. Extends [ADR-0011](0011-risk-levels-and-coverage-not-confidence.md): the levels stay, and what LOW requires changes.
- **Date:** 2026-12-11

## Context

Blind cohort 1 had two silent LOWs. One changed a component that a library publishes, and its users are outside the repository. The other changed code that only the launch command runs. In both, every rule stayed quiet because Evident found no dependent, and LOW was what you got when nothing fired.

Each earlier silent LOW was closed with a rule for that case. The next one always came from a case no rule covered. The default was the problem.

## Decision

**No dependency found is not proof of no dependency.**

1. **LOW means no existing code that runs was changed, and every changed file was read.** That leaves formatting, comments, docstrings, type declarations, tests, documentation, and new code nothing uses yet.
2. **Every chain has to end at something with a name:** a route, the start of the app, a command, a published package's users, or an unknown. "It looks like an entry point" no longer ends a chain.
3. **How the app is run and what it publishes are part of the model.** Evident reads them from manifests as text (`entryPoints`, graph schema 1.10.0). For a package it names the package and never invents a user.
4. **A call that may land in the change is reported.** When the receiver isn't known, or a subclass replaces the method, the caller is possible impact with the reason.
5. **A backstop.** If existing code changed and no rule can say who notices, the answer is MEDIUM and the reason says so.
6. **The output says what a level rests on:** `riskBasis` is `impact` when Evident found something, and `unknown` when it only couldn't rule something out.

## Consequences

- A silent LOW now needs a wrong answer, not a missing one.
- **LOW becomes rare.** On the 71 benchmark PRs none is LOW, where 5 were. Real PRs nearly always change code that runs, or a file Evident doesn't read. Until Evident can show that a change is harmless, MEDIUM says little on its own, and the reasons and `riskBasis` carry the information.
- Zero silent LOWs stops being evidence of quality by itself. Reports also state how many LOWs there were.
- A public route that a change removes is HIGH (`removed-route`): whoever calls it gets an error.

## Alternatives considered

- **One rule per case found:** what we did three times. It fixes the past.
- **Keep LOW for changes whose whole chain was followed and ends at an unused function:** that is the case that failed. An unused function in a library is its public API.
- **A fourth level, UNKNOWN:** clearer in theory, but it changes the product's contract and every integration. `riskBasis` gives the same information without it. Worth revisiting with users.
