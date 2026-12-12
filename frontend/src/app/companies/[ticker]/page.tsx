import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { CompanyFrame } from "@/components/company/company-frame";
import { CompanyLoadError } from "@/components/company/company-load-error";
import { CompanyOverview } from "@/components/company/company-overview";
import { CompanySkeleton } from "@/components/company/company-skeleton";
import { RecordRecentView } from "@/components/company/record-recent-view";
import { Skeleton } from "@/components/ui/skeleton";
import { getCompany } from "@/lib/api/client";
import { load } from "@/lib/api/load";

type Props = PageProps<"/companies/[ticker]">;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { ticker } = await params;
  return { title: ticker.toUpperCase() };
}

/**
 * A company's workspace: the Overview module. The page frame is sent at once; the company itself
 * loads from the API inside the Suspense boundary and streams in when ready.
 */
export default function CompanyPage({ params }: Props) {
  return (
    <Suspense
      fallback={
        <CompanySkeleton>
          <div className="grid gap-4 lg:grid-cols-3">
            <Skeleton className="h-44 lg:col-span-2" />
            <Skeleton className="h-44" />
          </div>
        </CompanySkeleton>
      }
    >
      <CompanyContent params={params} />
    </Suspense>
  );
}

async function CompanyContent({ params }: Pick<Props, "params">) {
  const { ticker } = await params;
  const result = await load(getCompany(ticker));

  if (result.kind === "not-found") notFound();
  if (result.kind === "error") return <CompanyLoadError ticker={ticker} message={result.message} />;

  const { company, source } = result.data;
  return (
    <CompanyFrame company={company} source={source} activeModule="overview">
      <CompanyOverview company={company} source={source} />
      <RecordRecentView ticker={company.ticker} name={company.name} isMock={source.is_mock} />
    </CompanyFrame>
  );
}
