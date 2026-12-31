# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Notes on changed lines.** Each changed function or value that's used outside the pull request gets a short note on a line the diff shows: where it's used, with the quoted line. Up to 5, posted as one review that only comments: it never approves or requests changes. A push that leaves the notes the same doesn't post them again, and a note someone replied to stays
- **The website has a sitemap, robots.txt, a 404 page and a preview image for shared links**

### Changed

- **The GitHub App is public:** any GitHub account can install it, free during the beta. The terms say so
- **An analysis on the site:** [What Evident reports on ten PRs that needed fixing after merge](https://www.evident-pk.company/analyses/ten-prs-that-needed-fixing/), with its own description, date and `TechArticle` JSON-LD, in the sitemap
- **An install guide** at [/install/](https://www.evident-pk.company/install/): from the install button to the first comment, the permissions, the limits (languages, 10,000 source files, 200 MB, 300 seconds, 60 commits an hour) and how to uninstall; linked from the home page and in the sitemap
- **A live demo:** [aadilsal/evident-demo](https://github.com/aadilsal/evident-demo), a small Express + Prisma bookshop with the App installed; its [first pull request](https://github.com/aadilsal/evident-demo/pull/1) shows a real comment, and the home page links to it under the example
- **Search basics on the site:** every page has its own 150–160 character description and a canonical link; the home page describes the App and its maker as JSON-LD (`SoftwareApplication`, free, and `Organization`); the sitemap gives each page the date of the last commit that changed it
- **The home page leads with the GitHub App:** an install button, the comment Evident posted on one of its own pull requests, how it works, and what it does and doesn't promise. The architecture map moved to its own page, [/architecture-map/](https://www.evident-pk.company/architecture-map/), linked in one line from home and in the sitemap; there is an Install link in the header
- **The PR comment leads with where the change leaves the code.** When everything the change reaches is already on screen (for example the route this PR edits), it's one line: the level, what uses the change, and what Evident couldn't follow. Otherwise it opens with the level and how many entry points (routes, commands, start-up code, stored data) the change reaches outside the PR, then a table of them with the shortest way there and the line; "Before you approve" only when something specific follows from the change; and one line on how far Evident looked: files read, what it followed, and each thing it couldn't follow. The path, every affected function, what changed and the rules are folded. A changed value's old and new value stays at the top. The comment ends with three boxes to tick (changed what I reviewed, already knew, false alarm) instead of reactions. Evident still never approves or rejects a pull request
- **The privacy policy and terms cover the GitHub App:** what it fetches, that it keeps no code or results, what the job queue keeps for an hour, and that uninstalling leaves nothing to delete
- **One installation can queue at most 60 pull request commits an hour** (`EVIDENT_PR_LIMIT_PER_HOUR`), so one busy account can't hold up everyone else's analyses
- **Internal errors in the App are logged** with where they happened, and never with the message, which could hold a secret

- **The PR comment is written for a reviewer who didn't write the code.** A table comes first: what changed, the old and new value of a constant, and how many places outside the pull request use it. Then the specific thing to check with up to three lines of code, and the risk level with its main reason. The full list, a diagram of the path, what Evident couldn't check and the rules behind the level are folded. The analysis and the risk rules are the same
- **Uses that decide something come first.** Lines that compare, branch on or look something up by the changed value rank above lines that only print, format or return it. Distance breaks ties
- **"Check:" appears only for something specific:** a comparison or lookup on a changed value, a removed name still in use, a changed or removed route, or a changed model with no migration
- **The App posts no comment when nothing outside the pull request uses the change and there's nothing specific to check.** The check run still has the result. On the 71 regression PRs, 56 would get a comment, compared with 55 before
- **The comment and the check run now quote lines of code** from the pull request's own repository. Values that look like secrets are replaced with `…`, and links in the repository are never followed

### Fixed

- **A changed handler gets a comment when the diff doesn't show its route.** The App treated the route as already visible, and posted nothing when nothing else used the change. A route now counts as visible only when the line that registers it is in the diff, or within the three lines GitHub shows around a change. The risk level was right, and the check run named the route

## [0.6.2] - 2026-12-16

### Fixed

- **An edited constant is no longer called new.** Changing `TIMEOUT = 5` to `TIMEOUT = 50` counted as "new code nothing uses yet", so with no visible use of it the change came out LOW. It's now an unknown, and MEDIUM. Found on our own version bump (#18)

## [0.6.1] - 2026-12-16

### Fixed

- **The GitHub App says why it couldn't analyse a pull request.** The check run, title included, now names the limit that was hit and its value: source files, size, time or memory. Before, a repository over 10,000 source files got "analysis failed" and nothing else. `evident` in the terminal uses the same words
- **The GitHub App measures what it fetches, not the repository's history.** The 200 MB limit now applies to the files in the pull request's head commit. Before, it used GitHub's repository size, which counts every past version, so it refused repositories whose files fit
- **Angular templates are reported as not read.** `evident diff` follows an Angular project's TypeScript but not its templates (`templateUrl` files or inline `template` strings), and it didn't say so. When a change reaches a file that imports `@angular/core`, it now says that which templates use the code is unknown (risk rule `unknown-dependents`). A warning only: no template is read, and the impact found is unchanged

## [0.6.0] - 2026-12-16

The first release on PyPI since 0.3.0. It includes everything under 0.5.0 below, which was never published.

### Added

- **GitHub App, MVP** ([ADR-0012](docs/adr/0012-github-app-first.md), [runbook](docs/runbook/github-app.md)): a pull request gets a check run (`success` or `neutral`, never `failure`) and, only when there's something beyond the diff, one sticky comment with the impact, its evidence and what couldn't be verified (draft 3). The webhook is signature-checked; each job uses a token for one repository, fetches two commits, analyses them in a child process with the LLM off, and keeps nothing. In internal beta on this repository only
- **The App comments less** (first beta PR): functions in files the PR already changes are left out of the comment, so it names only callers a reviewer can't see. A comment is posted only for something outside the diff or an open question next to it. Files Evident can't read, edits outside any function and callers further up the chain stay in the check run. On the 71 regression PRs, 55 would get a comment, down from 66
- **The comment leads with where a mistake would show up** (draft 4): "If this change is wrong, it shows up in 2 routes under `/api/auth` this PR doesn't edit", then one sentence saying why, built from the evidence chain ("`run_pr` isn't changed by this PR, but it calls `render`, which calls the changed `_plural`"). Areas come from paths only: route prefixes and files. Fixes are suggested only where they follow by logic: a removed function still in use (remove the uses, or restore it) and a removed route
- **A review step from the finding:** the comment ends with where to look first, named from the evidence ("**Verify:** `run_pr` still works with the updated `_plural`. **Reason:** it depends on `_plural`, but isn't changed by this PR"). It never says the change is wrong and never guesses what the code is for
- **Three silent losses now warn** (blind cohort 2, F-035 to F-037; warnings only, the impact found is unchanged): changed code handed to package middleware in `app.use(cors(options))` says every route behind it may be affected; a changed method whose only callers are possible ones (an unknown receiver) is reported as having no certain dependent; and calls on objects of unknown type whose method name more than three classes share (`many-receivers`) are listed when a method with that name is reached, instead of being dropped
- **A LOW must be earned** ([ADR-0016](docs/adr/0016-a-low-must-be-earned.md)). LOW now means that no existing code that runs was changed and every changed file was read. Anything else ends at something with a name (a route, start-up, a command, a package's users) or is reported as unknown. LOW is rare as a result. The output also says what a level rests on: impact Evident found, or something it couldn't rule out (`riskBasis`)
- **Commands and packages** (graph schema 1.10.0, `entryPoints`): launch commands and scripts are read from `package.json`, `pyproject.toml`, Dockerfiles and similar, as text. New risk rules `command-impact`, `external-users` (a published package offers the changed code; Evident names the package, never its users) and `launch-config`
- **React components:** rendering a component is a relationship, through `memo`, `forwardRef`, `lazy` and `next/dynamic`, up to the page. `generateMetadata` and similar exports belong to their Next.js route. Components picked at runtime, render props and unknown higher-order components still aren't followed
- **Removed routes** are reported with their method, path and base-version line (risk rule `removed-route`, HIGH), apart from routes that are still served and affected
- **Calls Evident can't pin down are reported, not dropped:** a method called on an object of unknown class, or replaced in a subclass, makes the caller possible impact with the reason
- More relationships: both arms of a condition, methods of an object built in place (`Report(x).build()`), decorators, base classes, functions held by CommonJS objects and singletons, inline `require('./x').f()`, path aliases from `package.json` (`imports`, `_moduleAliases`), and routes behind a changed middleware (possible)
- Docstrings and TypeScript `interface` and `type` declarations don't count as changes, and deleting a function no longer marks the one above it
- Benchmark: every open miss is listed with its evidence and kind of gap (`benchmark/miss-log.yaml`), labels can be corrected without touching the originals (`benchmark/label-audit-1.md`), and the rule for the next blind cohort scores applications and libraries separately ([selection v2](benchmark/repository-selection-v2.md))
- **Start-up impact** in `evident diff` (risk rule `startup-impact`, MEDIUM): a change that runs when the app starts is never LOW, even when no route uses it
- **Module-level objects and constants** (graph schema 1.9.0: `reads` relations, resolved `binding` symbols): a changed constant reaches the code that reads it, a changed constructor reaches the objects built with it, and handlers made by a factory reach their route. Code that only reads an object built from something changed is reported as possible (low), not certain
- **Model changes by field:** changing a field is certain impact only for code that writes the model or names the field. Adding a method to a model no longer flags every route that uses it
- Changing the module a name is imported from counts as a change to the functions that use it; rewriting import paths doesn't
- The benchmark holds out whole repositories from now on ([ADR-0015](docs/adr/0015-repository-level-holdout.md)). The first cohort, seven repositories Evident was never developed on, has been run once. It found two silent LOWs: a library's public component, and a command that starts the app (both fixed since; the score stands)
- **Formatting isn't a change** in `evident diff`: hunks that leave the code as it was (checked on the syntax tree, not with `git diff -w`, which would call a Python re-indent harmless) no longer mark symbols as changed, so running a formatter is LOW. The output says how many there were
- Fixed in `evident diff`: every line that calls a changed function can reach a route, not only the first; a nested function reaches the function around it; `@overload` stubs and their implementation are one symbol; an edited one-line function is no longer taken for a new one; evidence paths keep file names with hyphens
- `engine/scripts/impact_dashboard.py`: one local HTML page of benchmark runs for development (nothing is uploaded)
- Risk rule **`truncated-impact`** (MEDIUM): when impact stops at a hub or the depth limit with callers left, the change can't be LOW. Before, editing a helper with more than 25 callers could be LOW with "no route is affected"
- **`references` relations** (graph schema 1.7.0, CLI 1.6.0): a first-party function, method or class handed on as a value (a route registered by reference, `add_node('chat', self._chat)`, an object of handlers, a returned function, a closure passed by name) is a dependency, and impact follows it. A call or reference on a route's registration line makes that route affected
- **Unknown dependents** (risk rule `unknown-dependents`, MEDIUM): changed public code with no caller, reference or route, or an impact chain that stops at a method or nested function nothing visibly uses, is reported as unknown, never passed as LOW. The first benchmark PRs exposed the problem: changes like these came out as silent LOWs
- **Change-impact benchmark** ([docs/benchmark-methodology.md](docs/benchmark-methodology.md), locked before any PR was chosen): `python -m evident.prbench select|run` clones the development repos with full history (blob-less, read-only, hooks off), selects merged PRs by a fixed rule (30 selected; every candidate and rejection reason in `benchmark/prs/selection.json`), and scores `evident diff` against labels committed before it runs. Regression Sets v1 and v2 (pr-001..030) are frozen; the second Validation Set (pr-031..050) was labelled blind, committed, then run once. `summarize()` reports both sets side by side with risk distribution, LOW precision and silent LOW (scorer v0.4: a LOW on a change to whether the app starts counts as silent). The second set found two silent LOWs, both in code that runs when the app starts (fixed since; the score stands). Results are internal for now; misses go to `benchmark/failure-log.yaml`. `score_pr` v0.2 counts items the change itself edits and doesn't score module-level claims (scorer history in the methodology)
- **Change risk assessment** in `evident diff`: LOW / MEDIUM / HIGH set by deterministic rules (`dangling-reference` HIGH; `unknown-path`, `public-entry-point`, `low-coverage`, `database-impact`, `sensitive-service` MEDIUM; `blast-radius` INFO), each reason with evidence; LOW lists what was checked. Exit `1` at MEDIUM or above, `--fail-on high|never` to change it. Rules: [docs/risk-rules.md](docs/risk-rules.md); code in `engine/src/evident/risk/`. Blank, comment and import lines count as mapped; files the analysis excludes (tests, bundles) are out of scope for the diff, so test functions are no longer reported as removed
- **`evident diff [base] [head]`** (CLI schema 1.5.0): what a change touches and may affect. Changed lines map to the innermost symbol or route/model/middleware they touch; new symbols are marked; removed symbols are found in the base version, and code still calling them is reported as dangling. Impact follows [docs/impact-taxonomy.md](docs/impact-taxonomy.md): affected routes and callers with high / medium / low confidence and the evidence path from each down to the change; what the changed code touches; its component; and its unknowns. Anything reached through an unresolved hop stays low and names the unknown; hubs (more than 25 callers) and paths deeper than 4 aren't expanded, and the output says so. Analysis coverage covers the change itself (hunks mapped, calls resolved). Git runs read-only, with external diff tools and textconv off. Untracked files aren't included yet
- `factory` on suspected bindings (graph schema 1.6.0), so a change to a factory reaches the binding's callers as possible impact
- `evident.bench.score_pr`: impact recall, precision, path quality and unknown rate for the PR benchmark
- **Symbol relations** (graph schema 1.5.0): `contains`, `imports` and `calls` between symbols, each with evidence and a status. A first-party call Evident can't resolve is kept as `unresolved` with a reason: `dynamic-definition` (a factory-made callable), `dynamic-dispatch` (`obj[name]()`, `getattr(o, n)()`), `unknown-export`, `unresolved-member`, `indirect-binding` (an alias picked by a branch). Calls into packages and built-ins are out of scope, and so are members inherited through a base class and Python names from the stdlib or a declared dependency, even when a first-party file shares the module's name. New `calls` coverage category. Development repos: 9,858 first-party call sites, 9,796 resolved, 62 unknown, every unknown reviewed; held-out: 3,564, 3,439 resolved; a random sample of resolved calls was all correct. Edge rules: [docs/edge-taxonomy.md](docs/edge-taxonomy.md)
- **`evident symbol <name>`** (CLI schema 1.4.0): what contains a symbol, what it calls, what calls it, its model reads and writes through the map, and the analysis coverage of its calls with each unknown's reason. The skill runs it before editing a function
- Minified files (`*.min.js`) are skipped, as the architecture doc already said; vendored bundles were being parsed
- **Symbol inventory** (graph schema 1.4.0): every named function, method and class, with its definition's line range and a status. `resolved` symbols link to their graph node when they are one (a handler, a middleware, a model binding). A name that's called like a function but bound to a factory's result (`handler = create_handler()`, `buttonVariants = cva(...)`) is `suspected`, not dropped, and runtime name bindings (`globals()[x] = f`, `setattr(builtins, x, f)`, `exec`, `exports[x] = f`) are reported in a new `symbols` coverage category. All repos listed for development: 5,964 symbols, 25 suspected (the 19 scored ones: 4,487, symbols coverage 99.6%); held-out: 4,360, 28 suspected; every suspected one checked by hand. `evident share` leaves the inventory out of uploads (size cap). Engine `0.6.0-dev.6`
- **Analysis coverage** on every graph (graph schema 1.3.0, CLI schema 1.3.0): for files, imports and routes, how many the engine found and resolved, the count per reason, and every unresolved item with its file and line (`parse-error`, `too-large`, `unsupported-language`, `not-found`, `unresolved-alias`, `unresolved-workspace`, `dynamic-import`, `dynamic-path`, `unconfirmed-path`, …), plus gaps it can't count, such as a framework with no adapter. `analyze` prints it, `--json` carries the counts, and the map's rail shows it. It's labelled analysis coverage, never accuracy, and a percentage rounds down so 100% means nothing is unresolved
- Non-literal `import(x)`, `require(x)`, `importlib.import_module(x)` and `__import__(x)` are recorded, so they show up as unresolved imports instead of disappearing
- The skill says what the map couldn't see when an answer depends on it
- Coverage trend: `evident-bench` records analysis coverage per repo and in total, prints it against the baseline engine (reported, not gated: a wider engine can lower a ratio while getting better), and keeps the ratios in history entries. The baseline now carries coverage (dependencies 94.2%, files 100%, routes 99.9% on the 19 development repos; scores unchanged)
- **Silent misses become visible** (failure class H): route-shaped code that no route points back to (route decorators, `app.get('/x', h)` on a server framework, DRF `router.register('x', ViewSet)`, Django `path('x', view)`, `add_url_rule`/`add_api_route`) is reported as `unrecognised-registration` in route coverage. HTTP clients, test and example folders, and non-path decorator strings are ignored. Held-out: coverage now flags 7 of 7 repos with route recall below 90% (was 5 of 7), and route coverage is 64.4% (234/363); recall is unchanged, as intended. Engine `0.6.0-dev.4`
- `test_packaged_schema_copy_matches_the_contract` ignores line endings, so a Windows checkout can't fail it (git normalises them on commit)
- Honesty metric in `evident-bench`: among repos where real recall is below 90%, how many did analysis coverage flag, and which were silent misses (output looked complete). Held-out, engine 0.6.0-dev.1: route coverage 70.9% (234/330), and coverage flagged 5 of 7 low-recall repos; silent: Buuntu/fastapi-react, pinry/pinry, whose missed routes never entered the discovered set
- `benchmark/failure-taxonomy.md` (every miss gets a class before it's fixed; held-out misses classified) and the PR benchmark scaffold (`benchmark/prs.yaml`, `benchmark/prs/README.md`)

### Docs

- Next direction: PR impact analysis. Evident is positioned as the AI trust layer for software changes. ADR-0010 (PR impact analysis as a diff on the graph, MVP 0.1 `evident diff`, MVP 0.2 GitHub App), ADR-0011 (LOW / MEDIUM / HIGH risk levels and per-category coverage instead of a confidence percentage), ADR-0012 (GitHub App first), ADR-0013 (private repos on the existing single server). PRD §11, README pitch and roadmap updated
- ADR-0014: the static site moves from Vercel Hobby to Cloudflare Pages before Evident charges anyone (not yet carried out)

### Changed

- Landing page and site metadata repositioned: "Ship AI-generated code with confidence", the AI trust layer for software changes. The copy says plainly that PR impact analysis is next, not shipped

### Fixed

- **The App's risk line contradicted its own headline:** it could say "nothing certain was found" under a list of functions the change reaches. It now names the rules that raised the level ("Risk: MEDIUM, not LOW because what uses part of this code couldn't be verified"). The level itself is unchanged
- **`evident diff` had the same contradiction:** its first line could say "no certain impact" above a list of affected functions. It now says that it found code the change reaches and that the level rests on what it couldn't verify. The level, `riskBasis` and exit code are unchanged
- The README leads with pull request impact and a real comment, labels its accuracy table as the architecture map's
- `evident share --delete ID` failed for about 1 link in 64, when its random ID started with `-`. New IDs can't, and the printed command uses `--delete=ID`, which works for older links too

## [0.5.0] - 2026-11-23 (not published)

This version number was set in the code but never released to PyPI or GitHub. Its changes first shipped in 0.6.0.

Found by running 0.3.0 on nine well-known apps outside the benchmark: the handlers were found, but six of the nine lost their URL prefixes. Cached maps are rebuilt. 0.4.0 was an engine version used for benchmarking and was never released.

### Fixed

- Prefixes that aren't plain literals are resolved in every framework: constants, config tables, settings classes, f-strings and templates, and env defaults. A prefix that can't be read makes its routes `dynamic` (drawn dashed) instead of wrong at confidence 1.0
- Django: `path(prefix, include(...))` no longer drops everything under it; `include(list)`, `include((list, "ns"))`, `include([...])` and `include(module)` are followed, and included lists aren't also drawn at the top level
- Express: chained routers (`export default Router().use('/api', api)`), mounts in a loop over a literal list, `routes(app)` / `require('./routes')(app)`, and `require('express').Router()`
- Fastify: `@fastify/autoload` folder prefixes, `withTypeProvider()`
- Flask and FastAPI: `init_app(app)` / `register_routes(app)` helpers, routers included in a loop, `{param}` in prefixes
- NestJS: global prefixes and controller paths from constants
- SQLModel: request and response schemas without `table=True` are not models
- CommonJS barrels (`module.exports.User = require('./user')`) keep their call and read/write edges
- Test code is out of scope, as the labelling guide says: no routes, models or edges from tests. `.well-known` folders are no longer skipped
- Route→model edges: models reached through a module (`models.User`) or an alias, reads inside inherited classmethods, `session.add(Model(...))`, objects loaded with `session.get`; services held by a module, by `self.x` or injected as a typed parameter; methods inherited from first-party bases; Mongoose schema methods and statics. A model picked by a branch gets no edge rather than a guess
- NestJS: `RouterModule.register` prefixes, and a comment after a decorator no longer drops the route
- Settings assigned in `__init__` resolve as prefixes

### Changed

- Held-out score of 0.5.0: routes 91.0% / 61.8%, models 89.7% / 81.3%, edges 100% / 38.4% (precision / recall, 21 repos). The edge fixes above did not change any score on the four newly selected repos
- Four held-out repos (nyaa, fastapi-langgraph, nestjs-project-structure, node-express-mongoose-demo) drove these fixes and moved to the regression suite (19 repos)
- A supported framework with no recognised routes is reported in `stack.message` instead of passing silently
- Published accuracy is now measured on 21 held-out repos the engine wasn't developed on (ADR-0009), with intervals and every miss; the previous 100% was on repos the engine had been fixed against. `evident-bench --held-out` runs it, and the README and site quote it
- Labelling guide: prefix certainty, and constant, loop and chained registrations are now required rather than optional

## [0.3.0] - 2026-11-16

### Added

- **Phase 5 (Launch):** the site is live at [www.evident-pk.company](https://www.evident-pk.company) (Vercel) with the API at `api.evident-pk.company` (AWS EC2, Docker Compose, Caddy, nightly S3 backups, uptime checks every 15 minutes)
- Benchmark: 15 labelled repos, 7 of them public open-source apps (TypeORM, Fastify, Drizzle, Flask/SQLAlchemy, Mongoose, NestJS, FastAPI); 100% precision and recall in every category. A repo may leave a category unlabelled (`unlabelled: [edges]`)
- Release workflow: tags publish the wheel with the map UI to PyPI (trusted publishing), multi-arch images to GHCR, and a GitHub release
- Landing page that explains Evident in 30 seconds, the "Route e" logo, a simpler hero map, the coding-agent skill install command, a transit-line analysis progress animation, a Back button on every page after the first, and Vercel Web Analytics on the hosted site only (no cookies; not in `evident open`)
- `docs/writing-an-adapter.md`, the deployment runbook, ADR-0008
- Gallery: 12 pre-analysed maps, adding the 7 public open-source benchmark repos, each credited to its authors with its licence

### Fixed

- Express: routers built by callback factories (`createRouter((router) => ...)`) and inline param patterns (`/:id([0-9]+)` → `/:id`)
- Fastify: nested prefixes inside inline plugins (`register(async (api) => ...)`)
- Flask: blueprints registered in a loop over lists, `Flask` subclasses as apps, function-local imports
- FastAPI: app factories with local routers, routers returned by a builder function, and routes on nested functions
- SQLAlchemy: `__abstract__` bases are not models; reads through inherited classmethods (`User.first_by` → `cls.query`)
- The benchmark no longer crashes on Windows when a labeller's clone folder is missing
- The sdist carries the bundled map UI, so wheels built from it (`uv build`) include `evident open`'s UI
- A job that finished after its deadline was accepted; the timeout is now enforced first

### Changed

- The cache is keyed to engine `0.3.0`, so earlier `.evident/` caches are rebuilt on first run

## [0.2.0] - unreleased snapshot of Phases 1–4

### Added

- **Phase 4 (Interface) complete:** `web/`, a Next.js static export (ADR-0008) that runs on Vercel and inside the pip package:
  - map UI with five views (system overview with collapsible LLM groups, route map, data model, request tracer, blast radius) plus a focus view for findings;
  - ELK orthogonal layout in a Web Worker, drawn along ELK's routes;
  - evidence panel with Shiki-highlighted snippets at the pinned commit and GitHub permalinks;
  - hop-by-hop trace animation (anime.js), layer filters, ⌘K search, commit-pinned permalinks, light and dark themes, a mobile layout and an unsupported-stack screen;
  - exports: PNG/SVG of the current view (stamped with repo, SHA and date), graph JSON, and a printable architecture report (PDF);
  - "report a wrong node/edge"
- Site pages:
  - a landing page with a live, clickable gallery map;
  - a gallery of 5 pre-analysed repos (static JSON, LLM-grouped);
  - `/benchmarks` with per-category tables and an F1 history chart;
  - supported stacks with per-adapter scores;
  - live analysis progress over SSE (a six-stop transit line);
  - privacy and terms
- Design tokens generated from DESIGN.md and TS types generated from the schema, with a CI check; Vitest checks trace and impact against goldens produced by the engine
- `evident open`: serves the bundled UI on `127.0.0.1`. It serves only files the graph cites, refuses symlinks and foreign `Host` headers, and sends a CSP
- `evident share`: an opt-in, metadata-only upload with an expiring link; `--delete` removes it with the saved token
- API:
  - `POST/GET/DELETE /api/shares`, validated against the packaged schema, size-capped and rate-limited;
  - `POST /api/reports`;
  - CORS for the site's exact origins (`EVIDENT_CORS_ORIGINS`), and `EVIDENT_PUBLIC_URL` for share links
- `evident-bench --history` appends a point per Evident commit (`benchmark/results/history.json`)
- `engine/scripts/build_gallery.py`; CI job for `web/` (generated-file check, Prettier, ESLint, typecheck, tests, build); `web/vercel.json` security headers
- ADR-0008: the static web app runs on Vercel, and the API and workers run on one server
- **Phase 3 (Service) complete:** `evident.service` (`pip install evident-map[service]`): FastAPI API (`POST /api/analyses`, status, SSE events, immutable graphs, gallery, benchmarks, health, OpenAPI at `/api/docs`), arq worker running each analysis in a child process with a hard timeout, Postgres store (jobs, graphs, findings, benchmark runs), Redis broker (queue, progress pub/sub, per-IP-hash rate limits), job dedupe per commit, temp-dir sweeper; `engine/Dockerfile`, hardened `deploy/docker-compose.yml`, `scripts/smoke_service.py`, and a CI job that runs it end to end against Postgres and Redis
- LLM grouping (ADR-0003/0007): Groq client behind a provider interface, compact `key|type|label|path` prompt under a size budget, strict validator (existing IDs only, one group per node), same-file and same-directory propagation, 429 retry, directory-group fallback; `analyze` progress hooks per stage
- Python support: tree-sitter Python summaries, module resolution (relative, dotted, packages, submodules), Python SDK catalogue, env reads (`os.environ`, `os.getenv`), request-body reads; adapters for FastAPI, Flask, Django (URLconf, class views, DRF routers and actions), Django ORM and SQLAlchemy (incl. SQLModel and Flask-SQLAlchemy)
- Benchmark: Insight-OS, SpotterTruckLogging and JobFinder labelled (8 repos, 100% P/R per category); the runner retries a failed fetch, reuses verified local clones, and refuses to trust a partial run
- Graph schema `1.2.0` (`fastapi`/`flask`/`django` frameworks, `django-orm`/`sqlalchemy` ORMs); `GITHUB_TOKEN` for GitHub metadata calls
- **Phase 2 (Claude skill) complete:** `skills/evident/` with `SKILL.md` and `ensure_installed.sh`/`.ps1` (installs from the official repo until PyPI). Skill-task evals: 24/24 with the skill vs 21/24 without (Claude Haiku, 12 tasks x 2 runs)
- `skill-tasks/`: 12 graded agent tasks and an isolated `claude -p` runner (project settings only, no MCP, tools limited to `evident` and read-only commands)
- `evident export --format md|json [--out FILE]`: commit-stamped architecture report with GitHub permalinks, or the graph JSON
- `analyze` is summary-first: top routes, models, services and findings with `file:line` (also as `--json` results)
- CLI output schema `1.2.0` (`export` command); package version `0.2.0`; CLI streams are UTF-8 on Windows
- **Phase 1 (Engine) complete, Gate A met:** 100% precision and recall on routes, models, services and route→model edges across the first 5 labelled repos
- tree-sitter parsing (TS/TSX/JS) and a cacheable per-file summary: imports, exports, CommonJS, scopes, calls, locals, decorators, env reads, request-body reads
- Linker: relative, `tsconfig`/`jsconfig` path and workspace module resolution; symbol resolution through re-exports and `export *`; package taint tracking (Prisma client, SDK bindings); NestJS-style `this.field.method()` resolution
- Adapters (ADR-0006 registry): Next.js App Router (routes, pages, layouts, server actions, `middleware.ts` matchers), Express (mount prefixes, factory routers, `use` ordering, `route()` chains, wrappers), NestJS (controllers, global prefix, guards), Fastify (plugins, prefixes, hooks, `route()`), Prisma (models, relations, nested writes), Drizzle, TypeORM, Mongoose
- Universal layer: module graph, SDK service catalogue, env vars with `.env.example` documentation, `docker-compose` containers (values never read), stack detection for JS, Python, Java, Go, PHP, Ruby and .NET manifests, plus a fallback message for unsupported stacks
- Health rule `unvalidated-body`; auth detection for middleware and handlers
- `evident-bench`: labelling-guide scoring per category and per adapter, hallucination rate, `--baseline` gate (>2 points fails); ground truth for 5 repos and a committed baseline
- `.pre-commit-config.yaml` (ruff, prettier, schema validation, gitleaks, Conventional Commits) and a CI workflow (pre-commit; mypy + pytest on Linux and Windows; benchmark gate)
- `.env.example` (`GROQ_API_KEY`)
- Project documentation: PRD, architecture, threat model, ADRs 0001–0004, benchmark labelling guide, DESIGN.md
- Graph JSON Schema `1.1.0` (`container` nodes, `stack`, `action:` paths, `orm`, `checksAuth`, `bodyLine`, `validatesBody`) with a validated example; CLI output schema `1.1.0` (`stats.stack`); `local` host for folders
- `evident-map` package (imports as `evident`): `analyze`, `trace`, `impact`, `find`, `health`, `show` with `--json`, exit codes 0–3, an incremental `.evident/` cache, a safe GitHub clone (shallow, or an exact pinned commit) and five health rules
- Repo standards: ruff and mypy config, Prettier, EditorConfig, Conventional Commits, issue and PR templates
- ADR 0005 (CLI-first, three front-ends), ADR 0006 (adapter architecture, wider v1 scope), ADR 0007 (Groq for grouping)
- `benchmark/repos.yaml` with pinned candidate repos and a ground-truth template; share-data and local-mode rules in `docs/security.md`

### Changed

- PRD, architecture, README and labelling guide now match the feature tracker's v1 scope: JS/TS + Python adapters, CLI, Claude skill
- Docker images build from the repo root (`docker build -f engine/Dockerfile .`). The package ships a copy of the graph schema, and a test keeps it identical to `schema/graph.schema.json`
- The skill offers `evident open` and covers the Python stacks; the CLI and package descriptions no longer say JS/TS only
- Compose services restart unless stopped

### Fixed

- A cache hit returned directory groups from an earlier `--no-llm` run even when LLM grouping was requested. It now regroups without re-parsing

### Not yet added

- Terminal GIF and demo video
