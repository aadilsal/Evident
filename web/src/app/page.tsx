import Link from "next/link";
import { HeroMap } from "@/components/HeroMap";
import { InstallSkill } from "@/components/InstallSkill";
import { CompareTable, Section, TraceExhibit, TransitSteps, type Stop } from "@/components/landing";
import { RepoInput } from "@/components/RepoInput";
import { Page } from "@/components/SiteChrome";
import { PrCommentExample } from "@/components/PrComment";
import { ButtonLink, Mono, Severity } from "@/components/ui";
import { gallery, heldOut, pct, STACKS } from "@/lib/data";
import { plural } from "@/lib/format";
import { showcase } from "@/lib/showcase";
import { INSTALL_URL } from "@/lib/site";
import { REPO_URL } from "@/lib/source";

const USES = [
  {
    name: "On the web",
    body: "Paste a public GitHub URL and get the map in under a minute. Every view has a link you can share, pinned to the commit.",
    code: "github.com/owner/repo  →  Map this repo",
  },
  {
    name: "In your terminal",
    body: "The same engine runs offline on private code. It writes only inside .evident/ and opens this map on localhost.",
    code: 'evident analyze .\nevident trace "POST /api/orders"\nevident impact Order\nevident open',
  },
  {
    name: "In your coding agent",
    body: "The Evident skill works in Claude Code, Codex, Cursor and other agents. It checks the blast radius before an edit and cites file:line instead of guessing. It installs the CLI on first use, after asking.",
    code: "npx skills add aadilsal/Evident\n\n> what breaks if I change User?\n“3 routes write User: …”",
  },
];

const PR_STEPS: Stop[] = [
  {
    name: "Install",
    body: "Install the GitHub App and choose the repositories it can see.",
    sample: "github.com/apps/evident-change-impact",
  },
  {
    name: "Open a pull request",
    body: "Open or update a pull request. Evident reads both commits as text and follows the changed code to the code that uses it, and lists what it couldn't follow.",
    sample: "opened · synchronize · reopened",
  },
  {
    name: "Read the result",
    body: "A check run on the pull request. One comment when the change reaches code outside its diff, and up to 5 notes on changed lines.",
    sample: "Risk: MEDIUM · used in 35 places",
  },
];

const DOES: [string, string][] = [
  [
    "Points every claim at code.",
    "Each place a change reaches comes with the file and line, and the chain of lines that connects it to the diff.",
  ],
  [
    "Says what it couldn't follow.",
    "Dynamic imports, objects of unknown type and runtime registrations are listed as unknowns, and a change with unknowns can't be LOW.",
  ],
  [
    "Sets risk by rules, not a model.",
    "The same change always gets the same level, and the comment names the rules that raised it.",
  ],
  [
    "Reads your code as text.",
    "Files are parsed with tree-sitter. No installs, builds, scripts or git hooks: your code is never run.",
  ],
  [
    "Keeps no code.",
    "Each analysis fetches two commits into a temporary folder that is deleted when it ends. Nothing from your repository goes to an LLM.",
  ],
];

const DOESNT: [string, string][] = [
  [
    "Approve or reject a pull request.",
    "Its check run is never marked as failed, so it can't block a merge or fail a build.",
  ],
  [
    "Treat LOW as a verdict.",
    "LOW means no existing code that runs was changed and every changed file was read. A new function nobody calls yet can still be wrong.",
  ],
  [
    "Find every effect.",
    "It misses real impact, more on unfamiliar code. What it leaves out isn't proof of no effect.",
  ],
  [
    "Say a behaviour changed.",
    "Impact means a path exists in the code, not that the change breaks anything along it.",
  ],
];

