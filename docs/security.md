# Security and threat model

Evident clones and analyses repositories **it did not write and must not trust**, then republishes facts about them on a public site. This page lists what we protect, what can go wrong, and the rules that prevent it.

## Assets

| Asset | Why it matters |
| --- | --- |
| The API server and its network | Compromise exposes the backend, including the home network if self-hosted |
| LLM API key (`GROQ_API_KEY`), GitHub token | Direct cost and abuse |
| Service availability | A dead recruiter link is the main business risk |
| Integrity of published maps | The product's whole claim is "every edge is proven" |
| LLM spend | Unbounded cost on a public demo |
| GitHub App private key, installation tokens, private code (ADR-0013) | The key acts as the App on every installation; a token reads one private repository |

## Trust boundaries

1. **Internet → Caddy/API:** untrusted users submit URLs.
2. **Worker → cloned repo:** file contents are hostile input (paths, sizes, encodings, text crafted for prompt injection).
3. **Worker → LLM:** responses are untrusted output.
4. **API → browser:** graph strings (labels, paths, snippets) originate in untrusted repos.

## Threats and controls

| # | Threat | Control |
| --- | --- | --- |
| T1 | **Code execution** via repo scripts, git hooks, postinstall, build configs | **Never execute repo code.** No `npm`/`npx`/`node`, no builds, no `import()` of repo files. Clone with `-c core.hooksPath=/dev/null`, `--no-recurse-submodules`, `GIT_LFS_SKIP_SMUDGE=1`. Parse with tree-sitter only. |
| T2 | **SSRF / arbitrary fetch** via crafted URLs | Accept only `https://github.com/<owner>/<repo>`, validated by regex, and rebuild the clone URL ourselves (never pass user input to git). Use the `protocol.allow=never` default, with only `https` allowed. Worker egress is limited to GitHub and the LLM API. |
| T3 | **Resource exhaustion**: huge repos, millions of files, giant or minified files, deep nesting | Shallow clone with a blob size filter. Check size via the GitHub API before cloning: the repository's size for the public service, the head commit's files for the GitHub App, which fetches two commits. Cap at 200 MB / 10k files, 1 MB per parsed file. 120 s job timeout (300 s for a pull request), enforced by killing the child process that runs the pipeline. Container CPU, memory and PID limits. One job per worker process. |
| T4 | **Path traversal / symlink escape** out of the temp dir | Don't follow symlinks; resolve every path and assert it stays under the job's temp root. Evidence paths are repo-relative POSIX, and the schema rejects `..`, absolute paths and backslashes. |
| T5 | **Leftover data** between jobs | Each job gets a fresh `mkdtemp` dir, removed in a `finally` block, plus a periodic sweeper for orphaned dirs older than 10 min. Use tmpfs where RAM allows. |
| T6 | **Prompt injection** from repo text (comments, names, README) steering the LLM | Send the LLM only node IDs, types, short labels and paths, never file contents. Validate the output strictly: unknown IDs are dropped, lengths capped, and the schema is enforced. LLM text is always shown as `inferred`. |
| T7 | **XSS** via labels, paths, snippets or LLM summaries | Render everything as React text; no `dangerouslySetInnerHTML` anywhere. Shiki returns tokens that React renders as text, never HTML. CSP on the site (`web/vercel.json`) and on `evident open`. |
| T8 | **Publishing secrets** found in repos | Env var **names** only; values are never read or stored. `.env.example` yields names only; `docker-compose` `environment:` blocks are never read. Snippets come from public repos, but a takedown path exists ([SECURITY.md](../SECURITY.md)) along with a per-repo delete. |
| T9 | **Abuse / cost blow-up**: scripted submissions, shares and reports, LLM spend | Per-client rate limit in Redis, keyed by a salted SHA-256 of the IP so raw IPs are never stored. Global queued-job cap (503 when full), dedupe of identical submissions, cache by commit SHA, a free-tier model for grouping, gallery precomputed. |
| T10 | **Secret leakage** from our own infra | Keys only in the worker's env, never in graphs, logs or the frontend bundle. `.env` git-ignored, gitleaks in pre-commit, least-privilege fine-grained GitHub token (public read only). |
| T11 | **Container escape / lateral movement** | API and worker run as a non-root user with a read-only root filesystem, `no-new-privileges`, all capabilities dropped and a RAM-backed `/tmp`. Postgres and Redis sit on an `internal: true` network with no route out. The API is published on 127.0.0.1 only, behind Caddy at launch. |
| T13 | **Private code** from the GitHub App leaking or outliving its job | The webhook is verified with HMAC-SHA256 before anything is parsed, and its fields are validated before they reach git or a URL. Each job mints a token for one repository with contents read, checks and pull requests write; it lives in memory and reaches git as an environment header, never in argv, URLs, files or logs. Only the merge base and head are fetched, one commit deep, into a temp dir removed in `finally`. Analysis runs with the LLM off, so no private code or label leaves the server. Nothing from the repository is stored: the result goes to the check run, the comment and up to 5 notes on changed lines, and the job keeps no copy. They quote single lines of code, in the repository they came from: symlinks and paths outside the checkout are never read, and passwords, keys and logins in URLs are masked by pattern, which can miss one. The check run is never `failure` and the notes' review only comments, never approving or requesting changes, so Evident can't block a merge |
| T12 | **Supply chain** in our own dependencies | Lockfiles committed, Dependabot, CI on pinned action SHAs, minimal dependencies. |

