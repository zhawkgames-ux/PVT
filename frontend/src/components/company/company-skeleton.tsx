import type { ReactNode } from "react";

import { Skeleton } from "@/components/ui/skeleton";

/** Shown while a company page loads: its header, and placeholders for the page's own content. */
export function CompanySkeleton({ children }: { children: ReactNode }) {
  return (
    <div aria-busy="true">
      <span className="sr-only">Loading company…</span>
      <div className="border-b border-line bg-panel px-4 pt-4">
        <Skeleton className="h-8 w-28" />
        <Skeleton className="mt-2 h-4 w-64 max-w-full" />
        <div className="mt-5 flex gap-6 pb-3">
          {[0, 1, 2, 3, 4, 5].map((key) => (
            <Skeleton key={key} className="h-3.5 w-14" />
          ))}
        </div>
      </div>
      <div className="p-4">{children}</div>
    </div>
  );
}
