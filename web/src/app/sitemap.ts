import { execFileSync } from "node:child_process";
import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/site";

export const dynamic = "force-static";

// Each page and the files whose change changes what it shows.
const PAGES: Record<string, string[]> = {
  "/": ["src/app/page.tsx", "src/components/PrComment.tsx"],
  "/analyses/ten-prs-that-needed-fixing/": ["src/app/analyses/ten-prs-that-needed-fixing/page.tsx"],
  "/install/": ["src/app/install/page.tsx"],
  "/architecture-map/": ["src/app/architecture-map/page.tsx", "public/data"],
  "/gallery/": ["src/app/gallery/page.tsx", "public/data"],
  "/benchmarks/": ["src/app/benchmarks/page.tsx", "public/data"],
  "/stacks/": ["src/app/stacks/page.tsx", "src/data/stacks.json"],
  "/privacy/": ["src/app/privacy/page.tsx"],
  "/terms/": ["src/app/terms/page.tsx"],
};

// The last commit that touched any of the files; the build time when git can't say (a shallow clone).
function lastModified(files: string[]): Date {
  try {
    const out = execFileSync("git", ["log", "-1", "--format=%cI", "--", ...files], {
      encoding: "utf8",
    }).trim();
    if (out) return new Date(out);
  } catch {}
  return new Date();
}

export default function sitemap(): MetadataRoute.Sitemap {
  return Object.entries(PAGES).map(([path, files]) => ({
    url: `${SITE_URL}${path}`,
    lastModified: lastModified(files),
  }));
}