## Rules (the short version)

1. Never execute repo code.
2. Only `https://github.com/owner/repo`; we build the clone URL.
3. Size, file-count, per-file and time limits on every job.
4. Fresh temp dir per job, wiped in `finally`; sweeper as backup.
5. LLM sees IDs and labels only, and its output is validated against existing IDs.
6. Everything from a repo is rendered as text.
7. Env var names, never values.
8. Rate limits per IP and a hard LLM spend cap.

## Benchmark clones

`evident-bench` fetches each benchmark repo at its pinned SHA into the gitignored `benchmark/.repos/` with the same safe git settings as analysis (no hooks, no symlinks, https only, no LFS) and never installs or runs anything in it. Labellers read those clones as text only.

## Local CLI and Claude skill

The same engine runs on a developer's machine ([ADR-0005](adr/0005-cli-first-three-front-ends.md)). The rules hold there too:

- **Read-only.** The engine never executes repo code and writes only inside `<repo>/.evident/`, which ignores itself (it contains its own `.gitignore`). The single exception is `evident export --out FILE`, which writes exactly the file the user named. It never follows symlinks. Git calls use a fixed argv with hooks, fsmonitor and symlinks disabled and https-only protocols.
- **Offline by default for the skill.** The skill runs `analyze --no-llm`, so nothing leaves the machine. It asks before running its installer, which installs `evident-map` from PyPI, published from the official repo by trusted publishing (no stored token). With an LLM, only node IDs, types, labels and paths are sent (T6), never file contents.
- **`evident open`** binds to `127.0.0.1` only and serves the bundled static UI plus two read-only endpoints: the graph, and file text for snippets. File text is served only for files the graph cites as evidence, resolved inside the repo, never through a symlink, up to 1 MB. Requests whose `Host` isn't `127.0.0.1:<port>` or `localhost:<port>` get 403, which blocks DNS rebinding. Responses carry a CSP and `nosniff`.
- **Telemetry** is opt-in only.

## Share-data rules (`evident share`)

1. Opt-in per run. Never automatic, and the skill never runs it unless the user asks.
2. Uploads **graph metadata only**: node and edge IDs, types, labels, paths, line ranges, findings. **No source code or snippets.** The hosted viewer shows "snippet unavailable" for shared local graphs.
3. Env var names only, never values (T8).
4. Links expire, and can be deleted early.
5. Uploads are validated against the graph schema (whose per-type `attrs` allow no extra fields, so code can't ride along) and integrity checks, size-capped (2 MB) and rate-limited per IP hash. The server stores the re-serialised graph, never the raw body (T3, T7).
6. Links expire after 7 days by default (30 at most). The delete token is returned once, stored only as a SHA-256 hash, and kept by the CLI in `.evident/shares.json`.

## Out of scope (v1)

Private repos and OAuth tokens, multi-tenant accounts, and malicious tree-sitter grammar bugs (we track upstream releases).
