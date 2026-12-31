import type { Metadata } from "next";
import Link from "next/link";
import { Page } from "@/components/SiteChrome";
import { OG_IMAGE, pageMeta, SITE_NAME, SITE_URL } from "@/lib/site";

const PATH = "/analyses/ten-prs-that-needed-fixing/";
const TITLE = "What Evident reports on ten PRs that needed fixing after merge";
const DESCRIPTION =
  "Ten open-source pull requests that passed review and needed a fix within days, and what Evident reported on each: where it helped, and where it stayed silent.";
// The runs were on 2026-12-16; this is the date the article went on the site.
const PUBLISHED = "2026-12-31";

const base = pageMeta(PATH, TITLE, DESCRIPTION);
export const metadata: Metadata = {
  ...base,
  // The headline is long enough on its own; no site-name suffix.
  title: { absolute: TITLE },
  openGraph: { ...base.openGraph, type: "article", title: TITLE, publishedTime: PUBLISHED },
};

const JSON_LD = {
  "@context": "https://schema.org",
  "@type": "TechArticle",
  headline: TITLE,
  description: DESCRIPTION,
  datePublished: PUBLISHED,
  dateModified: PUBLISHED,
  url: `${SITE_URL}${PATH}`,
  mainEntityOfPage: `${SITE_URL}${PATH}`,
  image: `${SITE_URL}${OG_IMAGE.url}`,
  author: { "@type": "Organization", name: "Evident", url: SITE_URL },
  publisher: { "@type": "Organization", name: "Evident", url: SITE_URL },
  about: SITE_NAME,
};

