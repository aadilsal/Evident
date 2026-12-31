import type { Metadata } from "next";
import Link from "next/link";
import { Section, TransitSteps, type Stop } from "@/components/landing";
import { Page } from "@/components/SiteChrome";
import { PrCommentExample } from "@/components/PrComment";
import { ButtonLink } from "@/components/ui";
import { DEMO_PR_URL, DESCRIPTION, INSTALL_URL, pageMeta, SITE_NAME, SITE_URL } from "@/lib/site";
import { REPO_URL } from "@/lib/source";

export const metadata: Metadata = pageMeta("/", undefined, DESCRIPTION);

// Structured data for search engines: the App as free developer software, and who makes it.
const JSON_LD = [
  {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    name: SITE_NAME,
    applicationCategory: "DeveloperApplication",
    operatingSystem: "GitHub",
    url: SITE_URL,
    description: DESCRIPTION,
    installUrl: INSTALL_URL,
    offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
  },
  {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: "Evident",
    url: SITE_URL,
    logo: `${SITE_URL}/icon.svg`,
    sameAs: [REPO_URL],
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
  return (
    <Page>
      <script
        type="application/ld+json"
        // Escape "<" so no string in the data can close the script tag.
        dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD).replace(/</g, "\\u003c") }}
      />
      {/* 1. What the GitHub App does, in one screen. */}
      <section className="pt-2xl pb-xl">
        <div className="max-w-[44rem]">
          <p className="font-condensed text-label-sm uppercase text-on-surface-muted">
            Evident Change Impact
          </p>
          <h1 className="mt-md text-headline-lg sm:text-display">
            See what a pull request reaches before you approve it.
          </h1>
          <p className="mt-lg max-w-[38rem] text-body-lg text-on-surface-muted">
            The Evident GitHub App shows a code change&apos;s blast radius: what it affects beyond
            its diff, with a file and line for every claim, and says what it couldn&apos;t verify.
            You see it as a check run and, when there&apos;s something to say, one comment on the
            pull request.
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
        <p className="mt-md text-body-sm text-on-surface-muted">
          See one live: a one-line tax change in a demo bookshop, which reaches 5 routes outside the
          diff (
          <a
            href={DEMO_PR_URL}
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            the pull request on GitHub
          </a>
          ).
        </p>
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
        <p className="mt-lg text-body-sm text-on-surface-muted">
          Step by step, with the limits:{" "}
          <Link href="/install/" className="underline underline-offset-4 hover:text-on-surface">
            the install guide
          </Link>
          .
        </p>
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

      {/* The second product, one line away (D-022). */}
      <p className="mt-3xl border-t border-outline pt-xl text-body-md text-on-surface-muted">
        The same engine also draws an architecture map of any repository, with the line behind every
        box.{" "}
        <Link href="/architecture-map/" className="text-on-surface underline underline-offset-2">
          See the architecture map
        </Link>
        .
      </p>
    </Page>
  );
}
