// Copies published benchmark results into public/data so /benchmarks works even if the API is down.
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  writeFileSync,
} from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const results = join(root, "..", "benchmark", "results");
const out = join(root, "public", "data", "benchmarks");
mkdirSync(out, { recursive: true });

for (const [from, to] of [
  ["baseline.json", "latest.json"],
  ["history.json", "history.json"],
]) {
  const src = join(results, from);
  if (!existsSync(src)) {
    console.error(`missing ${src}`);
    process.exit(1);
  }
  copyFileSync(src, join(out, to));
}
// The published accuracy: the newest held-out run (ADR-0009), named after its engine version.
const heldOut = join(root, "..", "benchmark", "held-out", "results");
const versions = existsSync(heldOut)
  ? readdirSync(heldOut)
      .filter((f) => /^\d+\.\d+\.\d+\.json$/.test(f))
      .map((f) => f.replace(/\.json$/, ""))
      .sort((a, b) => a.localeCompare(b, "en", { numeric: true }))
  : [];
const engine = versions.at(-1);
if (!engine) {
  console.error(`missing a held-out run in ${heldOut}`);
  process.exit(1);
}
const run = JSON.parse(readFileSync(join(heldOut, `${engine}.json`), "utf8"));
writeFileSync(join(out, "held-out.json"), JSON.stringify({ engine, ...run }));
// ELK's worker must load as a plain script; bundlers wrap it and break its message protocol.
copyFileSync(
  join(root, "node_modules", "elkjs", "lib", "elk-worker.min.js"),
  join(root, "public", "elk-worker.min.js"),
);
console.log(`synced benchmark results into ${out} and the ELK worker into public/`);
