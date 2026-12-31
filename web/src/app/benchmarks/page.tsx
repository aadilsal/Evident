import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { HistoryChart } from "@/components/HistoryChart";
import { Page } from "@/components/SiteChrome";
import { Mono, shortSha } from "@/components/ui";
import {
  benchmarkHistory,
  benchmarkLatest,
  heldOut,
  pct,
  type Interval,
  type Metric,
} from "@/lib/data";
import { plural } from "@/lib/format";
import { REPO_URL } from "@/lib/source";

export const metadata: Metadata = pageMeta(
  "/benchmarks/",
  "Benchmarks",
  "How accurately Evident finds routes, models, services and the edges between them, measured against hand-labelled ground truth on pinned open-source repos.",
);

const CATS = ["routes", "models", "services", "edges"] as const;

function MetricRow({ name, m }: { name: string; m?: Metric }) {
  if (!m) return null;
  return (
    <tr className="border-b border-outline">
      <td className="py-sm capitalize">{name}</td>
      <td className="py-sm text-right">
        <Mono>{pct(m.precision)}</Mono>
      </td>
      <td className="py-sm text-right">
        <Mono>{pct(m.recall)}</Mono>
      </td>
      <td className="py-sm text-right">
        <Mono>{pct(m.f1)}</Mono>
      </td>
      <td className="py-sm text-right">
        <Mono className="text-on-surface-muted">{pct(m.hallucinationRate)}</Mono>
      </td>
      <td className="py-sm text-right">
        <Mono className="text-on-surface-muted">
          {m.tp ?? "–"} / {m.fp ?? "–"} / {m.fn ?? "–"}
        </Mono>
      </td>
    </tr>
  );
}

function Head() {
  return (
    <thead>
      <tr className="border-b border-outline font-condensed text-label-sm uppercase text-on-surface-muted">
        <th className="py-sm text-left font-semibold">Category</th>
        <th className="py-sm text-right font-semibold">Precision</th>
        <th className="py-sm text-right font-semibold">Recall</th>
        <th className="py-sm text-right font-semibold">F1</th>
        <th className="py-sm text-right font-semibold">Hallucination</th>
        <th className="py-sm text-right font-semibold">TP / FP / FN</th>
      </tr>
    </thead>
  );
}

const NAMES: Record<string, string> = { edges: "route → model edges" };

function Range({ m }: { m: Interval }) {
  return (
    <td className="py-sm text-right">
      <Mono>{pct(m.value)}</Mono>{" "}
      <Mono className="text-code-sm text-on-surface-muted">
        {pct(m.low)} to {pct(m.high)}
      </Mono>
    </td>
  );
}

