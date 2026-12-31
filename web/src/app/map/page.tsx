import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Suspense } from "react";
import { MapApp } from "@/components/map/MapApp";

export const metadata: Metadata = pageMeta(
  "/map/",
  "Map",
  "An interactive architecture map of a repository: trace a request through its routes and middleware, or find what a model or service reaches, each with its line.",
);

export default function MapPage() {
  return (
    <Suspense fallback={<p className="p-xl text-on-surface-muted">Loading…</p>}>
      <MapApp />
    </Suspense>
  );
}
