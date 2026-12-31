import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Page } from "@/components/SiteChrome";

export const metadata: Metadata = pageMeta(
  "/terms/",
  "Terms",
  "The terms for Evident Change Impact, a free public beta: provided as is, never a merge gate, for repositories you may share. The software is MIT-licensed.",
);

export default function TermsPage() {
  return (
    <Page>
      <article className="max-w-[48rem] pt-2xl text-body-md">
        <h1 className="text-headline-lg">Terms</h1>
        <p className="mt-sm text-on-surface-muted">Last updated 2026-12-31.</p>
        <ul className="mt-xl list-disc space-y-md pl-xl">
          <li>
            Evident is a free demo service provided as is, without warranty. Maps can be incomplete
            or wrong; the evidence links exist so you can check.
          </li>
          <li>
            Submit only public repositories you are allowed to share. Don&apos;t use the service to
            attack it or anyone else, or to get around its rate limits.
          </li>
          <li>
            The GitHub App is a free public beta, provided as is, without warranty. Its findings say
            what a change reaches and what it couldn&apos;t follow, not that a change is safe. Its
            check run is never a failure, so it can&apos;t block a merge. Install it only on
            repositories you&apos;re allowed to grant access to.
          </li>
          <li>
            Analyses may be cached and shown again for the same commit. We may remove maps or block
            abuse at any time.
          </li>
          <li>
            The Evident software is open source under the MIT licence. Analysed repositories keep
            their own licences.
          </li>
        </ul>
      </article>
    </Page>
  );
}
