# 0014. Host the static site on Cloudflare Pages

- **Status:** Accepted, not yet carried out. Supersedes the "Vercel" part of [ADR-0008](0008-static-web-on-vercel-api-on-one-server.md); the static export and the single API server stay as ADR-0008 describes.
- **Date:** 2026-12-09

## Context

The site is a Next.js static export on Vercel's Hobby plan. Hobby is for non-commercial use only, and Evident is about to charge its first customers for PR analysis ([ADR-0010](0010-pr-impact-analysis-next.md)). The options were Vercel Pro (a monthly fee per member) or a free static host whose terms allow commercial use. The site needs no server: it's HTML, JS and JSON, so any static host with a CDN, HTTPS and custom headers works.

## Decision

Move the site to **Cloudflare Pages** before the first invoice:

- Build: `npm ci && npm run build` in `web/`, output `web/out/`.
- Security headers (CSP, `nosniff`, referrer and permissions policies) move from `web/vercel.json` to a `web/public/_headers` file with the same values.
- `trailingSlash: true` stays in the Next.js config, so URLs don't change.
- Analytics: `@vercel/analytics` is removed; Cloudflare Web Analytics replaces it (cookie-less, so the privacy policy's promise holds).
- DNS for `www` and the apex points at Pages; `api.` keeps pointing at the AWS server.

## Consequences

- Hosting stays free, and the terms allow commercial use.
- The site's build no longer depends on Vercel. Preview deployments per branch still exist on Pages.
- The CSP, the privacy policy's analytics paragraph and the deployment runbook change in the same PR as the move.
- One more dashboard to own (Cloudflare), with its own account security.

## Alternatives considered

- **Vercel Pro:** simplest move, but a monthly fee per member before any revenue.
- **Serve the site from the API server:** couples the site's uptime to the analysis server, which ADR-0008 deliberately avoided.
