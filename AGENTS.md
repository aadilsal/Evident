# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, Copilot) working in this repo. Humans should read [CONTRIBUTING.md](CONTRIBUTING.md) instead; the rules are the same.

## What this project is

Evident shows what a code change affects beyond its diff, with a file and line for every claim, and says what it couldn't verify. A reviewer sees it as a GitHub App check run and, when there's something to say, one comment on the pull request, plus up to 5 notes on changed lines in a review that only comments: it never approves or requests changes. `evident diff` gives the same analysis in the terminal.

Underneath is the Python package `evident-map`. It parses a repo as text with tree-sitter, through a universal layer plus per-framework adapters (JS/TS and Python), into a graph of routes, models, services and the code between them. `evident diff` walks that graph from the changed code and sets LOW, MEDIUM or HIGH by [rules](docs/risk-rules.md), never by a model. The same graph powers the older product, the architecture map: the CLI, a Claude skill and a Next.js site. An LLM (Groq) may group and label the map. It's off in the GitHub App.

Read [docs/architecture-essentials.md](docs/architecture-essentials.md) before changing anything. [docs/VISION.md](docs/VISION.md) says why Evident exists, and [docs/TRUST.md](docs/TRUST.md) says what it does and doesn't promise.

## Product rules

Every feature has to help a reviewer answer one question: **"Can I confidently approve this PR without missing something?"** It's the reviewer's question, not a promise. Evident shows what it found and what it couldn't verify, and never says that nothing was missed.

1. **A silent LOW is the worst failure.** Never trade one for better recall, precision or a quieter comment. If Evident can't tell, it says so.
2. **Impact means a path exists in the code.** Never write that a change breaks something, is safe, or has no effect. Say what was found and what couldn't be verified.
3. **Non-goals are a reason to say no.** If a feature makes Evident a code reviewer, bug finder, chatbot or code generator ([what Evident is not](docs/VISION.md#what-evident-is-not)), don't build it. Say why instead.
4. **Every change goes through Evident.** Work on a branch, open a PR, let the App analyse it, and merge with a merge commit. Don't commit to `main`, and don't open PRs only to get a comment.
5. **Push back.** If a request conflicts with these rules, an ADR or the evidence, say so before building it, including when it comes from the owner.

## Repo map

| Path | What lives there |
| --- | --- |
| `engine/` | Python package `evident-map`: CLI, cache, queries, health checks, universal layer (JS/TS + Python), adapters, linker, change impact and risk rules, LLM grouping, benchmark runner; `evident.service` (API, worker, GitHub App, store, broker) behind the `[service]` extra |
| `skills/evident/` | Claude skill that drives the CLI; `engine/tests/test_skill.py` keeps it in sync with the CLI |
| `skill-tasks/` | Graded agent tasks run with vs without the skill (`uv run --project engine python skill-tasks/run.py`) |
| `web/` | Next.js static export (map UI, gallery, benchmarks, stacks, report). Tokens generated from DESIGN.md, types from the schema; `npm run build:bundle` copies it into the package for `evident open` |
| `schema/graph.schema.json` | **The contract** between engine and web. Versioned. |
| `benchmark/` | `repos.yaml` (pinned SHAs) + `ground-truth/` hand-labelled YAML per repo |
| `DESIGN.md` | Visual design system (tokens + rules). Read before writing any UI. |
| `docs/` | Vision, trust, PRD, architecture, ADRs, threat model, labelling guide, runbook |
| `deploy/` | Docker Compose for the service stack, built from the repo root (Caddyfile at launch). The site is on Vercel today and moves to Cloudflare Pages before the first invoice ([ADR-0014](docs/adr/0014-static-site-on-cloudflare-pages.md)) |

## Non-negotiable rules

1. **Never execute analysed repo code.** No `npm install`, `npx`, builds, `eval`, `require()`/`import()` of cloned files, or git hooks. Parse with tree-sitter and read files as text only. See [docs/security.md](docs/security.md).
2. **Every node and edge needs evidence** (`file`, `startLine`, `endLine`, `sha`). If you can't point to a line, don't emit the element.
3. **The LLM never creates nodes or edges.** It may only return groups and labels that reference existing node IDs; the validator drops anything else. Don't loosen the validator to make a test pass.
4. **Schema changes are contract changes.** Edit `schema/graph.schema.json`, bump `schemaVersion` (minor = additive, major = breaking), update `schema/examples/`, copy it to `engine/src/evident/graph.schema.json`, run `npm run gen:types` in `web/`, and update both engine and web in the same PR.
5. **Never read or store env var values**, only names.
6. **Don't regress the benchmark.** CI fails if precision or recall drops more than 2 points in any category. If a change trades one metric for another, say so in the PR.
7. **Decisions go in ADRs.** If you change a decision recorded in `docs/adr/` or `docs/PRD.md`, write a new ADR that supersedes it. Don't silently diverge.

## Commands

```bash
# setup
pre-commit install --hook-type pre-commit --hook-type commit-msg
cd engine && uv sync --all-extras   # Python deps, incl. the service
cd web && npm ci              # Node deps

# check before every commit
pre-commit run --all-files    # ruff, prettier, schema validation, secret scan
cd engine && uv run mypy && uv run pytest
cd web && npm run check:generated && npm run format:check && npm run lint && npm run typecheck && npm test

# benchmark (needs network to clone pinned repos; fails on a >2 point drop)
cd engine && uv run evident-bench --baseline ../benchmark/results/baseline.json
```

## Code style

- Python: ruff (lint + format) and mypy `strict`. Type every public function. Prefer plain functions and dataclasses over class hierarchies.
- TypeScript: ESLint + Prettier, `strict` tsconfig. Graph types are generated from or checked against the JSON Schema. Don't hand-write a divergent copy.
- UI: follow `DESIGN.md` exactly: tokens only (no raw hex), anime.js for in-app motion, Aceternity UI only from its allowlist and only on marketing pages.
- Comments: one line, saying why. History goes in commit messages.
- Commits: [Conventional Commits](https://www.conventionalcommits.org/) (`feat(engine): extract express router mounts`). Scopes: `engine`, `api`, `worker`, `web`, `skill`, `schema`, `bench`, `infra`, `docs`.

## Testing expectations

- Each extractor gets fixture-based tests: a tiny TS/JS snippet in `engine/tests/fixtures/` and the exact nodes and edges expected, evidence lines included.
- Any bug in the map ("missed route", "phantom edge") gets a regression fixture before the fix.
- Engine output in tests is validated against `schema/graph.schema.json`.

## When unsure

Check the feature tracker in the gitignored `docs/internal/evident-features.md` first (it's the scope authority when present locally), then `docs/PRD.md` and `docs/adr/`. If they don't answer it, ask rather than guess, especially about scope (v1 vs v1.5 vs v2).
