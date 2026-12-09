# 0013. Analyse private repos on the existing single server

- **Status:** Accepted. Extends [ADR-0004](0004-self-host-on-a-vm.md) and [ADR-0008](0008-static-web-on-vercel-api-on-one-server.md) to private code.
- **Date:** 2026-12-09

## Context

The GitHub App ([ADR-0012](0012-github-app-first.md)) means analysing customers' private repositories. The backend today is one Docker Compose stack (Caddy, FastAPI, arq worker, Postgres, Redis) on one small AWS EC2 instance. An analysis takes 0.2–6 s of engine time plus the clone. At design-partner scale (about 100 PR analyses a day) that's under an hour of worker time a day. Moving to managed services or another host now would cost engineering time and more money for no gain at this load.

## Decision

- Run PR analysis on the existing server and stack. No new AWS services.
- Keep private data in **separate tables** from the public cache, so the public graph endpoint can't serve a private graph.
- Store graphs and results only, never source code. Clones live in RAM-backed `/tmp` and are removed after each job.
- Installation tokens are minted per job, kept in memory, and passed to git through environment config, never in URLs or files.
- Every query on private tables is scoped to an installation, with tests that assert it.
- Uninstalling the app deletes its data; analyses expire after 90 days.
- Stay on AWS until there are paying customers and predictable usage. Revisit the host then.

## Consequences

- Infrastructure cost stays at roughly what it is today.
- Still a single point of failure. Acceptable because check runs never block merges and missed events are reconciled.
- The threat model gains private-code assets: the app key, installation tokens and customer graphs.
- Data lives in one Region (ap-southeast-2); customers who need US or EU residency can't be served yet.
- Scale path: a bigger instance, then a separate worker instance, then managed Postgres only when a customer needs an SLA.

## Alternatives considered

- **Managed services now (RDS, ElastiCache, a load balancer):** each costs more per month than the whole server.
- **Move to a cheaper host now:** saves a little money and costs a migration before there's any revenue.
- **Run analysis in the customer's CI only:** see ADR-0012.
