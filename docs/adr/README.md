# Architecture Decision Records

One short note per significant decision: the context, the choice, and what it costs. ADRs are immutable once accepted; to change a decision, add a new ADR that supersedes the old one.

| #                                                       | Decision                                                              | Status                                     |
| ------------------------------------------------------- | --------------------------------------------------------------------- | ------------------------------------------ |
| [0001](0001-python-tree-sitter-engine.md)               | Python + tree-sitter for the analysis engine                          | Accepted                                   |
| [0002](0002-react-flow-over-mermaid.md)                 | React Flow + ELK instead of Mermaid for the map                       | Accepted                                   |
| [0003](0003-llm-labels-existing-node-ids.md)            | The LLM only groups and labels existing node IDs                      | Accepted                                   |
| [0004](0004-self-host-on-a-vm.md)                       | Self-host everything on one VM with Docker Compose                    | Accepted; frontend part superseded by 0008 |
| [0005](0005-cli-first-three-front-ends.md)              | CLI-first engine powering CLI, Claude skill and web (MCP later)       | Accepted                                   |
| [0006](0006-adapter-architecture.md)                    | Per-framework adapters on a universal layer; widens v1 scope          | Accepted                                   |
| [0007](0007-groq-for-llm-grouping.md)                   | Groq (free tier) for grouping, provider-agnostic, auto-fallback       | Accepted                                   |
| [0008](0008-static-web-on-vercel-api-on-one-server.md)  | Static web app on Vercel; API and workers on one server               | Accepted                                   |
| [0009](0009-held-out-benchmark.md)                      | Report accuracy on a held-out benchmark                               | Accepted                                   |
| [0010](0010-pr-impact-analysis-next.md)                 | Build PR impact analysis next, as a diff on the existing graph        | Accepted; changes the PRD release plan     |
| [0011](0011-risk-levels-and-coverage-not-confidence.md) | Report risk levels and evidence coverage, not a confidence percentage | Accepted                                   |
| [0012](0012-github-app-first.md)                        | Deliver PR analysis as a GitHub App first, not a GitHub Action        | Accepted                                   |
| [0013](0013-private-repos-on-the-single-server.md)      | Analyse private repos on the existing single server                   | Accepted; extends 0004 and 0008            |
| [0014](0014-static-site-on-cloudflare-pages.md) | Host the static site on Cloudflare Pages | Accepted, not yet carried out; supersedes 0008's Vercel part |
| [0015](0015-repository-level-holdout.md) | Hold out whole repositories for the change-impact benchmark | Accepted; new pool from pr-051 |
| [0016](0016-a-low-must-be-earned.md) | A LOW must be earned | Accepted; extends 0011 |

New ADR: copy [0000-template.md](0000-template.md) to `NNNN-short-title.md`.