export default function BenchmarksPage() {
  const latest = benchmarkLatest();
  const runs = benchmarkHistory();
  const held = heldOut();
  const count = (r: Record<string, string[]>) =>
    Object.values(r).reduce((n, keys) => n + keys.length, 0);
  return (
    <Page>
      <h1 className="pt-2xl text-headline-lg">Benchmarks</h1>
      <p className="mt-sm max-w-[48rem] text-body-lg text-on-surface-muted">
        How engine {held.engine} does on {held.repos.length} repos it wasn&apos;t developed on. They
        were chosen by a{" "}
        <a
          className="underline underline-offset-4"
          href={`${REPO_URL}/blob/main/docs/adr/0009-held-out-benchmark.md`}
        >
          fixed rule
        </a>
        , labelled from source before the engine ran, and scored once on a frozen commit.
      </p>

      <section className="mt-2xl overflow-x-auto">
        <h2 className="text-headline-md">On unseen repos</h2>
        <table className="mt-md w-full min-w-[720px] text-left">
          <thead>
            <tr className="border-b border-outline font-condensed text-label-sm uppercase text-on-surface-muted">
              <th className="py-sm font-semibold">Category</th>
              <th className="py-sm text-right font-semibold">Repos</th>
              <th className="py-sm text-right font-semibold">Items</th>
              <th className="py-sm text-right font-semibold">Precision (95% interval)</th>
              <th className="py-sm text-right font-semibold">Recall (95% interval)</th>
              <th className="py-sm text-right font-semibold">All right</th>
            </tr>
          </thead>
          <tbody>
            {CATS.filter((c) => held.heldOut[c]).map((c) => {
              const m = held.heldOut[c];
              return (
                <tr key={c} className="border-b border-outline">
                  <td className="py-sm capitalize">{NAMES[c] ?? c}</td>
                  <td className="py-sm text-right">
                    <Mono className="text-on-surface-muted">{m.repos}</Mono>
                  </td>
                  <td className="py-sm text-right">
                    <Mono className="text-on-surface-muted">{m.items}</Mono>
                  </td>
                  <Range m={m.precision} />
                  <Range m={m.recall} />
                  <td className="py-sm text-right">
                    <Mono className="text-on-surface-muted">
                      {m.perfectRepos} of {m.repos}
                    </Mono>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="mt-md max-w-[48rem] text-body-sm text-on-surface-muted">
          Precision: of what Evident drew, how much is real. Recall: of what&apos;s really there,
          how much it drew. The intervals are wide because a repo is usually either all right or
          badly wrong, so what matters is which kind yours is.
        </p>
      </section>

      <section className="mt-2xl overflow-x-auto">
        <h2 className="text-headline-md">What it missed</h2>
        <table className="mt-md w-full min-w-[640px] text-left">
          <thead>
            <tr className="border-b border-outline font-condensed text-label-sm uppercase text-on-surface-muted">
              <th className="py-sm font-semibold">Repo</th>
              {CATS.map((c) => (
                <th key={c} className="py-sm text-right font-semibold">
                  {c} F1
                </th>
              ))}
              <th className="py-sm text-right font-semibold">Missed</th>
              <th className="py-sm text-right font-semibold">Extra</th>
            </tr>
          </thead>
          <tbody>
            {held.repos.map((r) => (
              <tr key={r.repo} className="border-b border-outline">
                <td className="py-sm">
                  <Mono className="text-code-md">{r.repo}</Mono>{" "}
                  <Mono className="text-code-sm text-on-surface-muted">@ {shortSha(r.sha)}</Mono>
                </td>
                {CATS.map((c) => {
                  const m = r.categories[c];
                  const measured = m && (m.tp ?? 0) + (m.fp ?? 0) + (m.fn ?? 0) > 0;
                  return (
                    <td key={c} className="py-sm text-right">
                      <Mono className={measured ? "" : "text-on-surface-muted"}>
                        {measured ? pct(m.f1) : "n/a"}
                      </Mono>
                    </td>
                  );
                })}
                <td className="py-sm text-right">
                  <Mono className="text-on-surface-muted">{count(r.misses)}</Mono>
                </td>
                <td className="py-sm text-right">
                  <Mono className="text-on-surface-muted">{count(r.extras)}</Mono>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-md max-w-[48rem] text-body-sm text-on-surface-muted">
          The{" "}
          <a
            className="underline underline-offset-4"
            href={`${REPO_URL}/blob/main/benchmark/held-out/README.md`}
          >
            cause of each failure
          </a>{" "}
          is written up, and every missed item is in the published results file.
        </p>
      </section>

      <section className="mt-2xl max-w-[48rem] text-body-md text-on-surface-muted">
        <h2 className="text-headline-md text-on-surface">Read this with the numbers</h2>
        <ul className="mt-md list-disc space-y-sm pl-xl">
          <li>
            The labels were written from source by an AI assistant that also worked on the engine,
            and are awaiting the owner&apos;s review.
          </li>
          <li>
            Three repos per framework, 10 to 150 source files each, all starred. Edges are labelled
            on {plural(held.heldOut.edges.repos, "repo")}.
          </li>
          <li>
            A repo whose failures lead to a fix moves to the regression suite below and is replaced,
            so this number is always for code the engine hasn&apos;t been tuned on.
          </li>
        </ul>
      </section>

      <section className="mt-3xl border-t border-outline pt-2xl">
        <h2 className="text-headline-lg">Regression suite</h2>
        <p className="mt-sm max-w-[48rem] text-body-lg text-on-surface-muted">
          {latest.repos.length} repos the engine is developed against, following the{" "}
          <a
            className="underline underline-offset-4"
            href={`${REPO_URL}/blob/main/docs/labelling-guide.md`}
          >
            labelling guide
          </a>
          . Scores here are close to 100% by construction: failures get fixed until they pass. They
          run in CI to catch a change that breaks something, and say nothing about new repos.
        </p>
      </section>

      <section className="mt-2xl overflow-x-auto">
        <h2 className="text-headline-md">Latest run</h2>
        <table className="mt-md w-full min-w-[640px] text-left">
          <Head />
          <tbody>
            {CATS.map((c) => (
              <MetricRow key={c} name={c} m={latest.categories[c]} />
            ))}
          </tbody>
        </table>
      </section>

      <section className="mt-2xl">
        <h2 className="text-headline-md">F1 over time</h2>
        <div className="mt-md">
          <HistoryChart runs={runs} />
        </div>
      </section>

      <section className="mt-2xl overflow-x-auto">
        <h2 className="text-headline-md">Per repo</h2>
        <table className="mt-md w-full min-w-[640px] text-left">
          <thead>
            <tr className="border-b border-outline font-condensed text-label-sm uppercase text-on-surface-muted">
              <th className="py-sm font-semibold">Repo</th>
              {CATS.map((c) => (
                <th key={c} className="py-sm text-right font-semibold">
                  {c} F1
                </th>
              ))}
              <th className="py-sm text-right font-semibold">Time</th>
            </tr>
          </thead>
          <tbody>
            {latest.repos.map((r) => (
              <tr key={r.repo} className="border-b border-outline">
                <td className="py-sm">
                  <Mono className="text-code-md">{r.repo}</Mono>{" "}
                  <Mono className="text-code-sm text-on-surface-muted">@ {shortSha(r.sha)}</Mono>
                </td>
                {CATS.map((c) => (
                  <td key={c} className="py-sm text-right">
                    <Mono className={r.categories[c] ? "" : "text-on-surface-muted"}>
                      {r.categories[c] ? pct(r.categories[c].f1) : "n/a"}
                    </Mono>
                  </td>
                ))}
                <td className="py-sm text-right">
                  <Mono className="text-on-surface-muted">{r.seconds.toFixed(1)}s</Mono>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="mt-2xl max-w-[48rem] text-body-md text-on-surface-muted">
        <h2 className="text-headline-md text-on-surface">How to read this</h2>
        <ul className="mt-md list-disc space-y-sm pl-xl">
          <li>
            Hallucination: the share of drawn items that match nothing in the labels. Routes the
            engine itself marks as dynamic (computed paths, low confidence) are drawn dashed and
            counted here, not as false positives.
          </li>
          <li>
            {latest.repos.length} repos: 8 of the author&apos;s public projects, the rest public
            open-source apps.
          </li>
          <li>
            Re-run it yourself in <Mono>engine/</Mono>: <Mono>uv run evident-bench</Mono>, or{" "}
            <Mono>uv run evident-bench --held-out</Mono> for the unseen repos.
          </li>
        </ul>
      </section>
    </Page>
  );
}
