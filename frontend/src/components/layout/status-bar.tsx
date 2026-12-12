"use client";

import { useSystemStatus } from "@/components/providers/system-status";
import { useNow } from "@/hooks/use-now";
import { cx } from "@/lib/cx";
import { formatCount, formatRelativeTime, formatUtcTimestamp } from "@/lib/format";

/** One-line system summary along the bottom edge (md and up). */
export function StatusBar() {
  const { status, error } = useSystemStatus();
  const now = useNow();
  const directory = status?.company_directory;
  const retrievedAt = directory?.source.retrieved_at ?? null;

  const api = error
    ? { label: "API unreachable", dot: "bg-down" }
    : status
      ? { label: "API connected", dot: "bg-up" }
      : { label: "Connecting to API", dot: "bg-ink-subtle" };

  return (
    <footer className="hidden h-7 shrink-0 items-center gap-5 border-t border-line bg-panel px-3 text-[11px] text-ink-subtle md:flex print:hidden">
      <span className="flex items-center gap-1.5" title={error ?? undefined}>
        <span aria-hidden className={cx("size-1.5 rounded-full", api.dot)} />
        {api.label}
      </span>
      {directory ? (
        <span>
          {directory.source.provider_name}: {formatCount(directory.ticker_count)} tickers
        </span>
      ) : null}
      {retrievedAt ? (
        <span title={formatUtcTimestamp(retrievedAt)}>
          Updated{" "}
          {now === null ? formatUtcTimestamp(retrievedAt) : formatRelativeTime(retrievedAt, now)}
        </span>
      ) : null}
      {status ? (
        <span className="ml-auto font-mono">
          API v{status.version} · {status.environment}
        </span>
      ) : null}
    </footer>
  );
}
