# 0010. Build PR impact analysis next, as a diff on the existing graph

- **Status:** Accepted. Changes the release plan in the [PRD](../PRD.md) §8: the v2 "PR architecture bot" and "private repos" items move ahead of the v1.5 features.
- **Date:** 2026-12-09

## Context

AI coding tools let teams write code faster than they can review it. The question a reviewer can't answer from the diff alone is what the change reaches. Evident already has the pieces of that answer: a graph of routes, handlers, models and services with line-level evidence, a blast-radius query (`evident impact`) and deterministic health rules. It has no notion of a _change_: it analyses one commit at a time, and its function nodes cover only code reachable from a handler, so an edit to an unrelated helper maps to nothing.

The v1.5 features (Ask the map, time machine, embeds, tour) make the map nicer to explore. Impact analysis on pull requests puts the same evidence where review decisions are made.

## Decision

Build PR impact analysis next, in two milestones:

- **MVP 0.1:** `evident diff <base> <head>` in the CLI and the Claude skill. It analyses both commits, maps diff hunks to nodes by evidence line ranges, diffs the two graphs by node ID, walks dependents of every touched node, and runs deterministic risk rules ([ADR-0011](0011-risk-levels-and-coverage-not-confidence.md)). Output follows a new versioned contract, `schema/diff.schema.json`.
- **MVP 0.2:** the same functions behind a GitHub App ([ADR-0012](0012-github-app-first.md)), posting a check run and one PR comment.

Prerequisites, both in 0.1: every function, method and class becomes a node (not just the handler call closure), and every graph reports coverage.

The LLM plays no part in the PR flow. Everything in a diff result comes from the two graphs and the git diff.

## Consequences

- One code path for every surface: the CLI, the skill and the PR comment call the same `diff` → `risk` → `render` functions.
- 0.1 is useful without a server, and is a demo on its own.
- Impact is only as good as edge recall, which is low on unfamiliar code (held-out route→model edges: 38.4%). Accuracy work and a PR benchmark come before new features; see ADR-0011 for how the output stays honest about what it couldn't see.
- More nodes per graph (full-symbol extraction) means bigger graphs and slower UI layouts. The map views keep filtering to the types they show.
- The v1.5 features wait.

## Alternatives considered

- **Ship the v1.5 features first:** better map exploration, but no workflow a team would pay for.
- **LLM review of the diff:** crowded, and it gives opinions instead of evidence.
- **Impact from the head graph only:** misses deletions and can't tell new findings from old ones.
