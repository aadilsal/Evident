# Impact taxonomy

What `evident diff` may claim a change affects, how sure each claim is, and what it deliberately leaves out. Impact is not "walk every edge": software graphs connect everything to everything, and a report that flags half the repo gets ignored. Every class below has a boundary.

Built on the [edge taxonomy](edge-taxonomy.md): impact only follows relationships listed there, and it carries their status and evidence.

## Two directions, never mixed

| Direction | Question | Follows | Shown as |
| --- | --- | --- | --- |
| **Affected** (blast radius) | What depends on the changed code and could break? | `calls`, `renders`, `references`, `reads` and `handles` **backwards**, from callee to caller to route; a call or reference on a route's registration line makes that route a dependent (registration by reference) | Routes, symbols |
| **Touches** (context) | What does the changed code use? | `calls`, `reads`, `writes`, `uses` **forwards**, one hop | Symbols, models, services |

## Impact classes

| Class | Definition | Confidence | Evidence required | Boundary |
| --- | --- | --- | --- | --- |
| **Changed** | A symbol or map node whose definition overlaps a changed line, or a symbol removed by the change | — | The hunk and the definition's line range | Changed lines outside any symbol or node are *unmapped*, counted in coverage, never dropped |
| **Direct** | A caller of a changed symbol (one resolved `calls` hop back) | High | The call's line | — |
| **Transitive** | A caller of a caller, through resolved `calls` only | Medium | Every hop's line (the path) | Depth 4 by default; stops at a *hub* (see exclusions) |
| **Entry point** | A route whose handler reaches a changed symbol through resolved hops | Medium (high when the handler is a direct caller) | The full path: route → handler → … → changed symbol | Same depth and hub limits |
| **Command** | A declared command or a script whose code reaches the change | That of its path | The manifest line, then the path | Scripts run only by hand are named as "importing or running" their file |
| **Outside users** | A published package offers code the change reaches | That of its path | The public symbol, then the path | The package is named. Its users aren't known, and none are invented |
| **Removed route** | A route the base version served and the head doesn't | — | The registration in the base version | Not "affected": it's gone |
| **Component** | The class or enclosing function that contains a changed symbol | High | The `contains` relation | Containment is reported, not expanded: changing one method doesn't affect every other method of its class |
| **Possible** | Through a shared object: `db = connect(url)` is built from something that changed, and which of its readers notice isn't known. Or through a model whose changed fields the code doesn't name (below). Or reached only through an unresolved relationship: a factory-made callable (`dynamic-definition`) whose factory changed, or an alias picked by a branch. Or a call on an object whose class isn't known, when one to three first-party methods have that name (`unknown-receiver`). Or a base class calling a method a subclass replaces (`overridden`). Or a route behind a changed middleware: it certainly runs first, and whether the route notices isn't known | Low | The resolved part of the path plus the unresolved hop, with its reason | Never promoted to medium or high; always names the unknown it went through |
| **Unknown dependents** | Changed public code with no resolved caller, reference or route (an *orphan*), or a chain that stops at code nothing visibly uses (a *dead end*). Not "nothing uses it": who uses it is unknown | — | The symbol's definition | New symbols aren't orphans; constructors aren't dead ends (reached through their class); exporting a symbol from its own module isn't use. Code a command or a package's users reach isn't unknown: it has a named end |
| **Unknown** | A relationship of a changed symbol Evident can't follow: unresolved calls it makes (`dynamic-dispatch`, `dynamic-definition`, …) | — | The call's line and reason | Reported as unknown, never as "no impact" |

## Semantics: using something isn't always being affected

| Change | Certain (high, medium) | Possible (low) | Not affected |
| --- | --- | --- | --- |
| **A field of a model** | Code that writes rows, or names the field, and the routes above it | Other code that uses the model | — |
| **The model itself** (table name, base class, indexes), or a line that can't be tied to a field | Everything that uses the model | — | — |
| **A new method on a model** | Its callers | — | Code that uses the model |
| **A module-level constant** (`LIMIT = 10`) | Code that reads it | — | — |
| **What a shared object is built from** (its constructor, a setting) | The start-up of the app (`startup-impact`) | Code that reads the object | — |
| **The module a name is imported from** | Functions that use the name, as if edited | — | — |
| **A handler** | The route it's registered on | — | The function that registers it |
| **A React component** | The components that render it, through `memo`, `forwardRef`, `lazy` and `next/dynamic`, up to the page | — | — |
| **A middleware** | Routes that name it on their registration line | Routes behind an app-wide one | — |
| **A decorator** | What it decorates | — | — |
| **A docstring, a comment, a type declaration** | — | — | Everything |

Recall counts possible items, so the benchmark also reports recall without them and how often they're right.

## Exclusions (deliberate, and stated in the output)

| Exclusion | Why | What the output says instead |
| --- | --- | --- |
| **Hubs**: a symbol with more than 25 resolved callers (`format_date`, `logger`, `db`) | Walking through a hub reaches most of the app and buries the real signal | "`format_date` has 140 callers: blast radius not expanded" with the count, and an analysis-coverage note |
| **Imports alone** | Importing a module doesn't run the changed code | Nothing: imports aren't followed for impact |
| **Package and built-in code** | Not first-party ([edge taxonomy](edge-taxonomy.md)) | Nothing |
| **Test code** | Out of scope by the labelling guide | Nothing |
| **Beyond depth 4** | Paths that long are mostly coincidence in practice | "Stopped at depth 4" when the walk was cut. Like hubs, it raises `truncated-impact`: not followed is never reported as not affected |
| **Formatting** | A hunk whose tokens and their place in the syntax tree are the same on both sides changes nothing | "Formatting, comments or types only: N of M hunks" |
| **Sibling methods** | Containment isn't dependency | The component is named once |

## Confidence rules

- High: one resolved hop with evidence.
- Medium: two or more resolved hops; every hop has evidence (the path is shown).
- Low: any unresolved hop on the path. The reason is named, and nothing reached through a low hop is ever reported above low.
- A changed symbol with unknown relationships is still reported. Its unknowns are listed next to it, and they lower the change's analysis coverage.

## Metrics (PR benchmark)

Scored against `benchmark/prs/<id>/impacted.yaml`:

- **Impact recall:** labelled affected routes and symbols that Evident reports at any confidence. The most important number: did we find what actually breaks?
- **Impact precision:** reported high and medium items that the labels confirm. Low items are scored separately; they're claims of possibility, not of impact.
- **Path quality:** of correctly reported items, the share whose evidence path matches the labeller's traced path hop for hop. Two tools with equal recall differ in how much a reviewer can check.
- **Unknown rate:** changed symbols with at least one unknown relationship, over all changed symbols.
