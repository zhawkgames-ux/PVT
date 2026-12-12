import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { CompanyFrame } from "@/components/company/company-frame";
import { CompanyLoadError } from "@/components/company/company-load-error";
import { CompanySkeleton } from "@/components/company/company-skeleton";
import { RecordRecentView } from "@/components/company/record-recent-view";
import { ChartGrid } from "@/components/financials/chart-grid";
import { DataNotes } from "@/components/financials/data-notes";
import { FinancialsWorkspace } from "@/components/financials/financials-workspace";
import { ViewControls } from "@/components/financials/view-controls";
import { Notice } from "@/components/ui/notice";
import { Skeleton } from "@/components/ui/skeleton";
import { getFinancials } from "@/lib/api/client";
import { load } from "@/lib/api/load";
import { parseView, viewHref } from "@/lib/financials";

type Props = PageProps<"/companies/[ticker]/financials">;

const ALL_PERIODS = 80; // the most the API returns, about 20 years of quarters

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { ticker } = await params;
  return { title: `${ticker.toUpperCase()} financials` };
}

/** Historical figures of one company, each traceable to the filing it came from. */
export default function FinancialsPage({ params, searchParams }: Props) {
  return (
    <Suspense
      fallback={
        <CompanySkeleton>
          <Skeleton className="h-8 w-40" />
          <Skeleton className="mt-4 h-[34rem]" />
        </CompanySkeleton>
      }
    >
      <FinancialsContent params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function FinancialsContent({ params, searchParams }: Props) {
  const { ticker } = await params;
  const view = parseView(await searchParams);
  const result = await load(
    getFinancials(ticker, {
      frequency: view.frequency,
      periods: view.all ? ALL_PERIODS : undefined,
    }),
  );

  if (result.kind === "not-found") notFound();
  if (result.kind === "error") return <CompanyLoadError ticker={ticker} message={result.message} />;

  const { data } = result;
  const { company, source } = data;
  const path = `/companies/${encodeURIComponent(company.ticker)}/financials`;
  return (
    <CompanyFrame company={company} source={source} activeModule="financials">
      {data.status === "available" ? (
        <>
          {/* For example: the figures end years ago. Too important for the notes at the bottom. */}
          {data.notes
            .filter((note) => note.level === "caution")
            .map((note) => (
              <Notice key={note.text} tone="caution" className="mb-4">
                {note.text}
              </Notice>
            ))}
          <ViewControls
            path={path}
            view={view}
            shownPeriods={data.periods.length}
            totalPeriods={data.total_periods}
          />
          <ChartGrid data={data} />
          {/* A new key per view, so that the selection starts over with the new periods. */}
          <FinancialsWorkspace key={viewHref(path, view)} data={data} />
          <DataNotes data={data} />
        </>
      ) : (
        <Notice>
          <p>{data.message}</p>
          {view.frequency === "quarterly" && data.status === "no_reports" ? (
            <Link href={path} className="mt-1 inline-block text-accent hover:underline">
              See the annual figures
            </Link>
          ) : null}
        </Notice>
      )}
      <RecordRecentView ticker={company.ticker} name={company.name} isMock={source.is_mock} />
    </CompanyFrame>
  );
}
