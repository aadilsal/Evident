import type { Metadata } from "next";

// The product's name in titles and listings; "Evident" alone is fine in body text (D-019).
export const SITE_NAME = "Evident Change Impact";
export const TAGLINE = "See what a pull request reaches before you approve it.";
// The default page title, trimmed to about 60 characters for search results.
export const TITLE = "Evident Change Impact: what a PR reaches before you approve";

// The hosted site's address, for canonical links, the sitemap and social previews.
export const SITE_URL = "https://www.evident-pk.company";

export const OG_IMAGE = {
  url: "/og.png",
  width: 1200,
  height: 630,
  alt: "Evident Change Impact: see what a pull request reaches before you approve it",
};

// The home page's description, also the default for any page without its own.
export const DESCRIPTION =
  "Free GitHub App that shows a pull request's blast radius: the routes, commands and stored data it reaches, with a file and line, and what it couldn't verify.";

// A public demo repository with the App installed, and a pull request it commented on.
export const DEMO_PR_URL = "https://github.com/aadilsal/evident-demo/pull/1";

// Where a visitor installs the GitHub App (choose repositories on GitHub's own page).
export const INSTALL_URL = "https://github.com/apps/evident-change-impact/installations/new";

// A page's title, description and canonical link; Open Graph is restated because a page's
// openGraph replaces the layout's instead of merging with it.
export function pageMeta(path: string, title: string | undefined, description: string): Metadata {
  return {
    ...(title ? { title } : {}),
    description,
    alternates: { canonical: path },
    openGraph: {
      type: "website",
      siteName: SITE_NAME,
      url: path,
      title: title ? `${title} · ${SITE_NAME}` : TITLE,
      description,
      images: [OG_IMAGE],
    },
  };
}
