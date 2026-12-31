import type { ReactNode } from "react";
import { LogoMark } from "./Logo";
import { Mono, cx } from "./ui";

// The visible part of the comment Evident renders for its own PR #18 (version bump 0.6.0 → 0.6.1),
// copied from the rendered Markdown (2026-12-31 layout). Don't edit the wording here: regenerate it from a real comment.

/** An identifier or value from the repo, set like GitHub's inline code. */
function C({ children }: { children: ReactNode }) {
  return (
    <code className="rounded-sm bg-surface-sunken px-xs py-[1px] font-mono text-code-sm">
      {children}
    </code>
  );
}

/** A file:line reference. In the real comment it links to the line at the PR's head commit. */
function Ref({ children }: { children: ReactNode }) {
  return <Mono className="text-code-sm text-on-surface [overflow-wrap:anywhere]">{children}</Mono>;
}

/** A quoted line of code: the proof, marked like a highlighted printout (DESIGN.md). */
function Line({ children }: { children: ReactNode }) {
  return (
    <code className="rounded-sm bg-highlight px-xs py-[1px] font-mono text-code-sm text-on-surface [overflow-wrap:anywhere]">
      {children}
    </code>
  );
}

function H({ children }: { children: ReactNode }) {
  return <h3 className="mt-xl text-headline-md first:mt-0">{children}</h3>;
}

const ENTRIES: { name: string; kind: string; via: ReactNode; ref: string }[] = [
  {
    name: "evident-bench",
    kind: "command",
    via: <C>evident/bench.py</C>,
    ref: "evident/bench.py:28",
  },
  { name: "Dockerfile", kind: "command", via: <C>evident/cache.py</C>, ref: "evident/cache.py:10" },
  {
    name: "engine/src/evident/prbench.py",
    kind: "imported or run directly",
    via: <C>evident/prbench.py</C>,
    ref: "evident/prbench.py:26",
  },
  {
    name: "engine/src/evident/__main__.py",
    kind: "imported or run directly",
    via: (
      <>
        <C>__version__</C> → … → <C>run</C>
      </>
    ),
    ref: "evident/__main__.py:3",
  },
  {
    name: "evident",
    kind: "command",
    via: (
      <>
        <C>__version__</C> → … → <C>run</C>
      </>
    ),
    ref: "engine/pyproject.toml:29",
  },
];

const STORED: { user: string; ref: string; line: string }[] = [
  {
    user: "create_app.submit",
    ref: "service/api.py:128",
    line: "if store.get_graph(gh.owner, gh.name, sha, ENGINE_VERSION) is not None:",
  },
  {
    user: "load_graph",
    ref: "evident/cache.py:58",
    line: "return graph if graph.engine_version == ENGINE_VERSION else None",
  },
  {
    user: "load_manifest",
    ref: "evident/cache.py:43",
    line: 'if raw.get("engineVersion") != ENGINE_VERSION:',
  },
];

const FOLDS = [
  "Execution path",
  "Every affected function (38)",
  "What changed",
  "Everything Evident couldn't follow",
  "Rules behind the level",
];

function Box({ children }: { children: ReactNode }) {
  return (
    <li className="grid grid-cols-[1rem_1fr] gap-x-sm">
      <span
        aria-hidden
        className="mt-[5px] h-[14px] w-[14px] rounded-sm border border-outline-strong bg-surface-sunken"
      />
      <div className="min-w-0">{children}</div>
    </li>
  );
}

