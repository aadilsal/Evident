import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Page } from "@/components/SiteChrome";

export const metadata: Metadata = pageMeta(
  "/privacy/",
  "Privacy",
  "What Evident Change Impact collects when it analyses a pull request, how long it keeps it, and what it never stores: your code is fetched, read, then deleted.",
);

export default function PrivacyPage() {
  return (
    <Page>
      <article className="max-w-[48rem] pt-2xl text-body-md">
        <h1 className="text-headline-lg">Privacy</h1>
        <p className="mt-sm text-on-surface-muted">Last updated 2026-12-31.</p>
        <h2 className="mt-xl text-headline-md">What the hosted service stores</h2>
        <ul className="mt-sm list-disc space-y-sm pl-xl">
          <li>
            The public GitHub repos you submit, and the graphs built from them: names, paths, line
            numbers and labels. Source code is not stored; snippets are loaded from GitHub in your
            browser.
          </li>
          <li>Job records: repo, commit, status and timing.</li>
          <li>
            A salted hash of your IP address, used only for rate limiting. Raw IP addresses are not
            stored.
          </li>
          <li>
            Reports you send with &quot;Report wrong edge&quot;: the element ID and your optional
            note.
          </li>
          <li>
            Shared maps from <code className="font-mono">evident share</code>: graph metadata only,
            no code, deleted when the link expires.
          </li>
        </ul>
        <h2 className="mt-xl text-headline-md">The GitHub App</h2>
        <p className="mt-sm">
          The App can read private repositories, so it works differently from the website.
        </p>
        <ul className="mt-sm list-disc space-y-sm pl-xl">
          <li>
            When a pull request is opened or updated in a repository where it&apos;s installed, it
            fetches two commits, the pull request&apos;s head and its merge base, into a temporary
            directory on our server. The directory is deleted when the analysis ends, whether it
            succeeds or fails.
          </li>
          <li>
            It keeps no code and no analysis. The result goes to a check run, at most one comment on
            the pull request and up to five notes on its changed lines. All are on GitHub, in your
            repository, and can quote single lines of the changed code. They stay there until you
            delete them.
          </li>
          <li>
            The job queue keeps the repository&apos;s owner and name, the pull request number and
            the commit IDs for up to an hour after the analysis, so that a repeated webhook
            isn&apos;t analysed twice. The same details appear in the server&apos;s logs, which are
            rotated by size (at most 30 MB per service) and overwritten, not archived.
          </li>
          <li>
            LLM grouping is off in the App. Nothing from your repository is sent to Groq or any
            other third party.
          </li>
          <li>
            Uninstalling stops all access. There&apos;s nothing stored on our side to delete; check
            runs and comments already posted stay on GitHub.
          </li>
        </ul>
        <h2 className="mt-xl text-headline-md">What it never stores</h2>
        <ul className="mt-sm list-disc space-y-sm pl-xl">
          <li>Environment variable values. Evident reads variable names only.</li>
          <li>
            Code from private repositories. The website accepts only public GitHub URLs, and the
            GitHub App holds private code only for the length of one analysis.
          </li>
          <li>
            Cookies or tracking identifiers. The theme choice stays in your browser&apos;s local
            storage. Page-view counts use Vercel Web Analytics, which sets no cookies and keeps no
            personal data; the local viewer from <code className="font-mono">evident open</code>{" "}
            doesn&apos;t include it.
          </li>
        </ul>
        <h2 className="mt-xl text-headline-md">Third parties</h2>
        <p className="mt-sm">
          Node IDs, types, labels and paths (never file contents) may be sent to Groq to suggest
          groups. Your browser loads code snippets directly from GitHub. The site is hosted on
          Vercel and the API on a single server we run.
        </p>
        <h2 className="mt-xl text-headline-md">The CLI and the Claude skill</h2>
        <p className="mt-sm">
          They run on your machine and send nothing unless you enable LLM grouping or run{" "}
          <code className="font-mono">evident share</code>. Telemetry is off unless you opt in.
        </p>
        <h2 className="mt-xl text-headline-md">Removal</h2>
        <p className="mt-sm">
          To remove a published map of your repo, open an issue on the Evident repository or follow
          SECURITY.md.
        </p>
      </article>
    </Page>
  );
}
