# Vision

Evident Change Impact shows what a pull request reaches before you approve it. This page says why it exists and what it will and won't become. It carries no accuracy numbers, because those change; they live in [TRUST.md](TRUST.md) and the benchmark docs.

## Why Evident exists

AI has dramatically reduced the cost of producing code. It hasn't reduced the cost of verifying it. Every gain in code generation makes it more important to know what a change affects. Evident exists to close that gap.

## The question we answer

Code review, AI reviewers, grep and repository knowledge mostly answer one question: _does this code look right?_

Evident answers a different one: **what does this change affect?** It traces a pull request through the repository's structure to the routes, start-up code, commands, packages and data it reaches, and it shows every path as lines in the code.

Whether to merge stays the reviewer's decision. Evident gives them what they need to make it.

## Principles

1. **Facts come from code.** Every relationship is extracted by static analysis and points to a file and line. A model may summarise or label facts. It never creates them, and it never sets a risk level.
2. **Unknowns are shown, never hidden.** When Evident can't follow a relationship, it says where and why. An unknown travels through every conclusion it touches.
3. **Customer code is never executed, kept or trained on.** On private repositories, analysis runs with the LLM switched off, so no source code, symbols, labels or analysis go to any model. The public demo sends a model only graph metadata (node names, types and paths), never file contents. Details: [security.md](security.md).
4. **Humans decide.** Evident never approves or blocks a merge.
5. **Analysed isn't the same as correct.** Coverage says what Evident read. It's never presented as accuracy.
6. **No fake confidence.** Risk is LOW, MEDIUM or HIGH, with the rules that set it. No scores, no percentages. A LOW has to be earned ([ADR-0016](adr/0016-a-low-must-be-earned.md)).
7. **Every conclusion links to evidence.** If a statement can't be traced to lines in the code, Evident doesn't make it.
8. **Misses are published.** We measure ourselves on code we didn't build Evident on, freeze the labels before running, and publish failures with the successes. We publish a benchmark once a person has reviewed its labels, and we say next to the numbers who wrote them and who reviewed them, not once the numbers are flattering. The change-impact benchmark waits for that review. The architecture map's numbers went out before it, with their labels' origin stated, and that review is still owed.

## What Evident is not

Not a code reviewer, a chatbot, an autocomplete, a bug finder or a code generator. It never edits code. Other tools say _this code might have a bug_. Evident says _these routes depend on it_.

## Who it's for

Engineering teams of roughly 10 to 200 people who already review pull requests on GitHub, run CI and use AI to write code: tech leads, staff engineers, engineering managers and platform teams. The pain is plain: reviewers don't know what they're approving.

## Where it goes

Today Evident analyses JavaScript, TypeScript and Python, and comments on pull requests through a GitHub App. Over time the same question should be asked wherever changes are made: other code hosts, IDEs, CI pipelines and AI coding agents, all before a merge.

## What success looks like

Not "the best AI code reviewer". Success is a team saying:

> Before approving important changes, we check what Evident says they affect.
