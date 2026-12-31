import type { Metadata } from "next";
import Link from "next/link";
import { Page } from "@/components/SiteChrome";
import { ButtonLink } from "@/components/ui";
import { DEMO_PR_URL, INSTALL_URL, pageMeta } from "@/lib/site";
import { REPO_URL } from "@/lib/source";

export const metadata: Metadata = pageMeta(
  "/install/",
  "Install Evident Change Impact",
  "How to install the Evident Change Impact GitHub App, from choosing repositories to the first pull request comment, with its size, time and language limits.",
);

const link = "underline underline-offset-4 hover:text-on-surface";

export default function InstallPage() {
  return (
    <Page>
      <article className="max-w-[48rem] pt-2xl text-body-md">
        <h1 className="text-headline-lg">Install Evident Change Impact</h1>
        <p className="mt-sm text-on-surface-muted">
          From the install button to the first comment on a pull request. Last updated 2026-12-31.
        </p>
        <div className="mt-lg">
          <ButtonLink href={INSTALL_URL} external variant="primary">
            Install the GitHub App
          </ButtonLink>
        </div>

        <h2 className="mt-xl text-headline-md">1. Choose the repositories</h2>
        <p className="mt-sm">
          The button opens GitHub&apos;s own install page. Pick your account or organisation, then
          all repositories or only the ones you choose. You can change the list later in GitHub
          under Settings → Applications. The App asks for:
        </p>
        <ul className="mt-sm list-disc space-y-sm pl-xl">
          <li>Contents: read, to fetch the two commits of a pull request.</li>
          <li>Pull requests: read and write, to post one comment and notes on changed lines.</li>
          <li>Checks: read and write, to report a check run.</li>
          <li>Metadata: read, which GitHub requires of every App.</li>
        </ul>
        <p className="mt-sm">
          There is no account to create and nothing to add to your repository: no configuration
          file, workflow or secret.
        </p>

        <h2 className="mt-xl text-headline-md">2. Open a pull request</h2>
        <p className="mt-sm">
          Evident runs when a pull request is opened, reopened, marked ready for review, or gets a
          new commit. Drafts and closed pull requests are skipped. Pull requests opened before you
          installed it are analysed on their next commit.
        </p>

        <h2 className="mt-xl text-headline-md">3. Read the check run</h2>
        <p className="mt-sm">
          A check run called Evident appears on the pull request. It is marked successful when the
          risk is LOW and neutral otherwise. It is never marked as failed, so it can&apos;t block a
          merge, and you don&apos;t need to make it a required check.
        </p>

        <h2 className="mt-xl text-headline-md">4. The first comment</h2>
        <p className="mt-sm">
          Evident comments only when the change reaches code outside its diff, when there is
          something it couldn&apos;t follow, or when it found something specific to check. The
          comment lists the entry points the change reaches, with the file and line for each, and
          says how far Evident looked. Up to 5 short notes go on changed lines, in a review that
          only comments: it never approves or requests changes. On later commits the same comment is
          edited instead of a new one being posted. See{" "}
          <a href={DEMO_PR_URL} className={link} rel="noopener noreferrer" target="_blank">
            a real one on a demo pull request
          </a>
          .
        </p>

        <h2 className="mt-xl text-headline-md">Limits</h2>
        <ul className="mt-sm list-disc space-y-sm pl-xl">
          <li>
            Languages: JavaScript, TypeScript and Python, through the{" "}
            <Link href="/stacks/" className={link}>
              supported frameworks
            </Link>
            . Files in other languages are listed as not read.
          </li>
          <li>
            Size: at most 10,000 source files (tests and build output don&apos;t count) and 200 MB
            of files in the pull request&apos;s head commit.
          </li>
          <li>Time: at most 300 seconds of analysis, with 768 MB of memory.</li>
          <li>Volume: at most 60 commits an hour for each installation.</li>
        </ul>
        <p className="mt-sm">
          Over a limit, nothing is analysed and the check run says which limit was hit. Past the
          hourly volume, commits are skipped without a check run.
        </p>

        <h2 className="mt-xl text-headline-md">What happens to your code</h2>
        <p className="mt-sm">
          Each analysis fetches two commits into a temporary folder, reads them as text, and deletes
          the folder when it ends. Your code is never run and nothing from it goes to an LLM.{" "}
          <a
            href={`${REPO_URL}/blob/main/docs/TRUST.md`}
            className={link}
            rel="noopener noreferrer"
            target="_blank"
          >
            What Evident does and doesn&apos;t promise
          </a>{" "}
          is one page; the{" "}
          <Link href="/privacy/" className={link}>
            privacy page
          </Link>{" "}
          says what the service keeps.
        </p>

        <h2 className="mt-xl text-headline-md">Uninstall</h2>
        <p className="mt-sm">
          Remove it in GitHub under Settings → Applications → Evident Change Impact → Configure.
          Nothing is stored for an installation, so there is nothing left to delete.
        </p>
      </article>
    </Page>
  );
}
