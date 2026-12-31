import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import Link from "next/link";
import { Page } from "@/components/SiteChrome";
import { Mono, shortSha } from "@/components/ui";
import { gallery } from "@/lib/data";
import { plural } from "@/lib/format";

export const metadata: Metadata = pageMeta(
  "/gallery/",
  "Gallery",
  "Architecture maps of real open-source repositories made by Evident: routes, models and services with the file and line behind each one, pinned to a commit.",
);

export default function GalleryPage() {
  const repos = gallery();
  return (
    <Page>
      <h1 className="pt-2xl text-headline-lg">Gallery</h1>
      <p className="mt-sm max-w-[42rem] text-body-lg text-on-surface-muted">
        Pre-analysed maps, served as static files so they open instantly. Each is pinned to a commit
        and every snippet links to that commit on GitHub.
      </p>
      <ul className="mt-xl divide-y divide-outline border-y border-outline">
        {repos.map((g) => (
          <li key={g.slug}>
            <Link
              href={`/map/?gallery=${g.slug}`}
              className="grid gap-xs py-lg hover:bg-surface-raised sm:grid-cols-[1fr_auto] sm:items-baseline sm:gap-x-xl"
            >
              <span>
                <Mono className="text-code-md">{g.repo}</Mono>{" "}
                <Mono className="text-code-sm text-on-surface-muted">@ {shortSha(g.sha)}</Mono>
                <span className="mt-xs block text-body-sm text-on-surface-muted">{g.blurb}</span>
              </span>
              <Mono className="text-code-sm tabular text-on-surface-muted">
                {plural(g.routes, "route")} · {plural(g.models, "model")} ·{" "}
                {plural(g.findings, "finding")}
              </Mono>
            </Link>
            {g.license && (
              <p className="-mt-sm pb-lg text-body-sm text-on-surface-muted">
                Open source by {g.repo.split("/")[0]}, {g.license} licence:{" "}
                <a
                  href={`https://github.com/${g.repo}`}
                  className="underline underline-offset-2 hover:text-on-surface"
                >
                  github.com/{g.repo}
                </a>
              </p>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-lg text-body-sm text-on-surface-muted">
        Every repo here is also in the benchmark. Repos marked open source belong to their authors
        and are shown at a pinned commit under their own licence; the rest are public projects by
        Evident&apos;s author. Evident only reads their code as text.
      </p>
    </Page>
  );
}
