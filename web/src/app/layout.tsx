import type { Metadata, Viewport } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans, IBM_Plex_Sans_Condensed } from "next/font/google";
import Script from "next/script";
import { Analytics } from "@vercel/analytics/next";
import "./globals.css";
import { OG_IMAGE, SITE_URL } from "@/lib/site";

const sans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-sans",
  display: "swap",
});
const condensed = IBM_Plex_Sans_Condensed({
  subsets: ["latin"],
  weight: ["500", "600"],
  variable: "--font-plex-condensed",
  display: "swap",
});
const mono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  openGraph: { type: "website", siteName: "Evident", url: "/", images: [OG_IMAGE] },
  twitter: { card: "summary_large_image", images: [OG_IMAGE.url] },
  title: { default: "Evident: the AI trust layer for software changes", template: "%s · Evident" },
  description:
    "The Evident GitHub App shows what a pull request reaches beyond its diff, with a file and line for every claim, and says what it couldn't verify. Free while in beta, for JavaScript, TypeScript and Python.",
};

export const viewport: Viewport = {
  themeColor: "#0F1115",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      data-theme="dark"
      className={`${sans.variable} ${condensed.variable} ${mono.variable}`}
      suppressHydrationWarning
    >
      <body className="min-h-dvh">
        {/* Read the saved theme before paint so there's no flash; dark is the default. */}
        <Script id="evident-theme" src="/theme.js" strategy="beforeInteractive" />
        {children}
        {/* Only on the hosted site: the bundle `evident open` serves locally must send nothing. */}
        {process.env.VERCEL === "1" && <Analytics />}
      </body>
    </html>
  );
}
