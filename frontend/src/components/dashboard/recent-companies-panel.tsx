"use client";

import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Kbd } from "@/components/ui/kbd";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { useIsClient } from "@/hooks/use-is-client";
import { useNow } from "@/hooks/use-now";
import { clearRecentCompanies, useRecentCompanies } from "@/hooks/use-recent-companies";
import { formatRelativeTime, formatUtcTimestamp } from "@/lib/format";
import { companyHref } from "@/lib/modules";

/** Companies opened recently in this browser (stored locally, never sent anywhere). */
export function RecentCompaniesPanel() {
  const isClient = useIsClient();
  const recents = useRecentCompanies();
  const now = useNow();

  return (
    <Panel
      title="Recently viewed"
      flush
      actions={
        recents.length > 0 ? (
          <button
            type="button"
            onClick={clearRecentCompanies}
            aria-label="Clear recently viewed companies"
            className="text-[11px] text-ink-subtle hover:text-ink"
          >
            Clear
          </button>
        ) : null
      }
    >
      {!isClient ? (
        <div className="space-y-2 p-3">
          <Skeleton className="h-4" />
          <Skeleton className="h-4" />
        </div>
      ) : recents.length === 0 ? (
        <p className="p-3 text-[13px] text-ink-muted">
          Companies you open will appear here. Press <Kbd>/</Kbd> to search by ticker or name.
        </p>
      ) : (
        <table className="w-full table-fixed text-[13px]">
          <colgroup>
            <col className="w-20" />
            <col />
            <col className="w-28" />
          </colgroup>
          <thead className="sr-only">
            <tr>
              <th scope="col">Ticker</th>
              <th scope="col">Company</th>
              <th scope="col">Viewed</th>
            </tr>
          </thead>
          <tbody>
            {recents.map((company) => (
              <tr key={company.ticker} className="border-b border-line last:border-0 hover:bg-panel-raised">
                <td className="py-1.5 pl-3 pr-2">
                  <Link
                    href={companyHref(company.ticker)}
                    className="font-mono font-medium text-accent hover:underline"
                  >
                    {company.ticker}
                  </Link>
                </td>
                <td className="py-1.5 pr-2">
                  <span className="flex min-w-0 items-center gap-2">
                    <span className="truncate text-ink-muted">{company.name}</span>
                    {company.isMock ? <Badge tone="caution">Mock</Badge> : null}
                  </span>
                </td>
                <td
                  className="whitespace-nowrap py-1.5 pr-3 text-right text-[11px] text-ink-subtle"
                  title={formatUtcTimestamp(company.viewedAt)}
                >
                  {now === null
                    ? formatUtcTimestamp(company.viewedAt)
                    : formatRelativeTime(company.viewedAt, now)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
