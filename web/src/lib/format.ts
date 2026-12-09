import type { Coverage } from "./schema";

/** "1 model", "2 models". */
export function plural(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? "" : "s"}`;
}

export interface CoverageRow {
  key: "files" | "dependencies" | "routes" | "symbols" | "calls";
  label: string;
  discovered: number;
  resolved: number;
  /** Rounded down, as in the engine, so 100% means nothing is unresolved; null when 0/0. */
  percent: number | null;
  /** Top reasons for what's unresolved, most frequent first: "3 dynamic-import". */
  reasons: string[];
  gaps: string[];
}

const COVERAGE_LABELS = {
  files: "Files",
  dependencies: "Imports",
  routes: "Routes",
  symbols: "Symbols",
  calls: "Calls",
} as const;

/** Analysis coverage rows for the UI. Never call these numbers accuracy (ADR-0011). */
export function coverageRows(coverage: Coverage | undefined): CoverageRow[] {
  if (!coverage) return [];
  const keys = (["files", "dependencies", "routes", "symbols", "calls"] as const).filter(
    (k) => coverage[k],
  );
  return keys.map((key) => {
    const c = coverage[key]!;
    const reasons = Object.entries(c.byReason)
      .sort(([ra, a], [rb, b]) => b - a || ra.localeCompare(rb))
      .slice(0, 3)
      .map(([reason, n]) => `${n} ${reason}`);
    return {
      key,
      label: COVERAGE_LABELS[key],
      discovered: c.discovered,
      resolved: c.resolved,
      percent: c.discovered ? Math.floor((100 * c.resolved) / c.discovered) : null,
      reasons,
      gaps: (c.gaps ?? []).map((g) => `${g.reason}: ${g.subject}`),
    };
  });
}
