<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/evident-mark-dark.svg">
  <img src="docs/assets/brand/evident-mark.svg" alt="" width="72" height="72">
</picture>

# Evident

### What does this change affect?

**Evident traces a pull request to the code it reaches beyond the diff, shows the line behind every claim, and says what it couldn't verify.**

Read [what Evident promises, and what it doesn't](docs/TRUST.md).

[![CI](https://github.com/aadilsal/Evident/actions/workflows/ci.yml/badge.svg)](https://github.com/aadilsal/Evident/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Live](https://img.shields.io/badge/live-evident--pk.company-F2D544)](https://www.evident-pk.company)
![Status](https://img.shields.io/badge/status-beta-orange)
![Stack](https://img.shields.io/badge/stacks-Next.js%20·%20Express%20·%20Prisma%20·%20Django%20·%20FastAPI%20·%20more-black)

[**See a real comment**](#a-real-comment) · [**Try it**](#try-it) · [**Supported stacks**](#supported-stacks) · [**The architecture map**](#the-architecture-map) · [**How it works**](#how-it-works) · [**Docs**](#documentation)

</div>

---

## A real comment

Evident runs on its own pull requests. This is from [#4](https://github.com/aadilsal/Evident/pull/4), which changed `render`, the function that writes these comments:

> ### If this change is wrong, it shows up in 3 functions in 2 files, which this PR doesn't change
>
> `run_pr` isn't changed by this PR, but it calls the changed code.
>
> Changed: `RAISED`, `render`
>
> - `run_pr`: [pr.py:175](https://github.com/aadilsal/Evident/blob/6346e91077a99a5621b2c1d22f53538b00436745/engine/src/evident/service/pr.py#L175)
> - `pr_job`: [worker.py:46](https://github.com/aadilsal/Evident/blob/6346e91077a99a5621b2c1d22f53538b00436745/engine/src/evident/service/worker.py#L46) → [pr.py:175](https://github.com/aadilsal/Evident/blob/6346e91077a99a5621b2c1d22f53538b00436745/engine/src/evident/service/pr.py#L175)
> - `WorkerSettings`: [worker.py:65](https://github.com/aadilsal/Evident/blob/6346e91077a99a5621b2c1d22f53538b00436745/engine/src/evident/service/worker.py#L65) → [worker.py:46](https://github.com/aadilsal/Evident/blob/6346e91077a99a5621b2c1d22f53538b00436745/engine/src/evident/service/worker.py#L46) → [pr.py:175](https://github.com/aadilsal/Evident/blob/6346e91077a99a5621b2c1d22f53538b00436745/engine/src/evident/service/pr.py#L175)
> - By file: `service/worker.py` (2), `service/pr.py` (1)
>
> **Couldn't verify**
>
> - What uses `WorkerSettings` ([worker.py:64](https://github.com/aadilsal/Evident/blob/6346e91077a99a5621b2c1d22f53538b00436745/engine/src/evident/service/worker.py#L64)), further up the chain
>
> **Review**
>
> - **Verify:** `run_pr` still works with the changed code
>   - **Reason:** it depends on the changed code, but isn't changed by this PR

The comment ends with a risk line, left out here because #4 is the pull request that corrected its wording.

When a change reaches nothing beyond its diff and leaves no open question next to it, Evident posts no comment. The result stays in the check run.

## Why

AI has made writing code much cheaper. It hasn't made checking it any cheaper. A diff shows what changed, not what depends on it, so reviewers work that out from memory or by searching.

Evident answers that one question with evidence. It isn't a code reviewer or a bug finder, it never blocks a merge, and the decision stays yours ([vision](docs/VISION.md)).

## How to read the result

- **Impact means a path exists in the code.** It doesn't mean something along that path is broken.
- **Risk is LOW, MEDIUM or HIGH, set by [rules](docs/risk-rules.md), never by a model.** LOW means no existing code that runs was changed and every changed file was read. It doesn't mean the change is safe to merge.
- **"Couldn't verify" is part of the answer.** Evident misses real impact, so finding nothing isn't proof that nothing is affected.

React components are followed where they're rendered by name, not when they're picked at runtime, and Evident can't see who uses your package from outside ([what it follows](docs/impact-taxonomy.md)).

## Try it

**On your own changes, from the terminal.** The PyPI release (0.3.0) is older than `evident diff`, so install from this repository:

```bash
uv tool install "evident-map @ git+https://github.com/aadilsal/Evident#subdirectory=engine"
evident diff HEAD~1 HEAD --no-llm    # what the last commit affects, with evidence and risk
```

It's static and read-only: it never runs your code and writes only inside `.evident/`. With `--no-llm` it doesn't call a model.

**On pull requests.** The GitHub App is in an internal beta on this repository and isn't open for installs yet. It runs with the model switched off and keeps nothing from a private repository ([how it handles code](docs/TRUST.md#what-evident-guarantees)).

## Supported stacks

Adapters are tree-sitter queries plus a small mapper ([ADR-0006](docs/adr/0006-adapter-architecture.md)). Each one ships with fixtures, tests and benchmark cases.

| Ecosystem                          | Frameworks                                                                    | ORMs                                                      | State               |
| ---------------------------------- | ----------------------------------------------------------------------------- | --------------------------------------------------------- | ------------------- |
| JS / TS                            | Next.js (App Router, server actions, middleware), Express, NestJS, Fastify    | Prisma, Drizzle, TypeORM, Mongoose                        | ✅ v1               |
| Python                             | Django (+ Django REST Framework), FastAPI, Flask                              | Django ORM, SQLAlchemy (incl. SQLModel, Flask-SQLAlchemy) | ✅ v1               |
| Any language                       | Universal layer: imports, SDK services, env vars, `docker-compose` containers |                                                           | ✅ JS/TS and Python |
| Java/Kotlin · PHP · Ruby · C# · Go | Spring Boot, Laravel, Rails, ASP.NET Core, Gin/Echo/Chi                       | JPA, Eloquent, ActiveRecord, EF Core, GORM                | After launch        |

Plus `tsconfig` path aliases and npm/pnpm/yarn workspaces.

## The architecture map

The same engine draws a map of a whole repository: every route, database table and external service it finds, and the code between them. It answers questions like _which routes write to the `User` table?_ and _where is Stripe called?_

**[Try it live → www.evident-pk.company](https://www.evident-pk.company)**

<!-- Swap for docs/assets/demo.gif: paste URL → map renders → click a route → request path lights up → evidence panel opens. -->
<img src="docs/assets/demo-placeholder.svg" alt="Evident demo: a request traced from route to database table, with the code for each hop" width="860">

Static analysis with [tree-sitter](https://tree-sitter.github.io/) extracts the facts. An LLM may then **group and label nodes that already exist**. Its output must reference real node IDs, and a validator rejects anything else.

<table>
<tr>
<td width="50%" valign="top">

### 🧾 Every edge has a receipt

Click any node or arrow to see the file, the line range and the highlighted snippet. A badge tells you whether it was **extracted** from code or **inferred** by grouping.

</td>
<td width="50%" valign="top">

### 🔦 Request tracer

Click a route and watch the path light up: **route → middleware → handler → service → model → table**, with the code for every hop in a side panel.

</td>
</tr>
<tr>
<td valign="top">

### 🩺 Architecture health checks

Findings with evidence, not lint noise:
_"`POST /api/users` writes to `User` with no auth middleware."_ Plus unvalidated request bodies, circular imports, unused models and undocumented env vars.

</td>
<td valign="top">

### 💥 Blast radius

Select a table, file or env var and everything that depends on it is highlighted. It answers the question you have before a refactor: _what depends on this?_

</td>
</tr>
<tr>
<td valign="top">

### 🤖 Built for agents too

One CLI, `evident`, with schema-valid `--json` on every command, plus a Claude skill that runs `impact` before it edits your models and cites `file:line` for every claim.

</td>
<td valign="top">

### 🗺️ A real, explorable graph

Not a static Mermaid image. A zoomable map built with React Flow and ELK auto-layout: filter by layer, collapse groups, follow a request end to end. Hosted, or local with `evident open`.

</td>
</tr>
</table>

### Map commands

[`evident-map`](https://pypi.org/project/evident-map/) is on PyPI. `symbol` is newer than that release, so it needs the [install from this repository](#try-it).

```bash
uv tool install evident-map    # or: pipx install evident-map / pip install evident-map
evident analyze .              # build or refresh .evident/graph.json
evident trace "POST /api/users"
evident impact User.email
evident find --writes Invoice
evident health --severity warning
evident show model:User
evident symbol process_payment  # what contains it, what it calls, what calls it; unknowns with reasons
```

`evident export --format md --out docs/architecture.md` writes a commit-stamped architecture report in which every row cites `file:line`; `--format json` prints the graph.

`evident open` serves the interactive map for the repo on `127.0.0.1` (no Node, nothing uploaded). `evident share` uploads the graph's metadata, never code, to the hosted viewer and prints an expiring link; it asks first, and `evident share --delete ID` removes it early.

Every command takes `--json`, `--limit`, `--depth`, `--no-llm` and `--repo PATH|URL`. Exit codes: `0` ok · `1` findings or no match · `2` usage error · `3` analysis error.

`uv run evident-bench` scores the engine against the labelled benchmark repos (cloned read-only at their pinned commits).

### Architecture map accuracy

**These numbers are for the map: how well Evident finds routes, models, services and the edges between them. They don't measure pull request analysis.** Those results aren't public yet. [TRUST.md](docs/TRUST.md#the-benchmark) says what will be published, and when.

Engine 0.5.0 on **21 repos it wasn't developed on**, three per supported framework:

| Category | Precision (95% interval) | Recall (95% interval) | Target |
| --- | :-: | :-: | :-: |
| Routes (359) | **91.0%** (76 to 100) | **61.8%** (38 to 88) | 90% / 85% |
| Models (75) | **89.7%** (68 to 100) | **81.3%** (61 to 97) | 90% / 85% |
| External services (12) | **100%** | **91.7%** (77 to 100) | tracked |
| Route → model read/write edges (125) | **100%** | **38.4%** (5 to 96) | 90% / 85% |

So what it draws is usually right, and it misses a lot: over a third of routes and most route → model edges on unfamiliar code. It's uneven, too: 11 of 19 repos have every route right, and a few are nearly empty. When a path can't be read, the route is drawn dashed instead of guessed. [Every failure and its cause](benchmark/held-out/README.md) is published.

How it's measured ([ADR-0009](docs/adr/0009-held-out-benchmark.md)): repos are picked by a fixed rule, labelled from source before the engine runs, and scored once on a frozen commit. A repo that leads to a fix moves out and is replaced. The labels were written by an AI assistant that also worked on the engine and are awaiting the owner's review.

A separate suite of 19 repos is used to _develop_ the engine. It scores about 100% by construction, so it's only a regression gate: CI fails if any metric drops by more than 2 points. Run both yourself: `cd engine && uv run evident-bench` and `uv run evident-bench --held-out`.

A GitDiagram baseline is planned. Method: [labelling guide](docs/labelling-guide.md). Results: the public [`/benchmarks`](https://www.evident-pk.company/benchmarks/) page.

### How the map is different

|                                     |                 Evident                  |     GitDiagram      |     DeepWiki     |      CodeBoarding      |
| ----------------------------------- | :--------------------------------------: | :-----------------: | :--------------: | :--------------------: |
| Source of truth                     |             Static analysis              | LLM over file tree  | LLM-written wiki |    LSP + LLM agents    |
| Level of detail                     |    Routes, handlers, tables, services    | Folders and modules |     Modules      | Modules and components |
| Line-level evidence on every edge   |                    ✅                    |          —          |        —         |           —            |
| End-to-end request tracing          |                    ✅                    |          —          |        —         |           —            |
| Interactive graph                   |              ✅ React Flow               |       Mermaid       |     Mermaid      |        Mermaid         |
| Published accuracy score, per stack |                    ✅                    |          —          |        —         |           —            |
| CLI + agent skill, fully offline    |                    ✅                    |          —          |        —         |           ✅           |
| Language breadth                    | Per-framework adapters, each benchmarked |         Any         |       Any        |          Many          |

Evident doesn't compete on breadth. Each stack it supports gets a dedicated adapter and its own published score, and every edge can be checked. Unsupported stacks still get the module and service map.

## Use with coding agents

One command adds the Evident skill to Claude Code, Codex, Cursor and other agents that read `SKILL.md`:

```bash
npx skills add aadilsal/Evident
```

The skill in [`skills/evident/`](skills/evident/SKILL.md) drives the CLI for you:

- Once per session it runs `evident analyze . --no-llm` (offline) and leads with a short summary.
- Before you edit a model, shared module, middleware or env var, it runs `evident impact` and tells you which routes are affected.
- It explains flows with `trace` and checks new routes with `health`.
- It cites `file:line` for every claim and flags inferred edges. It never claims a dependency the tool didn't return and never runs `share` unless you ask.

**Manual install:** copy `skills/evident/` into `.claude/skills/` (one project) or `~/.claude/skills/` (every project). Either way, if the `evident` CLI is missing, the skill asks before running `scripts/ensure_installed.sh` (or `.ps1` on Windows), which installs it from this repo.

**Does it help?** [`skill-tasks/`](skill-tasks/) runs 12 architecture questions over the fixture repos, twice each, with and without the skill, and grades the answers against expected facts and citations. On Claude Haiku: **24/24 passed with the skill, 21/24 without**, with about 5.0 vs 6.2 tool calls per task ([results](skill-tasks/results/latest.md)). Without the skill, the misses were dropped citations and missed Mongoose routes.

## How it works

```mermaid
flowchart LR
    C[evident CLI<br/>Claude skill] --> L
    U[Browser] -->|GitHub URL| W[Next.js app]
    W -->|submit / SSE progress| A[FastAPI]
    A -->|one job per commit| Q[(Redis queue)]
    Q --> K

    subgraph K[evident engine · six stages]
        direction LR
        S1[1 · Fetch<br/>shallow clone] --> S2[2 · Parse<br/>tree-sitter]
        S2 --> S3[3 · Extract<br/>universal layer<br/>+ adapters]
        S3 --> S4[4 · Link<br/>resolve imports<br/>build graph]
        S4 --> S5[5 · Analyse<br/>health checks]
        S5 --> S6[6 · Group<br/>LLM labels existing IDs<br/>validated, then saved]
    end
    L[local .evident/ cache] --- K

    K -->|versioned graph JSON| P[(Postgres<br/>cache by repo@sha)]
    A --> P
```

Five of the six stages are deterministic. The LLM stage can only label node IDs the engine already found, its output is validated before anything is saved, and `--no-llm` skips it entirely. Every graph conforms to a versioned [JSON Schema](schema/graph.schema.json), the single contract between the engine and every front-end.

**Safe by design:** Evident never runs the code it analyses. There's no `npm install`, no build and no scripts. Clones are shallow and size-capped, every job has a time limit, temp directories are wiped after each job, and every IP is rate limited. See the [threat model](docs/security.md).

## Quick start

**Hosted:** open [www.evident-pk.company](https://www.evident-pk.company), paste a public GitHub URL, or open a gallery map.

**From a clone:**

```bash
git clone https://github.com/aadilsal/Evident.git
cd Evident/engine
uv sync
uv run evident analyze /path/to/your/app     # add GROQ_API_KEY to the environment for LLM group names
```

The service (API, worker, Postgres, Redis) runs with Docker Compose:

```bash
cp .env.example .env                        # GROQ_API_KEY, POSTGRES_PASSWORD, ...
docker compose -f deploy/docker-compose.yml up --build
python engine/scripts/smoke_service.py      # submits a repo, follows the SSE stream, checks the graph
```

API docs: <http://localhost:8000/api/docs>.

The web app (`web/`) is a static Next.js export. Point it at an API with `NEXT_PUBLIC_API_URL`; without one it still serves the gallery, benchmarks and local maps:

```bash
cd web && npm ci
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev   # the API needs EVIDENT_CORS_ORIGINS=http://localhost:3000
npm run build:bundle                                    # build and copy the UI into the package for `evident open`
```

Working on the code instead? See [CONTRIBUTING.md](CONTRIBUTING.md).

## Tech stack

| Layer                 | Technology                                                                                                                                                                                                                                                                                                                             |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Analysis engine + CLI | Python 3.12, tree-sitter (per-language grammars), custom import resolver, adapter registry                                                                                                                                                                                                                                             |
| Agent integration     | Agent skill (`skills/evident/`, `npx skills add aadilsal/Evident`) for Claude Code, Codex, Cursor and more; MCP server in v2                                                                                                                                                                                                           |
| API                   | FastAPI, Server-Sent Events, auto-generated OpenAPI docs                                                                                                                                                                                                                                                                               |
| Jobs                  | arq on Redis; each analysis in a child process killed at the job timeout                                                                                                                                                                                                                                                               |
| Storage               | Postgres (jobs, cached graphs, findings, benchmark history)                                                                                                                                                                                                                                                                            |
| AI                    | Groq (free tier, `openai/gpt-oss-20b` by default): one call per uncached commit, IDs and labels only (never code), validated against node IDs, directory-group fallback                                                                                                                                                                |
| Frontend              | Next.js static export, TypeScript, React Flow, ELK.js (orthogonal routing, Web Worker), anime.js, Shiki, Tailwind v4 with tokens generated from DESIGN.md; the same build is bundled into the pip package for `evident open`                                                                                                           |
| Infra                 | Site on Vercel (`www.evident-pk.company`); API, worker, Postgres and Redis in Docker Compose on one AWS EC2 server with Caddy for HTTPS (`api.evident-pk.company`); secrets in SSM Parameter Store; nightly backups to S3 ([ADR-0008](docs/adr/0008-static-web-on-vercel-api-on-one-server.md), [runbook](docs/runbook/deployment.md)) |
| Quality               | ruff, mypy, pytest, ESLint, Prettier, Vitest (TS queries checked against the CLI's answers), pre-commit, Conventional Commits, benchmark gate in CI (Linux + Windows)                                                                                                                                                                  |

## Roadmap

- **v1 (shipped), the architecture map:** engine + JS/TS and Python adapters, CLI, Claude skill, five views (system overview, route map, data model, request tracer, health findings), blast radius, live progress, featured gallery, PNG/SVG/Markdown/JSON exports, "report a wrong edge"
- **Now: pull request impact** ([ADR-0010](docs/adr/0010-pr-impact-analysis-next.md)):
  - **Built:** `evident diff`, analysis coverage (how much of the code Evident resolved, never presented as accuracy), risk levels set by rules ([ADR-0011](docs/adr/0011-risk-levels-and-coverage-not-confidence.md), [ADR-0016](docs/adr/0016-a-low-must-be-earned.md))
  - **Internal beta:** the GitHub App, one check run and at most one comment per pull request ([ADR-0012](docs/adr/0012-github-app-first.md), [ADR-0013](docs/adr/0013-private-repos-on-the-single-server.md))
  - **Next:** a private beta with outside teams, and the change-impact benchmark published, misses included
- **Later:** _Ask the map_, commit time machine, README embed, onboarding tour, more exports, MCP server
- **Adapters, as users need them:** Spring Boot → Laravel → Rails → ASP.NET Core → Go

Full scope and rationale: [PRD](docs/PRD.md) · [Architecture](docs/architecture.md) · [Decision records](docs/adr/)

## Documentation

| Doc                                                                                  | What's in it                                                                           |
| ------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------- |
| [Trust](docs/TRUST.md) · [Vision](docs/VISION.md) | What Evident promises and doesn't · why it exists |
| [Risk rules](docs/risk-rules.md) · [What impact follows](docs/impact-taxonomy.md) | What sets LOW, MEDIUM and HIGH · which relationships count as impact |
| [PRD](docs/PRD.md)                                                                   | Users, requirements, success metrics, milestones                                       |
| [Architecture](docs/architecture.md) · [Essentials](docs/architecture-essentials.md) | Full system design · the one-page rules                                                |
| [Graph schema](schema/)                                                              | The engine ↔ front-end contract                                                        |
| [DESIGN.md](DESIGN.md)                                                               | Visual design system: tokens, components, motion rules                                 |
| [ADRs](docs/adr/)                                                                    | Python + tree-sitter, React Flow, ID-only LLM, self-hosting, CLI-first, adapters, Groq, held-out benchmark, PR impact analysis, risk levels, GitHub App, private repos |
| [Labelling guide](docs/labelling-guide.md)                                           | How ground truth is counted                                                            |
| [Threat model](docs/security.md) · [Security policy](SECURITY.md)                    | Analysing untrusted repos safely; share-data rules                                     |

## Contributing

Issues and PRs are welcome, and **"the map is wrong" reports are the most valuable kind**. Use the _Incorrect map_ issue template with the repo URL and commit, and each one becomes a benchmark case. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
