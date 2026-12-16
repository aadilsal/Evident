# Change risk assessment

`evident diff` ends in a **change risk assessment**: LOW, MEDIUM or HIGH, and the rules that set it. It's deterministic policy over evidence. No model decides it, and there's no score or percentage ([ADR-0011](adr/0011-risk-levels-and-coverage-not-confidence.md)). A model may later *summarise* the assessment; it never changes it.

Code: `engine/src/evident/risk/` (`rules.py`, one function per rule; `evaluator.py`; `reasons.py`).

## How the level is set

- Each rule returns reasons: a level, a message and the evidence lines.
- The assessment is the **highest level among the reasons**. INFO reasons add context and never raise it.
- **The output says what the level rests on** (`riskBasis` in `--json`): `impact` when a rule about impact found raised it, `unknown` when only rules about what couldn't be verified did. Both can be MEDIUM and they aren't the same answer. `unknown` doesn't mean nothing was found: functions the change reaches can still be listed, and the summary says so.
- Exit codes: `0` below the threshold, `1` at or above it (default MEDIUM; `--fail-on high` or `--fail-on never` to change it).

## A LOW must be earned

No dependency found isn't proof of no dependency ([ADR-0016](adr/0016-a-low-must-be-earned.md)). **LOW means:**

- no existing code that runs was changed. What's left is formatting, comments, docstrings, type declarations, tests, documentation, and new code nothing uses yet;
- nothing that was removed is still used, or could be;
- every changed file was read.

Anything else has to end somewhere with a name: a route, the start of the app, a command, a published package, or an unknown. If existing code changed and no rule can say who notices, a backstop answers MEDIUM and gives that as the reason.

This makes LOW rare, on purpose. **LOW doesn't mean safe to merge:** a new function nobody calls yet can still be wrong.

## Rules

| Rule | Level | Fires when | Evidence | Owns |
| --- | --- | --- | --- | --- |
| `dangling-reference` | HIGH | A symbol the change removed is still imported or called | Each import or call line | Breakage the change guarantees |
| `removed-route` | HIGH | The base version served a route and the head doesn't. The base graph is built from `git show` text; nothing is checked out or run. Renaming a path parameter doesn't count | The registration in the base version | A public URL that's gone. Kept apart from routes that are still served and affected |
| `unknown-path` | MEDIUM | The changed code has a relationship Evident can't follow (`dynamic-dispatch`, `dynamic-definition`, …), or impact is only possible (an unresolved hop, a call whose receiver isn't known, a middleware that runs first), or changed code is handed to package middleware in a `use(...)` line (every route behind it may be affected), or a reached method shares its name with calls on objects of unknown type that weren't followed (`many-receivers`) | The unresolved lines | Everything about unresolved relationships. An unknown path can never be LOW |
| `unknown-dependents` | MEDIUM | A changed symbol that isn't new (public or `_private`) has no resolved caller, reference or route (orphan; callers that are only possible, through an unknown receiver, don't count), or impact stops at code nothing visibly uses (dead end), or existing code was deleted and no remaining use was found, or the change reaches a file that imports `@angular/core` (Angular templates aren't read, so which of them use it is unknown). Also the backstop for a LOW that wasn't earned | The symbol's definition, or the `@angular/core` import | "No dependents found" read as "no impact": the silent-LOW failure the first benchmark found |
| `truncated-impact` | MEDIUM | Evident stopped following callers on purpose: a hub (more than 25 callers) or the depth limit, with callers left that nothing else reached | Where it stopped | "Not followed" read as "not affected" |
| `startup-impact` | MEDIUM | Module-level code of the app calls or builds from the change, so it runs when the app starts (`service = Service()`, `init_tracing()` in `main`). Scripts are `command-impact`'s | The line that runs it | Failures that take every route down without any route using the change |
| `command-impact` | MEDIUM | A declared command runs the change (`bin`, `scripts`, `[project.scripts]`, a Dockerfile's `CMD`, a Procfile), or a script outside the app does | The manifest line, or the line that runs it | Launch commands, jobs and migrations scripts: they have users, and no route |
| `external-users` | MEDIUM | The change reaches code a published package offers. A folder that serves routes is an application, not a package | The public symbol | Users outside the repository. Evident names the package, never its users |
| `launch-config` | MEDIUM | A Dockerfile, Compose file, Procfile or similar changed | The file | How the app is built and started, which Evident doesn't analyse |
| `public-entry-point` | MEDIUM | A route is affected (high or medium confidence) or a route registration changed | The route's path down to the change | API behaviour consumers can see |
| `low-coverage` | MEDIUM | Any hunk doesn't map to a symbol or node, or any changed file wasn't read: another language (`.go`, `.vue`), configuration, styles, lockfiles, vendored code. Documentation, images, tests and editor settings don't count | The unmapped lines and files | What the change *mapping* can't see. Import lines and hunks that only change formatting or comments count as understood; test files and other out-of-scope files don't count |
| `database-impact` | MEDIUM | A model changed, a migration file changed (`migrations/`, `alembic/versions/`, `*.sql`), or the changed code reads or writes a model | The access lines and files | Data. Destructive-migration detection (HIGH) is later |
| `sensitive-service` | MEDIUM | The changed code uses a payments or auth service (`risk/categories.json`: Stripe, Safepay; Clerk), or changed middleware checks auth | The service use or middleware line | Payment and auth code paths |
| `blast-radius` | INFO | Routes are affected | — | The count by confidence ("affected entry points: 12 routes (3 high, 9 medium)"). No threshold: big refactors exist |

**One fact, one rule.** An unresolved call is `unknown-path`'s, not also a coverage gap, so the same unknown is never counted twice.

## Formatting, docstrings and types are not a change

A hunk that leaves the code as it was doesn't mark anything as changed, and the output says how many there were. The test is syntax, not whitespace: both versions are parsed, and the tokens a hunk touches must be the same, in the same order and at the same place in the syntax tree. `git diff -w` isn't enough: moving a Python line into an `if` is whitespace only, and it changes what runs. Comments, docstrings, `interface` and `type` declarations, quote style, optional trailing commas and JS semicolons are ignored. A file that doesn't parse cleanly, or an edit inside a string, is always a change.

## Not yet

- Destructive migrations (dropping a column or table) → HIGH
- Changes to authorization logic beyond middleware → `sensitive-service`
- Repo-defined critical paths (`.evident.yml`) → MEDIUM or HIGH
- Missing tests for a changed function (needs test mapping)
