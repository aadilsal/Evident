# Schemas

The contracts every Evident front-end (web app, CLI and agent skill, future MCP server) shares.

| File | What it describes |
| --- | --- |
| [graph.schema.json](graph.schema.json) | The full architecture graph for one analysed commit: nodes, edges, groups, findings, each with evidence |
| [cli-output.schema.json](cli-output.schema.json) | The envelope printed by every `evident <command> --json` |
| [examples/](examples/) | Valid documents, checked in pre-commit and CI |

## Versioning

Both schemas carry a semver `schemaVersion`.

- **Minor** (`1.0 → 1.1`): additive only (new optional fields, new enum values the reader can ignore). Old readers keep working.
- **Major** (`1.x → 2.0`): breaking. Engine, web and skill must update in the same PR.

**1.10.0** (additive): `entryPoints` (declared commands and published packages, read from manifests as text); `public` on a symbol a package offers; `renders` relations (a component renders another); `candidates` on unresolved calls (`unknown-receiver`, `overridden`). `evident share` leaves `entryPoints` out.

**CLI 1.7.0** (additive): `diff` rows typed `command` and `external`, `removed` rows with an `id` for routes; `query.riskBasis` (`impact`, `unknown`, `none`); `renders` as a `via` value.

**1.9.0** (additive): `reads` relations, and module-level objects and constants as `binding` symbols with status `resolved` (`database_service = DatabaseService()`, `LIMIT = 10`), linked to what builds them and to what reads them.

**1.8.0** (additive): a relation's `evidence` lists every line it happens on (it was cut at 3), since each line may register a different route.

**1.7.0** (additive): `references` relations (a symbol handed on as a value).

**CLI 1.6.0** (additive): `references` as a `via` value; `diff` unknown rows for unknown dependents.

**1.6.0** (additive): `factory` on a suspected binding, the first-party function whose call makes it (used to carry low-confidence impact through it).

**CLI 1.5.0** (additive): the `diff` command (rows typed risk / changed / removed / route / affected / component / touches / unknown / hub; risk rows carry `attrs.rule` and `attrs.level`; `attrs.confidence`, `attrs.reason`; evidence is the path).

**1.5.0** (additive): symbols get an `id` (`sym:<file>#<name>`); a top-level `relations` array (`contains`, `imports`, `calls` between symbols, each with `status` resolved/unresolved, a `reason` when unresolved, the call as written in `subject`, and evidence; see [docs/edge-taxonomy.md](../docs/edge-taxonomy.md)); a `calls` coverage category. `evident share` leaves relations out.

**CLI 1.4.0** (additive): the `symbol` command; `contains` as a `via` value.

**1.4.0** (additive): a top-level `symbols` inventory (every named function, method and class with `kind`, `name`, `file`, `line`, `endLine`, `status` resolved/suspected/unresolved, optional `reason` and `nodeId`) and a `symbols` coverage category (`dynamic-definition`, `dynamic-registration`). `evident share` leaves the inventory out of uploads.

**1.3.0** (additive): a top-level `coverage` object (analysis coverage): `files`, `dependencies` and `routes`, each with `discovered`, `resolved`, `byReason`, the `unresolved` items (reason, file, line, subject, nodeId; at most 200, `truncated` beyond that) and `gaps` for blind spots that can't be counted ([ADR-0011](../docs/adr/0011-risk-levels-and-coverage-not-confidence.md)).

**CLI 1.3.0** (additive): `stats.coverage` on `analyze` (counts and reasons, no item lists).

**1.2.0** (additive): `fastapi`, `flask`, `django` frameworks; `django-orm`, `sqlalchemy` ORMs.

**CLI 1.2.0** (additive): the `export` command.

**1.1.0** (additive): `container` nodes (`containerAttrs`), a top-level `stack` object, `action:<file>#<export>` paths for server actions, `nestjs`/`fastify` frameworks, model `orm`, function `checksAuth`/`bodyLine`/`validatesBody`, middleware `checksAuth`; CLI `stats.stack`.

The engine's `ENGINE_VERSION` is separate. It bumps whenever extraction output can change, and it's part of the cache key.

## What the schema doesn't check

The engine validator enforces these:
- Every edge endpoint, group member and finding `nodeId` exists in `nodes`
- `endLine >= startLine`
- Per coverage category: `resolved <= discovered`, the unresolved list has exactly `discovered - resolved` items unless `truncated`, and every item `nodeId` exists
- Node IDs are unique