export default function Home() {
  const bench = heldOut();
  const featured = gallery();
  const sample = featured[0] ? showcase(featured[0].slug) : null;
  const totalRepos = bench.repos.length;
  const frameworks = STACKS.adapters.filter((a) => a.kind === "framework").map((a) => a.label);
  const orms = STACKS.adapters.filter((a) => a.kind === "orm").map((a) => a.label);
  const routes = bench.heldOut.routes;

  return (
    <Page>
      {/* 1. What the GitHub App does, in one screen. */}
      <section className="pt-2xl pb-xl">
        <div className="max-w-[44rem]">
          <p className="font-condensed text-label-sm uppercase text-on-surface-muted">
            The AI trust layer for software changes
          </p>
          <h1 className="mt-md text-headline-lg sm:text-display">
            See what a pull request reaches before you approve it.
          </h1>
          <p className="mt-lg max-w-[38rem] text-body-lg text-on-surface-muted">
            The Evident GitHub App shows what a code change affects beyond its diff, with a file and
            line for every claim, and says what it couldn&apos;t verify. You see it as a check run
            and, when there&apos;s something to say, one comment on the pull request.
          </p>
          <div className="mt-xl flex flex-wrap gap-md">
            <ButtonLink href={INSTALL_URL} external variant="primary">
              Install the GitHub App
            </ButtonLink>
            <ButtonLink href="#example">See an example</ButtonLink>
          </div>
          <p className="mt-md text-body-sm text-on-surface-muted">
            Free while in beta · JavaScript, TypeScript and Python repositories · Your code is
            fetched for one analysis, then deleted (
            <Link href="/privacy/" className="underline underline-offset-4 hover:text-on-surface">
              privacy
            </Link>
            )
          </p>
        </div>
      </section>

      {/* 2. A real comment, not a mock-up. */}
      <Section
        id="example"
        eyebrow="Example"
        title="What a reviewer sees on the pull request"
        lead="A version bump, from 0.6.0 to 0.6.1. Evident found where the changed values are used, the lines to read before approving, and what it couldn't confirm."
      >
        <PrCommentExample className="max-w-[52rem]" />
      </Section>

      {/* 3. How the App works. */}
      <Section
        id="how"
        eyebrow="How it works"
        title="Three stops from install to comment"
        lead="It stays quiet when nothing outside the diff is reached: you get the check run and no comment."
        className="mt-3xl"
      >
        <TransitSteps stops={PR_STEPS} cols="md:grid-cols-3" />
      </Section>

      {/* 4. What it promises, and what it doesn't. */}
      <Section
        id="trust"
        eyebrow="What it promises"
        title="What Evident does, and what it doesn't"
        className="mt-3xl"
      >
        <div className="grid gap-2xl md:grid-cols-2">
          <div>
            <h3 className="text-headline-md">It does</h3>
            <ul className="mt-md space-y-md text-body-md">
              {DOES.map(([title, body]) => (
                <li key={title} className="border-l-[3px] border-layer-model pl-md">
                  <span className="font-semibold">{title}</span>{" "}
                  <span className="text-on-surface-muted">{body}</span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h3 className="text-headline-md">It doesn&apos;t</h3>
            <ul className="mt-md space-y-md text-body-md">
              {DOESNT.map(([title, body]) => (
                <li key={title} className="border-l-[3px] border-outline-strong pl-md">
                  <span className="font-semibold">{title}</span>{" "}
                  <span className="text-on-surface-muted">{body}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
        <p className="mt-xl text-body-sm text-on-surface-muted">
          The details, and what it can&apos;t follow yet:{" "}
          <a
            href={`${REPO_URL}/blob/main/docs/TRUST.md`}
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-4 hover:text-on-surface"
          >
            Trust
          </a>{" "}
          ·{" "}
          <Link href="/privacy/" className="underline underline-offset-4 hover:text-on-surface">
            Privacy
          </Link>
        </p>
      </Section>

      {/* 5. The second product: the same engine as a map. */}
      <Section
        id="map"
        eyebrow="Also from the same engine"
        title="Architecture maps"
        lead="The graph behind every pull request comment is also a map you can open: routes, middleware, database tables and external services, each with the lines that prove it. Paste a public GitHub repo, or run it in your terminal or coding agent."
        className="mt-3xl"
      >
        <div className="grid grid-cols-12 gap-x-xl gap-y-2xl">
          <div className="col-span-12 lg:col-span-7">
            <div className="max-w-[36rem]">
              <RepoInput />
            </div>
            <div className="mt-xl max-w-[36rem]">
              <p className="text-label-lg">Or give it to your coding agent</p>
              <p className="mt-xs text-body-sm text-on-surface-muted">
                One command adds the Evident skill to Claude Code, Codex, Cursor and other agents.
                It checks the blast radius before an edit and cites file:line instead of guessing.
              </p>
              <div className="mt-sm">
                <InstallSkill />
              </div>
            </div>
          </div>
          {sample && (
            <div className="col-span-12 min-w-0 lg:col-span-5">
              <TraceExhibit
                route={sample.trace.route}
                hops={sample.trace.hops}
                repo={sample.repo}
                sha={sample.sha}
              />
              <p className="mt-sm text-body-sm text-on-surface-muted">
                A real trace from the gallery. Each hop cites the line that creates it.
              </p>
            </div>
          )}
        </div>
      </Section>

      {/* The map itself, not a screenshot. */}
      {featured[0] && (
        <section aria-label="Live sample map" className="pt-2xl pb-2xl">
          <HeroMap
            slug={featured[0].slug}
            traceRoot={sample?.trace.routeId ?? ""}
            traceLabel={sample?.trace.route ?? "a route"}
            impactRoot={sample?.blast.modelId ?? ""}
            impactLabel={sample?.blast.model ?? "a model"}
          />
        </section>
      )}

      {/* Why the map exists. */}
      <Section
        id="why"
        eyebrow="Why the map"
        title="Most architecture diagrams are guesses. This one shows its work."
        lead="AI diagram tools ask a model to imagine your system from its folders. The result looks right until a box turns out not to exist. Evident extracts the facts first and lets the model do one small, checked job."
      >
        <CompareTable />
      </Section>

      {/* How the map is built. */}
      <Section
        id="map-how"
        eyebrow="How the map is built"
        title="Five stops from repo to map"
        lead="The same pipeline runs on the web, in the CLI and in the Claude skill. Only the last stop involves an LLM, and its output is validated against the graph."
        className="mt-3xl"
      >
        <TransitSteps />
      </Section>

      {/* What you can ask the map, with real answers. */}
      {sample && (
        <Section
          id="questions"
          eyebrow="What it answers"
          title="The questions you have on day one of a new codebase"
          className="mt-3xl"
        >
          <div className="grid gap-2xl md:grid-cols-3">
            <div className="border-t-[3px] border-layer-route pt-md">
              <h3 className="text-headline-md">What does this request do?</h3>
              <p className="mt-sm text-body-md text-on-surface-muted">
                Pick a route. The path lights up through middleware, handlers and calls to every
                table and service it touches, with the code for each hop.
              </p>
              <Mono className="mt-md block text-code-sm">
                {sample.trace.route} → {plural(sample.trace.hops.length - 1, "hop")}
              </Mono>
            </div>
            <div className="border-t-[3px] border-layer-model pt-md">
              <h3 className="text-headline-md">What depends on this?</h3>
              <p className="mt-sm text-body-md text-on-surface-muted">
                Select a table, file or env var and see what Evident found depending on it before
                you edit it.
              </p>
              {sample.blast.model && (
                <Mono className="mt-md block text-code-sm">
                  {sample.blast.model}: {plural(sample.blast.routes.length, "route")},{" "}
                  {plural(sample.blast.total, "dependent")}
                </Mono>
              )}
            </div>
            <div className="border-t-[3px] border-layer-middleware pt-md">
              <h3 className="text-headline-md">What needs a second look?</h3>
              <p className="mt-sm text-body-md text-on-surface-muted">
                Health checks flag writes with no auth guard, unvalidated request bodies, import
                cycles, unused models and undocumented env vars.
              </p>
              {sample.finding && (
                <p className="mt-md text-code-sm">
                  <Severity severity={sample.finding.severity as "error" | "warning" | "info"} />{" "}
                  <span className="text-body-sm">{sample.finding.message}</span>
                </p>
              )}
            </div>
          </div>
          <p className="mt-xl text-body-sm text-on-surface-muted">
            Examples from{" "}
            <Link href={`/map/?gallery=${sample.slug}`} className="underline underline-offset-4">
              {sample.repo}
            </Link>
            , {plural(sample.counts.routes, "route")}, {plural(sample.counts.models, "model")},{" "}
            {plural(sample.counts.services, "service")}.
          </p>
        </Section>
      )}

      {/* Map benchmark. */}
      <Section
        id="accuracy"
        eyebrow="Map accuracy"
        title="The map is measured, not promised"
        lead={`These numbers are for the architecture map only. It was scored on ${totalRepos} repos the engine wasn't developed on, chosen by a fixed rule and labelled before it ran. It isn't perfect, and the misses are published too.`}
        className="mt-3xl"
      >
        <ul className="mb-xl flex flex-wrap gap-x-lg gap-y-xs text-body-sm text-on-surface-muted">
          <li>
            <Mono className="text-on-surface">{pct(routes.precision.value)}</Mono> map route
            precision
          </li>
          <li>
            <Mono className="text-on-surface">{pct(routes.recall.value)}</Mono> map route recall
          </li>
          <li>
            <Mono className="text-on-surface">{totalRepos}</Mono> repos it had never seen
          </li>
          <li>
            <Mono className="text-on-surface">0</Mono> lines of your code executed
          </li>
        </ul>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[32rem] text-left">
            <thead>
              <tr className="border-b border-outline font-condensed text-label-sm uppercase text-on-surface-muted">
                <th className="py-sm font-semibold">Category</th>
                <th className="py-sm text-right font-semibold">Precision</th>
                <th className="py-sm text-right font-semibold">Recall</th>
                <th className="py-sm text-right font-semibold">Labelled items</th>
              </tr>
            </thead>
            <tbody>
              {(["routes", "models", "services", "edges"] as const).map((c) => {
                const m = bench.heldOut[c];
                return (
                  <tr key={c} className="border-b border-outline">
                    <td className="py-sm capitalize">
                      {c === "edges" ? "route → table edges" : c}
                    </td>
                    <td className="py-sm text-right">
                      <Mono>{pct(m.precision.value)}</Mono>
                    </td>
                    <td className="py-sm text-right">
                      <Mono>{pct(m.recall.value)}</Mono>
                    </td>
                    <td className="py-sm text-right">
                      <Mono className="text-on-surface-muted">{m.items}</Mono>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-md text-body-sm text-on-surface-muted">
          Engine {bench.engine}. Labels were written by an AI assistant and are awaiting the
          owner&apos;s review.{" "}
          <Link href="/benchmarks/" className="underline underline-offset-4">
            Full results, intervals and misses
          </Link>{" "}
          · Supports {frameworks.join(", ")} with {orms.join(", ")}.{" "}
          <Link href="/stacks/" className="underline underline-offset-4">
            Per-adapter scores
          </Link>
        </p>
        <p className="mt-sm text-body-sm text-on-surface-muted">
          The benchmark for pull request analysis isn&apos;t public yet. It will be published,
          misses included, before Evident is called production-ready.
        </p>
      </Section>

      {/* Where to use the map. */}
      <Section
        id="use"
        eyebrow="Three ways to use the map"
        title="Same engine, wherever you work"
        className="mt-3xl"
      >
        <div className="grid gap-2xl md:grid-cols-3">
          {USES.map((u) => (
            <div key={u.name}>
              <h3 className="text-label-lg">{u.name}</h3>
              <p className="mt-sm text-body-md text-on-surface-muted">{u.body}</p>
              <pre className="mt-md overflow-x-auto rounded-md bg-surface-sunken p-md font-mono text-code-sm">
                <code>{u.code}</code>
              </pre>
            </div>
          ))}
        </div>
      </Section>

      {/* Try the map. */}
      <Section
        id="gallery"
        eyebrow="Try it now"
        title="Open a pre-analysed map, or map your own repo"
        className="mt-3xl"
      >
        <ul className="divide-y divide-outline border-y border-outline">
          {featured.map((g) => (
            <li key={g.slug}>
              <Link
                href={`/map/?gallery=${g.slug}`}
                className="flex flex-wrap items-baseline gap-x-lg gap-y-xs py-md hover:bg-surface-raised"
              >
                <Mono className="text-code-md">{g.repo}</Mono>
                <span className="text-body-sm text-on-surface-muted">{g.blurb}</span>
                <Mono className="ml-auto text-code-sm tabular text-on-surface-muted">
                  {plural(g.routes, "route")} · {plural(g.models, "model")} ·{" "}
                  {plural(g.findings, "finding")}
                </Mono>
              </Link>
            </li>
          ))}
        </ul>
        <div className="mt-2xl grid gap-lg md:grid-cols-[1fr_auto] md:items-center">
          <div className="max-w-[36rem]">
            <RepoInput />
          </div>
          <ButtonLink href="/gallery/">Browse the gallery</ButtonLink>
        </div>
      </Section>
    </Page>
  );
}
