import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ImageResponse } from "next/og";
import { parse } from "yaml";

export const dynamic = "force-static";
const SIZE = { width: 1200, height: 630 };

// An image can't read CSS variables, so take the same values tokens.css is built from.
function colors(): Record<string, string> {
  const md = readFileSync(join(process.cwd(), "..", "DESIGN.md"), "utf8").replace(/\r\n/g, "\n");
  const front = md.match(/^---\n([\s\S]*?)\n---/);
  if (!front) throw new Error("DESIGN.md has no front matter");
  return (parse(front[1]) as { colors: Record<string, string> }).colors;
}

export function GET() {
  const c = colors();
  return new ImageResponse(
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        padding: 72,
        background: c.surface,
        color: c["on-surface"],
        fontFamily: "sans-serif",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
        <div style={{ width: 28, height: 28, borderRadius: 14, background: c.primary }} />
        <div style={{ fontSize: 40, fontWeight: 600 }}>Evident Change Impact</div>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 28 }}>
        <div style={{ fontSize: 68, fontWeight: 600, lineHeight: 1.08, maxWidth: 1000 }}>
          See what a pull request reaches before you approve it.
        </div>
        <div style={{ fontSize: 32, color: c["on-surface-muted"], maxWidth: 1000 }}>
          A file and line for every claim, and what it couldn&apos;t verify.
        </div>
      </div>
      <div style={{ display: "flex", gap: 16 }}>
        {["layer-route", "layer-handler", "layer-middleware", "layer-model", "layer-service"].map(
          (k) => (
            <div key={k} style={{ width: 120, height: 8, borderRadius: 4, background: c[k] }} />
          ),
        )}
      </div>
    </div>,
    SIZE,
  );
}
