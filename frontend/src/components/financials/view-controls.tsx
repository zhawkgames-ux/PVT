"use client";

import { LoaderCircle } from "lucide-react";
import Link, { useLinkStatus } from "next/link";
import type { ReactNode } from "react";

import { cx } from "@/lib/cx";
import { type FinancialsView, viewHref } from "@/lib/financials";

/** Years or quarters, and recent or all periods. Both are links, so a view can be shared. */
export function ViewControls({
  path,
  view,
  shownPeriods,
  totalPeriods,
}: {
  path: string;
  view: FinancialsView;
  shownPeriods: number;
  totalPeriods: number;
}) {
  const unit = view.frequency === "annual" ? "years" : "quarters";
  const canShowAll = totalPeriods > shownPeriods;
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <nav
        aria-label="Reporting period"
        className="inline-flex rounded-md border border-line-strong bg-panel-raised p-0.5"
      >
        <Choice href={viewHref(path, { frequency: "annual", all: false })} isActive={view.frequency === "annual"}>
          Annual
        </Choice>
        <Choice
          href={viewHref(path, { frequency: "quarterly", all: false })}
          isActive={view.frequency === "quarterly"}
        >
          Quarterly
        </Choice>
      </nav>
      {canShowAll || view.all ? (
        <Link
          href={viewHref(path, { ...view, all: canShowAll })}
          scroll={false}
          className="inline-flex items-center gap-1.5 text-[13px] text-accent hover:underline"
        >
          {canShowAll ? `Show all ${totalPeriods} ${unit}` : `Show recent ${unit} only`}
          <Pending />
        </Link>
      ) : null}
    </div>
  );
}

function Choice({
  href,
  isActive,
  children,
}: {
  href: string;
  isActive: boolean;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      scroll={false}
      aria-current={isActive ? "page" : undefined}
      className={cx(
        "inline-flex items-center gap-1.5 rounded px-3 py-1 text-[13px] font-medium",
        isActive ? "bg-line-strong text-ink" : "text-ink-muted hover:text-ink",
      )}
    >
      {children}
      <Pending />
    </Link>
  );
}

/** A small spinner inside a link, while the page behind it loads. */
function Pending() {
  const { pending } = useLinkStatus();
  return pending ? (
    <LoaderCircle aria-label="Loading" className="size-3 motion-safe:animate-spin" />
  ) : null;
}
