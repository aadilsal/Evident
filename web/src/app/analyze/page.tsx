import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Suspense } from "react";
import { AnalyzeProgress } from "@/components/AnalyzeProgress";

export const metadata: Metadata = pageMeta(
  "/analyze/",
  "Analysing",
  "Evident is analysing a public GitHub repository: it reads the code as text with tree-sitter, never runs it, and opens the architecture map when it's done.",
);

export default function AnalyzePage() {
  return (
    <Suspense fallback={null}>
      <AnalyzeProgress />
    </Suspense>
  );
}
