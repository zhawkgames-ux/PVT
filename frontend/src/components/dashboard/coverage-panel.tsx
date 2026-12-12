"use client";

import { useSystemStatus } from "@/components/providers/system-status";
import { Notice } from "@/components/ui/notice";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { SourceBadge } from "@/components/ui/source-badge";
import { Stat } from "@/components/ui/stat";
import { useNow } from "@/hooks/use-now";
import type { CompanyDirectoryStatus, ExchangeCount } from "@/lib/api/types";
import {
  formatCount,
  formatPercent,
  formatRelativeTime,
  formatUtcTimestamp,
  MISSING,
} from "@/lib/format";

/** Size and freshness of the company directory that search runs against. */
export function CoveragePanel() {
  const { status, error } = useSystemStatus();
  const directory = status?.company_directory ?? null;

  return (
    <Panel
      title="Company directory"
      actions={directory ? <SourceBadge source={directory.source} /> : null}
    >
      {directory !== null ? (
        <DirectorySummary directory={directory} />
      ) : error !== null ? (
        <Notice tone="error">{error}</Notice>
      ) : (
        <CoverageSkeleton />
      )}
    </Panel>
  );
}

function DirectorySummary({ directory }: { directory: CompanyDirectoryStatus }) {
  const now = useNow();
  const { source } = directory;
  const retrievedAt = source.retrieved_at;

  return (
    <div className="space-y-5">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <Stat
          label="Companies"
          value={formatCount(directory.company_count)}
          note={source.is_mock ? "fictional" : "SEC registrants"}
        />
        <Stat
          label="Tickers"
          value={formatCount(directory.ticker_count)}
          note="incl. share classes"
        />
        <Stat
          label="Updated"
          value={
            retrievedAt === null
              ? MISSING
              : now === null
                ? formatUtcTimestamp(retrievedAt)
                : formatRelativeTime(retrievedAt, now)
          }
          note={
            retrievedAt !== null
              ? formatUtcTimestamp(retrievedAt)
              : source.is_mock
                ? "fictional data"
                : "not downloaded yet"
          }
        />
        <Stat
          label="Refresh"
          value={directory.auto_refresh_enabled ? `Every ${directory.max_age_hours} h` : "Off"}
          note={directory.auto_refresh_enabled ? "automatic" : "SEC access not configured"}
        />
      </dl>
      <ExchangeBars rows={directory.exchanges} total={directory.ticker_count} />
    </div>
  );
}

/**
 * Tickers per exchange as ranked bars: largest first, one hue, the count printed on every row
 * (so no value depends on hovering), and the share of the directory in the tooltip.
 */
function ExchangeBars({ rows, total }: { rows: ExchangeCount[]; total: number }) {
  const sorted = [...rows].sort((a, b) => b.tickers - a.tickers);
  const max = sorted[0]?.tickers ?? 0;
  if (sorted.length < 2 || max === 0) return null; // a single bar says nothing the stats don't

  return (
    <figure>
      <figcaption className="mb-2 text-[11px] text-ink-subtle">Tickers by exchange</figcaption>
      <ul className="space-y-1">
        {sorted.map((row) => {
          const share = total > 0 ? row.tickers / total : null;
          return (
            <li
              key={row.exchange}
              title={`${row.exchange}: ${formatCount(row.tickers)} tickers, ${formatPercent(share)} of the directory`}
              className="grid grid-cols-[minmax(0,7rem)_minmax(0,1fr)_3.5rem] items-center gap-3 rounded-sm text-[12px] hover:bg-panel-raised"
            >
              <span className="truncate text-ink-muted">{row.exchange}</span>
              <span aria-hidden className="h-2.5">
                <span
                  className="block h-full rounded-r bg-accent"
                  style={{ width: `max(2px, ${(row.tickers / max) * 100}%)` }}
                />
              </span>
              <span className="text-right tabular-nums text-ink">
                {formatCount(row.tickers)}
                <span className="sr-only"> tickers, {formatPercent(share)} of the directory</span>
              </span>
            </li>
          );
        })}
      </ul>
    </figure>
  );
}

function CoverageSkeleton() {
  return (
    <div className="space-y-5" aria-busy="true">
      <span className="sr-only">Loading the company directory status…</span>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {[0, 1, 2, 3].map((key) => (
          <div key={key} className="space-y-1.5">
            <Skeleton className="h-3 w-16" />
            <Skeleton className="h-6 w-20" />
          </div>
        ))}
      </div>
      <div className="space-y-2">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-2.5" />
        ))}
      </div>
    </div>
  );
}
