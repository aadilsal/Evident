# Failure taxonomy

Every miss and every wrong answer gets one class **before** anyone fixes it. The fixes differ by class, so the counts decide what to work on: if most misses are one unsupported idiom, that's one fix; if most need business context, static analysis alone won't get there.

Applies to the held-out benchmark, the PR benchmark (`benchmark/prs/`), and partner reports of a wrong or missed finding.

## Classes

| Class | Name | What it means | Typical fix |
| --- | --- | --- | --- |
| **A** | Parser failure | The file didn't parse, or parsed into a tree the summariser can't read (syntax tree-sitter doesn't support, a crash, a file over the size cap) | Grammar upgrade, summariser fix, or accept and report it |
| **B1** | Framework unsupported | No adapter for the framework or ORM (Koa, Spring, Go…) | A new adapter, ordered by what customers use |
| **B2** | Idiom unsupported | The framework is supported, but this way of writing it isn't (`RouterModule.register`, routers built in a loop, repositories as classes) | Teach the adapter or the linker the idiom, with a regression fixture |
| **C** | Dynamic import or path | The target is computed: `import(name)`, `require(path)`, a route prefix read from a variable Evident can't evaluate | Often none; report it as unresolved (coverage) instead of guessing |
| **D** | Runtime dependency | The link only exists when the program runs: dependency injection containers, plugin registries, reflection, config loaded from a database or env value | Usually none statically; report it as a gap |
| **E** | Missing business context | The code is fully resolved, but the impact is semantic ("this flag changes refund rules") and not visible in the code's structure | Out of scope for static analysis; a candidate for Phase 2 (history, owners, incidents) |
| **F** | Incorrect graph relationship | Evident drew something wrong: an edge to the wrong model, a phantom route, a wrong prefix. Precision failures go here | Fix the rule that drew it; a wrong answer is worse than a missing one |
| **H** | Undetected structure | A relevant structure exists in the code, but extraction never discovered it, so nothing about it looked incomplete (a silent miss) | First make it visible (coverage reason `unrecognised-registration`), then support the pattern if it's common |
| **G** | Unknown | The cause isn't understood yet | Investigate; a G must not stay a G for more than a week |
| **L** | Label issue | The ground truth was wrong or broke the labelling guide, not the engine | Fix the label and record it under "Label changes" |

## How to classify

1. Find the line in the code that the missed (or wrong) item should come from.
2. Check coverage first: if the graph's `coverage` lists it as unresolved, the reason already points to a class (table below).
3. Otherwise, ask in order: did the file parse (A)? Is there an adapter (B1)? Is the target computed (C) or bound at runtime (D)? Would a human need product knowledge (E)? Did Evident draw something wrong (F)? If none fits, the idiom isn't supported (B2), or it's G.
4. Write the class next to the miss, with one line on the cause, in the results README for that run.

## Coverage reasons → classes

| Coverage reason | Class |
| --- | --- |
| `parse-error`, `too-large` | A |
| `unsupported-language`, gap `unsupported-framework` | B1 |
| gap `no-routes-recognised`, `unconfirmed-path` | B2 (usually) |
| `dynamic-import`, `dynamic-path` | C |
| `unrecognised-registration` | H made visible; usually B2 underneath |
| `dynamic-definition` (symbols) | C or D: a callable made by a factory, decorator or DI container |
| `dynamic-registration` (symbols) | D: a name bound at runtime (`globals()[x]`, `exports[x]`, `exec`) |
| `not-found`, `unresolved-alias`, `unresolved-workspace`, `absolute-path`, `target-not-analysed` | B2 if a resolver rule is missing (e.g. an alias style); L or nothing if the file really doesn't exist |

## Silent misses

A miss is **silent** when analysis coverage showed nothing unresolved and no gap, so the output looked complete. `evident-bench` reports them on every run (the honesty line). Held-out, engine 0.6.0-dev.1: coverage flagged 5 of the 7 repos with route recall below 90%; the silent ones are Buuntu/fastapi-react (`auth_router = r = APIRouter()`) and pinry/pinry (`include(views.router.urls)` through a module). Both are B2 misses that never entered the discovered set, which coverage can't see by design. **Fixed in engine 0.6.0-dev.4:** route-shaped code that no route points back to is now reported as `unrecognised-registration` (route decorators, server-framework `app.get('/x', h)` calls, DRF `register`, Django `path(...)` with a view, `add_url_rule`/`add_api_route`). Held-out: coverage now flags **7 of 7** low-recall repos, no silent misses; recall is unchanged at 61.8%, because the fix makes misses visible rather than finding them. 33 sites flagged on held-out and 2 on development, all real registrations the adapters don't read; none were false alarms after excluding HTTP clients, test and example folders, and non-path decorator strings. Not covered yet: NestJS method decorators and Fastify `route({...})` objects. Silent misses still rank above ordinary misses when picking what to fix.

## Held-out misses so far, classified

From [held-out/README.md](held-out/README.md) (engines 0.4.0 and 0.5.0).

| Repo | Miss | Class |
| --- | --- | --- |
| nyaadevs/nyaa | 60 edges: model reached through a module attribute in a classmethod | B2 (fixed in 0.5.0) |
| frol/flask-restplus-server-example | 17 routes, 6 models: Flask-RESTPlus namespaces; `SQLAlchemy` subclass | B1 (Flask-RESTPlus) + B2 |
| CatsMiaow/nestjs-project-structure | 16 routes, 6 edges: `RouterModule.register` prefixes | B2 (fixed in 0.5.0) |
| liangliangyy/DjangoBlog | 16 routes, 1 model: inherited view methods; `AbstractUser` subclass | B2 |
| wassim249/fastapi-langgraph-… | 11 routes, 13 edges: setting assigned in `__init__` | C (drawn as dynamic, not wrong) |
| delvedor/fastify-example | 8 routes wrong: `autoPrefix` from `join(import.meta.url, …)` | F |
| Buuntu/fastapi-react | 8 routes: `auth_router = r = APIRouter()` | B2 |
| pinry/pinry | 5 routes: `include(views.router.urls)` through a module | B2 |
| afteracademy/nodejs-backend-… | 5 models: Mongoose `model<T>(CONSTANT, …)` | B2 |
| pallets-eco/flask-sqlalchemy, django-commons/django-unicorn | 14 extra routes, 7 extra models from `examples/` | F (scope rule not applied) |
| madhums/node-express-mongoose-demo | 1 edge: save inside a schema method | B2 (fixed in 0.5.0) |
| shadcn-ui/taxonomy | 1 service: `postmark` not in the catalogue | B2 (catalogue gap) |
| monstar-lab-oss/nestjs-starter-rest-api | 15 edges: repositories as classes | B2 |
| vargasjona/fastapi-alembic-sqlmodel-async | 63 routes, 58 edges, 2 models: f-string setting referring to another setting; generic `CRUDBase[Model]` | C (routes) + B2 (edges, models) |
| qzq1111/flask-restful-example | 20 routes, 4 edges: blueprints registered in a loop with `isinstance`; first-party `@route` wrapper | B2 |

**So far:** 15 rows; B2 (unsupported idiom) dominates, with 12 of 15 rows wholly or partly B2. C accounts for most dashed routes; F has two rows. No A, D or E yet, which is expected: the held-out repos are small and the benchmark scores routes, models and edges, not semantic impact. The PR benchmark will be the first place D and E can show up.
