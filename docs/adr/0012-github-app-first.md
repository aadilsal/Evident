# 0012. Deliver PR analysis as a GitHub App first, not a GitHub Action

- **Status:** Accepted
- **Date:** 2026-12-09

## Context

PR analysis has to show up where review happens. On GitHub there are two ways in: a GitHub Action that runs in the customer's CI, or a GitHub App that receives webhooks and runs on our server. The tracker's v2 item described the bot as an Action.

## Decision

Ship a **GitHub App** for MVP 0.2:

- Permissions: Contents read, Pull requests read & write, Checks read & write, Metadata read. Nothing else.
- Events: `installation`, `installation_repositories`, `pull_request`, and `push` to the default branch (to pre-analyse base commits).
- Output: one check run and one sticky PR comment per PR, updated on every push. The check run concludes `success` or `neutral`, never `failure`, so Evident can't block a merge.
- The same analysis stays available as `evident diff` in the CLI ([ADR-0010](0010-pr-impact-analysis-next.md)), which teams can run in their own CI if they won't install an app.

## Consequences

- One install covers every repo in an organisation; no workflow YAML, no CI minutes, and no customer CI secrets on our side.
- We can cache base-branch graphs across PRs, which makes analyses fast.
- We hold an app private key, receive webhooks from the internet and read private code on our server. That needs the controls in [ADR-0013](0013-private-repos-on-the-single-server.md) and the threat model.
- If the server is down, analyses are late; an hourly reconcile job catches up. Merges aren't blocked.

## Alternatives considered

- **GitHub Action first:** code never leaves the customer's runner, but every repo needs YAML, each run starts cold without a cached base graph, and installs are per repo. It stays possible through the CLI.
- **Both at once:** two delivery paths to support before the first customer.
