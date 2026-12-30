import type { ReactNode } from "react";
import { LogoMark } from "./Logo";
import { Mono, cx } from "./ui";

// The visible part of the comment Evident posted on its own PR #18 (version bump 0.6.0 → 0.6.1),
// copied from the posted Markdown. Don't edit the wording here: regenerate it from a real comment.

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

const CHAINS: { user: string; ref: string; line: string }[] = [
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

const UNCHECKED = [
  "3 places may not use the change: the code leads to them, but Evident can't tell whether the changed part is what runs there.",
  "Nothing Evident can read uses create_app.graph (service/api.py:178). Something else may.",
  "Nothing Evident can read uses create_app.health (service/api.py:312). Something else may.",
  "Nothing Evident can read uses create_app.submit (service/api.py:114). Something else may.",
  "Nothing Evident can read uses __getattr__ (service/api.py:327). Something else may.",
  "14 calls to .to_dict() may run CommandResult.to_dict. Other classes have a method with that name, so Evident didn't follow them.",
  "Evident stopped following callers at main, _child and analyse.",
  "engine/pyproject.toml: not read (build file).",
  "engine/uv.lock: not read (build file).",
  "web/package-lock.json: not read (build file).",
  "web/package.json: not read (build file).",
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
          <H>What this pull request changes</H>
          <p className="mt-sm">
            Edits 2 values, in 1 file. Outside this PR, the changed code is used in 35 places, and
            maybe in 3 more.
          </p>
          <p className="mt-md">
            <strong className="font-semibold">
              Risk: <span className="text-warning">MEDIUM</span>
            </strong>
            , mainly because 5 commands or scripts run this code (<Ref>evident/bench.py:28</Ref>).
          </p>
          <p className="mt-md text-body-sm text-on-surface-muted">
            Also: some uses couldn&apos;t be confirmed (<Ref>evident/cli.py:686</Ref>) · some code
            Evident couldn&apos;t trace further (<Ref>service/api.py:178</Ref>) · callers
            weren&apos;t followed to the end (<Ref>scripts/build_gallery.py:47</Ref>) · 4 changed
            files weren&apos;t read (build files) (<Ref>engine/pyproject.toml:1</Ref>)
          </p>

          <div className="mt-lg overflow-x-auto">
            <table className="w-full min-w-[34rem] border-collapse text-left text-body-sm">
              <thead>
                <tr className="border-b border-outline-strong">
                  <th scope="col" className="py-sm pr-lg font-semibold">
                    Changed
                  </th>
                  <th scope="col" className="py-sm pr-lg font-semibold">
                    What changed
                  </th>
                  <th scope="col" className="py-sm font-semibold">
                    Used outside this PR
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-b border-outline align-top">
                  <td className="py-sm pr-lg">
                    <C>ENGINE_VERSION</C> in <Ref>evident/__init__.py:8</Ref>
                  </td>
                  <td className="py-sm pr-lg">
                    <C>&quot;0.6.0&quot;</C> → <C>&quot;0.6.1&quot;</C>
                  </td>
                  <td className="py-sm">28 places, maybe 3 more</td>
                </tr>
                <tr className="border-b border-outline align-top">
                  <td className="py-sm pr-lg">
                    <C>__version__</C> in <Ref>evident/__init__.py:6</Ref>
                  </td>
                  <td className="py-sm pr-lg">
                    <C>&quot;0.6.0&quot;</C> → <C>&quot;0.6.1&quot;</C>
                  </td>
                  <td className="py-sm">7 places</td>
                </tr>
              </tbody>
            </table>
          </div>

          <H>Where the change reaches</H>
          {CHAINS.map((c, i) => (
            <div key={c.user} className="mt-lg">
              <h4 className="font-semibold">
                {i + 1}. <C>{c.user}</C> uses <C>ENGINE_VERSION</C>
              </h4>
              <ol className="mt-sm list-decimal space-y-xs pl-xl marker:font-mono marker:text-on-surface-muted">
                <li>
                  <Ref>evident/__init__.py:8</Ref>: <C>ENGINE_VERSION</C>, changed in this PR
                </li>
                <li>
                  <Ref>{c.ref}</Ref> in <C>{c.user}</C>: <Line>{c.line}</Line>
                </li>
              </ol>
            </div>
          ))}

          <H>Before you approve</H>
          <ul className="mt-sm space-y-md">
            <Box>
              <strong className="font-semibold">Check:</strong> anything cached or stored with{" "}
              <C>ENGINE_VERSION</C> <C>&quot;0.6.0&quot;</C> won&apos;t match{" "}
              <C>&quot;0.6.1&quot;</C>, so it won&apos;t be reused after this change.
              <ul className="mt-sm list-disc space-y-xs pl-xl">
                {CHAINS.map((c) => (
                  <li key={c.user}>
                    <C>{c.user}</C>, <Ref>{c.ref}</Ref>: <Line>{c.line}</Line>
                  </li>
                ))}
              </ul>
            </Box>
            <Box>
              Read the 35 places the change reaches (above, and the full list below). Each one runs
              the changed code, so a mistake shows up there.
            </Box>
            <Box>
              Evident couldn&apos;t confirm 3 more uses: it&apos;s reached through a shared object
              (COMMANDS is built from _diff_cmd), and Evident can&apos;t tell whether the changed
              part is what runs there. Look at them yourself: <Ref>evident/cli.py:686</Ref>,{" "}
              <Ref>risk/rules.py:432</Ref>, <Ref>risk/evaluator.py:39</Ref>.
            </Box>
            <Box>
              Review by hand what Evident didn&apos;t read: 4 changed files weren&apos;t read (build
              files).
            </Box>
          </ul>

          <p className="mt-lg text-body-sm text-on-surface-muted">
            Evident doesn&apos;t approve or reject pull requests. It shows what this change reaches,
            with the lines that prove it, and what it couldn&apos;t follow.
          </p>

          <details className="group mt-lg rounded-md border border-outline">
            <summary className="cursor-pointer px-md py-sm text-body-sm font-semibold hover:bg-surface-raised">
              What Evident couldn&apos;t check
            </summary>
            <ul className="list-disc space-y-xs border-t border-outline py-md pl-2xl pr-md text-body-sm">
              {UNCHECKED.map((u) => (
                <li key={u} className="[overflow-wrap:anywhere]">
                  {u}
                </li>
              ))}
            </ul>
          </details>
        </div>
      </div>
      <figcaption className="mt-sm text-body-sm text-on-surface-muted">
        The comment Evident posted on its own pull request, a version bump from <Mono>0.6.0</Mono>{" "}
        to <Mono>0.6.1</Mono>. In the comment every file:line links to that line at the pull
        request&apos;s commit. Also folded below it: all 38 places, the path as a diagram, and the
        rules behind the risk level.
      </figcaption>
    </figure>
  );
}