export default function TenPrsArticle() {
  return (
    <Page>
      <script
        type="application/ld+json"
        // Escape "<" so no string in the data can close the script tag.
        dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD).replace(/</g, "\\u003c") }}
      />
      <article className="max-w-[44rem] pt-2xl text-body-md">
        <p className="font-condensed text-label-sm uppercase text-on-surface-muted">Analysis</p>
        <h1 className="mt-md text-headline-lg">{TITLE}</h1>
        <p className="mt-sm text-on-surface-muted">
          <time dateTime={PUBLISHED}>31 December 2026</time>
        </p>
        <p className="mt-md">
          Some pull requests pass review, merge, and need a fix within hours or days. I build
          Evident Change Impact, a GitHub App that shows what a pull request reaches before you
          approve it. So I picked ten of those PRs from well-known open-source projects and ran
          Evident on each one exactly as it was merged. I did this afterwards: none of these
          projects was using Evident.
        </p>
        <p className="mt-md">
          Evident didn&apos;t find any of the bugs. It isn&apos;t a bug finder: it traces which code
          depends on the change. The question was narrower.{" "}
          <strong>Did it point a reviewer at the place that later needed repair?</strong>
        </p>
        <p className="mt-md">
          Sometimes. Here&apos;s all of it, including the cases where it said nothing.
        </p>
        <h2 className="mt-xl text-headline-md">How the PRs were picked</h2>
        <p className="mt-md">
          I wrote the rule before running anything. Each project has at least 1,000 stars and
          isn&apos;t one I developed or benchmarked Evident on. Each PR was repaired within 14 days,
          and the project&apos;s own fix names it as the cause. I took the first ten that qualified,
          ran version 0.6.0 once on each, and kept every result. (The star minimum and a second
          search came after the first search returned mostly tiny repositories, still before any
          run.)
        </p>
        <p className="mt-md">
          The GitHub searches were for merged PRs since 2023 containing: &quot;regression introduced
          in&quot;, &quot;introduced by&quot; with &quot;hotfix&quot;, &quot;caused by&quot; with
          &quot;hotfix production&quot;, &quot;reverts&quot; with &quot;broke production&quot;,
          &quot;introduced in&quot; with &quot;security vulnerability fix&quot;, &quot;regression
          introduced&quot;, &quot;hotfix introduced&quot; and &quot;revert broke&quot;.
        </p>
        <p className="mt-md">
          These PRs were chosen <em>because</em> they went wrong, so nothing here is a success rate.
          All ten were repaired in under four days, six of them within 24 hours, which says good
          things about the people running these projects.
        </p>
        <h2 className="mt-xl text-headline-md">It named the function that was later fixed</h2>
        <p className="mt-md">
          <strong>Polar.</strong>{" "}
          <a
            href="https://github.com/polarsource/polar/pull/15479"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          added metered billing cycles to products defined in a config file. A day later,{" "}
          <a
            href="https://github.com/polarsource/polar/pull/16326"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            a fix
          </a>{" "}
          explained that applying a config without that setting quietly dropped a product&apos;s
          existing cycle.
        </p>
        <p className="mt-md">
          The repair went into <code className="font-mono text-body-sm">_apply_products</code>, in a
          file the original PR never touched. Evident had listed that function as affected, with the
          line that connects it to the change. It was also one of 69 affected symbols, so a reviewer
          would still have had to pick it out.
        </p>
        <p className="mt-md">
          It also got something wrong. The summary said &quot;affects 0 routes&quot;, but two of the
          functions it listed, <code className="font-mono text-body-sm">apply</code> and{" "}
          <code className="font-mono text-body-sm">plan</code>, handle{" "}
          <code className="font-mono text-body-sm">POST /v1/config/apply</code> and{" "}
          <code className="font-mono text-body-sm">POST /v1/config/plan</code>. Polar creates its
          routes through its own <code className="font-mono text-body-sm">APIRouter</code> wrapper,
          which Evident doesn&apos;t recognise. It did say it couldn&apos;t tell what uses those two
          functions, but &quot;0 routes&quot; was false.
        </p>
        <h2 className="mt-xl text-headline-md">It named the right area, not the problem</h2>
        <p className="mt-md">
          <strong>OpenCTI.</strong>{" "}
          <a
            href="https://github.com/OpenCTI-Platform/opencti/pull/19497"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          added logging for telemetry errors. Under two hours later came{" "}
          <a
            href="https://github.com/OpenCTI-Platform/opencti/pull/20237"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            a hotfix
          </a>
          : with tracing or metrics on, the platform crashed at startup. Evident had reported that
          the change runs when the app starts. It didn&apos;t mention the separate process that
          crashed.
        </p>
        <p className="mt-md">
          <strong>Payload.</strong>{" "}
          <a
            href="https://github.com/payloadcms/payload/pull/17310"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          added a shared helper for the admin page&apos;s viewport settings.{" "}
          <a
            href="https://github.com/payloadcms/payload/pull/17351"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            The fix
          </a>
          , almost two days later, covers three failures caused by server-only code getting into the
          browser bundle. It traces one of them to this helper&apos;s import: on the TanStack Start
          dev server, admin pages threw an error when loaded. Evident had named the two admin routes
          that depend on the change. It said nothing about server and browser code mixing.
        </p>
        <p className="mt-md">
          <strong>Svelte.</strong>{" "}
          <a
            href="https://github.com/sveltejs/svelte/pull/19524"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          changed how the compiler handles inspection tags.{" "}
          <a
            href="https://github.com/sveltejs/svelte/pull/19538"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            The fix
          </a>
          , about an hour and a half later, removed stray output from server rendering that also
          broke hydration for some{" "}
          <code className="font-mono text-body-sm">&lt;svelte:window&gt;</code> tags. Evident had
          named the server rendering function that uses the changed code, but nothing about{" "}
          <code className="font-mono text-body-sm">&lt;svelte:window&gt;</code>.
        </p>
        <h2 className="mt-xl text-headline-md">It said what it couldn&apos;t read</h2>
        <p className="mt-md">
          <strong>X Minecraft Launcher.</strong>{" "}
          <a
            href="https://github.com/Voxelum/x-minecraft-launcher/pull/1921"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          used a browser function that isn&apos;t available in the production app, in two places.{" "}
          <a
            href="https://github.com/Voxelum/x-minecraft-launcher/pull/1932"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            The fix
          </a>{" "}
          changed both. One was in a function Evident listed as changed. The other was in a Vue
          file, which Evident listed as not analysed.
        </p>
        <h2 className="mt-xl text-headline-md">It named too much to be useful</h2>
        <p className="mt-md">
          <strong>dotUI.</strong>{" "}
          <a
            href="https://github.com/mehdibha/dotUI/pull/1051"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          changed focus styles across 143 files, and was{" "}
          <a
            href="https://github.com/mehdibha/dotUI/pull/1054"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            reverted
          </a>{" "}
          within the hour over a doubled outline in search fields. Evident listed 932 other affected
          symbols. Search fields were in there. Nobody would have found them.
        </p>
        <h2 className="mt-xl text-headline-md">It missed the place and didn&apos;t say so</h2>
        <p className="mt-md">These two are the worst results here.</p>
        <p className="mt-md">
          <strong>ERPNext.</strong>{" "}
          <a
            href="https://github.com/frappe/erpnext/pull/66346"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          let a production plan row hold its quantity in the stock unit instead of the purchase
          unit. Another function in the same file reads the saved plan back and didn&apos;t pass
          that unit on, so it could ask for 13 boxes instead of 13 single items (
          <a
            href="https://github.com/frappe/erpnext/pull/66485"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            the fix
          </a>
          , three days later). No call connects the two functions, only saved data. Evident
          didn&apos;t name the second one, and didn&apos;t warn that it can&apos;t follow data
          through a database. That&apos;s now a{" "}
          <a
            href="https://github.com/aadilsal/Evident/blob/main/docs/TRUST.md#known-limitations"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            known limitation
          </a>
          ; the tool itself still doesn&apos;t warn about it.
        </p>
        <p className="mt-md">
          <strong>Ghostfolio.</strong>{" "}
          <a
            href="https://github.com/ghostfolio/ghostfolio/pull/7175"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            A PR
          </a>{" "}
          changed a signed-out user from <code className="font-mono text-body-sm">null</code> to{" "}
          <code className="font-mono text-body-sm">undefined</code>. A page template was checking
          for exactly <code className="font-mono text-body-sm">null</code>, so the &quot;Sign
          in&quot; button disappeared from the landing page (
          <a
            href="https://github.com/ghostfolio/ghostfolio/pull/7192"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            the fix
          </a>
          , two days later). Evident doesn&apos;t read Angular templates. It should have said that,
          and it didn&apos;t.
        </p>
        <p className="mt-md">
          <em>Since fixed:</em> version 0.6.1 warns that Angular templates aren&apos;t read when a
          change reaches Angular code. It still doesn&apos;t read them, so it still wouldn&apos;t
          have named this one.
        </p>
        <p className="mt-md">
          Evident&apos;s main promise is that when it doesn&apos;t know, it says so. Here it broke
          that promise twice.
        </p>
        <h2 className="mt-xl text-headline-md">It gave no answer</h2>
        <p className="mt-md">
          <strong>Sentry</strong> (
          <a
            href="https://github.com/getsentry/sentry/pull/129034"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            PR
          </a>
          ,{" "}
          <a
            href="https://github.com/getsentry/sentry/pull/129179"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            fix
          </a>
          ) and <strong>Twenty</strong> (
          <a
            href="https://github.com/twentyhq/twenty/pull/31104"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            PR
          </a>
          ,{" "}
          <a
            href="https://github.com/twentyhq/twenty/pull/31417"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            fix
          </a>
          ) have more than 10,000 source files. That&apos;s the most Evident can analyse today, so
          it stopped and said so instead of guessing. The GitHub App has the same limit, and{" "}
          <a
            href="https://github.com/aadilsal/Evident/blob/main/docs/TRUST.md#known-limitations"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            a few more
          </a>
          .
        </p>
        <h2 className="mt-xl text-headline-md">What I take from it</h2>
        <ul className="mt-md list-disc space-y-sm pl-xl">
          <li>
            <strong>The useful case is the one outside the diff.</strong> Reviewers can already see
            the changed lines. Polar&apos;s fix was in a file they had no reason to open.
          </li>
          <li>
            <strong>A long list isn&apos;t an answer.</strong> One function in 69 is a hint. One in
            932 is noise.
          </li>
          <li>
            <strong>Silent gaps matter more than missed bugs.</strong> A reviewer can work around
            &quot;I can&apos;t read this file&quot;. They can&apos;t work around silence.
          </li>
        </ul>
        <p className="mt-md">
          The{" "}
          <Link href="/install/" className="underline underline-offset-4 hover:text-on-surface">
            GitHub App
          </Link>{" "}
          runs the same analysis on each new pull request. To run it on PRs you&apos;ve already
          merged:
        </p>
        <pre className="mt-md overflow-x-auto rounded-md bg-surface-sunken p-md font-mono text-code-md">
          {"pip install evident-map\nevident diff <commit before the PR> <merge commit> --no-llm"}
        </pre>
        <p className="mt-md">
          Check out the merge commit first. If Evident misses something and doesn&apos;t tell you,{" "}
          <a
            href="https://github.com/aadilsal/Evident/issues"
            className="underline underline-offset-4 hover:text-on-surface"
            rel="noopener noreferrer"
            target="_blank"
          >
            please open an issue
          </a>
          . Those are the reports I want most.
        </p>
      </article>
    </Page>
  );
}