export function PrCommentExample({ className }: { className?: string }) {
  return (
    <figure className={cx("min-w-0", className)}>
      <div className="overflow-hidden rounded-lg border border-outline bg-surface">
        <div className="flex flex-wrap items-center gap-x-sm gap-y-xs border-b border-outline bg-surface-raised px-lg py-sm text-body-sm">
          <LogoMark size={20} />
          <span className="font-semibold text-on-surface">evident-change-impact</span>
          <span className="rounded-sm border border-outline px-xs font-condensed text-label-sm text-on-surface-muted">
            bot
          </span>
          <span className="text-on-surface-muted">
            commented on <Mono>aadilsal/Evident#18</Mono>
          </span>
        </div>

        <div className="px-lg py-xl text-body-md">
          <H>
            <span
              aria-hidden
              className="inline-block h-[0.7em] w-[0.7em] rounded-full bg-warning align-baseline"
            />{" "}
            <span className="text-warning">MEDIUM</span>: this change reaches 5 entry points outside
            this PR
          </H>
          <p className="mt-sm">
            <C>ENGINE_VERSION</C>: <C>&quot;0.6.0&quot;</C> → <C>&quot;0.6.1&quot;</C> ·{" "}
            <C>__version__</C>: <C>&quot;0.6.0&quot;</C> → <C>&quot;0.6.1&quot;</C>
          </p>

          <p className="mt-lg font-semibold">What could break if this change is wrong</p>
          <div className="mt-sm overflow-x-auto">
            <table className="w-full min-w-[34rem] border-collapse text-left text-body-sm">
              <thead>
                <tr className="border-b border-outline-strong">
                  <th scope="col" className="py-sm pr-lg font-semibold">
                    Entry point
                  </th>
                  <th scope="col" className="py-sm pr-lg font-semibold">
                    Reached through
                  </th>
                  <th scope="col" className="py-sm font-semibold">
                    Line
                  </th>
                </tr>
              </thead>
              <tbody>
                {ENTRIES.map((e) => (
                  <tr key={e.ref} className="border-b border-outline align-top">
                    <td className="py-sm pr-lg [overflow-wrap:anywhere]">
                      <C>{e.name}</C> ({e.kind})
                    </td>
                    <td className="py-sm pr-lg">{e.via}</td>
                    <td className="py-sm">
                      <Ref>{e.ref}</Ref>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="mt-lg font-semibold">Before you approve:</p>
          <ul className="mt-sm space-y-md">
            <Box>
              Anything cached or stored with <C>ENGINE_VERSION</C> <C>&quot;0.6.0&quot;</C>{" "}
              won&apos;t match <C>&quot;0.6.1&quot;</C>, so it won&apos;t be reused after this
              change.
              <ul className="mt-sm list-disc space-y-xs pl-xl">
                {STORED.map((c) => (
                  <li key={c.user}>
                    <C>{c.user}</C>, <Ref>{c.ref}</Ref>: <Line>{c.line}</Line>
                  </li>
                ))}
              </ul>
            </Box>
          </ul>

          <p className="mt-lg">
            <strong className="font-semibold">How far Evident looked:</strong> Read 2 of 7 changed
            files (1 test file and 4 Evident doesn&apos;t read); followed imports, calls, route
            registrations and model use from the changed code; stopped following callers where there
            were too many; couldn&apos;t follow: whether the changed part runs in the 3 places
            marked maybe, what uses <C>create_app.graph</C> (<Ref>service/api.py:178</Ref>), what
            uses <C>create_app.health</C> (<Ref>service/api.py:312</Ref>) and 8 more.
          </p>

          <div className="mt-lg space-y-xs">
            {FOLDS.map((f) => (
              <div
                key={f}
                className="rounded-md border border-outline px-md py-sm text-body-sm font-semibold text-on-surface-muted"
              >
                ▸ {f}
              </div>
            ))}
          </div>

          <ul className="mt-lg space-y-xs border-t border-outline pt-md text-body-sm">
            {["Changed what I reviewed", "Already knew", "False alarm"].map((t) => (
              <Box key={t}>{t}</Box>
            ))}
          </ul>
        </div>
      </div>
      <figcaption className="mt-sm text-body-sm text-on-surface-muted">
        What Evident posts on its own pull request, a version bump from <Mono>0.6.0</Mono> to{" "}
        <Mono>0.6.1</Mono>. In the comment every file:line links to that line at the pull
        request&apos;s commit, and the folded sections open on GitHub.
      </figcaption>
    </figure>
  );
}
