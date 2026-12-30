import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/site";

export const dynamic = "force-static";

export default function robots(): MetadataRoute.Robots {
  // Map, report and analyze pages are views of one repo, built from the URL's query string.
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/map/", "/report/", "/analyze/"] },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
