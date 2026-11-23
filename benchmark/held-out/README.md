# Held-out benchmark

Accuracy on repos the engine was not developed on. Protocol and weaknesses: [ADR-0009](../../docs/adr/0009-held-out-benchmark.md). Don't fix the engine against these repos without moving them to the development set.

## Since the last score

Engine 0.5.0 fixes edges using `nyaadevs/nyaa`, `wassim249/fastapi-langgraph-...`, `CatsMiaow/nestjs-project-structure` and `madhums/node-express-mongoose-demo`. They moved to the development set, where 0.5.0 finds 84 of 84 required edges (0.4.0: 4). **That is not a held-out number.** 0.5.0 has no held-out score yet: four replacements still have to be selected and labelled.

## Engine 0.4.0 (2026-11-23)

Engine frozen at `0928a44`, protocol at `be1f82a`, labels at `9a42006`, then scored. 21 repos, 3 per framework.

| Category | Repos | Items | Precision (95% CI) | Recall (95% CI) | Strict P / R | Development set |
| --- | --: | --: | --: | --: | --: | --: |
| Routes | 19 | 349 | 91.8% (77.8 to 100) | **76.8%** (59.3 to 90.8) | 85.0% / 73.0% | 100% / 100% |
| Models | 16 | 90 | 91.8% (69.6 to 100) | 86.7% (62.7 to 100) | 92.0% / 86.0% | 100% / 100% |
| Services | 9 | 12 | 100% | 91.7% (76.9 to 100) | 100% / 35.3% | 100% / 100% |
| Route→model edges | 6 | 108 | 93.3% (50.0 to 100) | **25.9%** (2.5 to 87.3) | 87.5% / 7.9% | 100% / 100% |

Targets were precision ≥ 90%, recall ≥ 85% and a gap to development of at most 5 points. Routes and edges miss on recall, and the gap is missed by a wide margin: the engine is overfitted to its development repos. The intervals are wide because repos are either nearly perfect or badly wrong: 11 of 19 have every route right.

Strict recall on services and edges is a floor, not an estimate: where the guide has no slug, or a model is an alias with two possible targets, every accepted spelling is a separate optional label, and strict scoring asks for all of them.

### Did the 0.4.0 fixes generalise?

The previous engine on the same labels. Neither version was developed on these repos, and 0.3.0 was scored after 0.4.0.

| Category | 0.3.0 precision / recall | 0.4.0 precision / recall |
| --- | --: | --: |
| Routes | 78.3% / 69.3% | 91.8% / 76.8% |
| Models | 60.5% / 86.7% | 91.8% / 86.7% |
| Services | 91.7% / 91.7% | 100% / 91.7% |
| Route→model edges | 85.7% / 22.2% | 93.3% / 25.9% |

## What failed

| Repo | Missed or extra | Cause |
| --- | --- | --- |
| nyaadevs/nyaa | 60 of 60 required edges | `models.User.by_id(...)`: model reached through a module attribute, read inside a classmethod |
| frol/flask-restplus-server-example | 17 routes, 6 models | Flask-RESTPlus namespaces; a subclass of `SQLAlchemy` as the `db` object |
| CatsMiaow/nestjs-project-structure | 16 routes, 6 edges | `RouterModule.register` prefixes |
| liangliangyy/DjangoBlog | 16 routes, 1 model | Methods inherited through first-party view classes; `AbstractUser` subclass |
| wassim249/fastapi-langgraph-... | 11 routes, 13 edges | Setting assigned in `__init__` (routes kept as dynamic, not wrong) |
| delvedor/fastify-example | 8 routes wrong | `autoPrefix` with a directory from `desm`'s `join(import.meta.url, ...)` |
| Buuntu/fastapi-react | 8 routes | `auth_router = r = APIRouter()` |
| pinry/pinry | 5 routes | `include(views.router.urls)` through a module |
| afteracademy/nodejs-backend-... | 5 models | Mongoose `model<T>(CONSTANT, ...)` |
| pallets-eco/flask-sqlalchemy, django-commons/django-unicorn | 14 extra routes, 7 extra models | `examples/` isn't excluded, though the guide says it is |
| madhums/node-express-mongoose-demo | 1 edge | Save inside a schema method |
| shadcn-ui/taxonomy | 1 service | `postmark` isn't in the catalogue |

## Label changes after scoring

- `framework: next-app-router` became `framework: nextjs` in the three Next.js files, the tag the runner expects. It only affects the per-adapter breakdown; every headline number is unchanged.

## Read this with the numbers

- **Labels are by an AI assistant that also worked on the engine.** They were written before any engine run, but the owner has not reviewed them yet (20% at random is due).
- **One repo dominates edges:** 60 of the 80 missed edges are in `nyaa`. Without it, edge recall is 58% (28 of 48).
- **Edges cover six repos** (the first of each framework with models; Fastify has none).
- **Small and starred:** 10 to 150 source files, tagged with a framework topic. Three repos are libraries rather than apps; the selection rule admitted them.
- **Process slips:** the Fastify amendment was committed after its rerun started, and the first scoring run stopped on a git timeout for `pinry`, so the same command was run again. The other 20 repos gave identical results both times.
