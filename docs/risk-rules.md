# Change risk assessment

`evident diff` ends in a **change risk assessment**: LOW, MEDIUM or HIGH, and the rules that set it. It's deterministic policy over evidence. No model decides it, and there's no score or percentage ([ADR-0011](adr/0011-risk-levels-and-coverage-not-confidence.md)). A model may later *summarise* the assessment; it never changes it.

Code: `engine/src/evident/risk/` (`rules.py`, one function per rule; `evaluator.py`; `reasons.py`).

## How the level is set

- Each rule returns reasons: a level, a message and the evidence lines.
- The assessment is the **highest level among the reasons**. INFO reasons add context and never raise it.
- **LOW is a finding, not a silence.** When no rule fires, the output says what was checked: no removed symbol still used, no route affected, nothing unknown, the change fully mapped, no model, migration or sensitive service.
- Exit codes: `0` below the threshold, `1` at or above it (default MEDIUM; `--fail-on high` or `--fail-on never` to change it).

## Rules

| Rule | Level | Fires when | Evidence | Owns |
| --- | --- | --- | --- | --- |
| `dangling-reference` | HIGH | A symbol the change removed is still imported or called | Each import or call line | Breakage the change guarantees |
| `unknown-path` | MEDIUM | The changed code has a relationship Evident can't follow (`dynamic-dispatch`, `dynamic-definition`, …), or impact was reached only through one | The unresolved lines | Everything about unresolved relationships. An unknown path can never be LOW |
| `unknown-dependents` | MEDIUM | A changed symbol that isn't new (public or `_private`) has no resolved caller, reference or route (orphan), or impact stops at a method or nested function nothing visibly uses (dead end) | The symbol's definition | "No dependents found" read as "no impact": the silent-LOW failure the first benchmark found |
| `truncated-impact` | MEDIUM | Evident stopped following callers on purpose: a hub (more than 25 callers) or the depth limit, with callers left that nothing else reached | Where it stopped | "Not followed" read as "not affected" |
| `startup-impact` | MEDIUM | Module-level code of the app calls or builds from the change, so it runs when the app starts (`service = Service()`, `init_tracing()` in `main`). Scripts the app never imports don't count | The line that runs it | Failures that take every route down without any route using the change |
| `public-entry-point` | MEDIUM | A route is affected (high or medium confidence) or a route registration changed | The route's path down to the change | API behaviour consumers can see |
| `low-coverage` | MEDIUM | Fewer than 90% of the change's hunks map to a symbol or node, or a changed file is in a language Evident doesn't parse (`.go`, `.java`, …) | The unmapped lines and files | What the change *mapping* can't see. Import lines and hunks that only change formatting or comments count as understood; test files and other out-of-scope files don't count |
| `database-impact` | MEDIUM | A model changed, a migration file changed (`migrations/`, `alembic/versions/`, `*.sql`), or the changed code reads or writes a model | The access lines and files | Data. Destructive-migration detection (HIGH) is later |
| `sensitive-service` | MEDIUM | The changed code uses a payments or auth service (`risk/categories.json`: Stripe, Safepay; Clerk), or changed middleware checks auth | The service use or middleware line | Payment and auth code paths |
| `blast-radius` | INFO | Routes are affected | — | The count by confidence ("affected entry points: 12 routes (3 high, 9 medium)"). No threshold: big refactors exist |

**One fact, one rule.** An unresolved call is `unknown-path`'s, not also a coverage gap, so the same unknown is never counted twice.

## Formatting is not a change

A hunk that leaves the code as it was doesn't mark anything as changed, and the output says how many there were. The test is syntax, not whitespace: both versions are parsed, and the tokens a hunk touches must be the same, in the same order and at the same place in the syntax tree. `git diff -w` isn't enough: moving a Python line into an `if` is whitespace only, and it changes what runs. Comments, quote style, optional trailing commas and JS semicolons are ignored. A file that doesn't parse cleanly, or an edit inside a string, is always a change.

## Not yet

- Destructive migrations (dropping a column or table) → HIGH
- Changes to authorization logic beyond middleware → `sensitive-service`
- Repo-defined critical paths (`.evident.yml`) → MEDIUM or HIGH
- Missing tests for a changed function (needs test mapping)
