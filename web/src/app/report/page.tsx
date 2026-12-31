import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Suspense } from "react";
import { ReportView } from "@/components/ReportView";

export const metadata: Metadata = pageMeta(
  "/report/",
  "Architecture report",
  "A printable architecture report for a repository: its routes, models, services and external calls, with the file and line behind each one, pinned to a commit.",
);

export default function ReportPage() {
  return (
    <Suspense fallback={null}>
      <ReportView />
    </Suspense>
  );
}
