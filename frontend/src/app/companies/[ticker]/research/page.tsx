import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { CompanyFrame } from "@/components/company/company-frame";
import { CompanyLoadError } from "@/components/company/company-load-error";
import { CompanySkeleton } from "@/components/company/company-skeleton";
import { RecordRecentView } from "@/components/company/record-recent-view";
import { ResearchWorkspace } from "@/components/research/research-workspace";
import { Skeleton } from "@/components/ui/skeleton";
import { getResearch } from "@/lib/api/client";
import { load } from "@/lib/api/load";

type Props = PageProps<"/companies/[ticker]/research">;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { ticker } = await params;
  return { title: `${ticker.toUpperCase()} research` };
}

/** Notable changes, and an assistant that cites a source for every claim. */
export default function ResearchPage({ params }: Props) {
  return (
    <Suspense
      fallback={
        <CompanySkeleton>
          <Skeleton className="h-48" />
          <Skeleton className="mt-4 h-40" />
        </CompanySkeleton>
      }
    >
      <ResearchContent params={params} />
    </Suspense>
  );
}

async function ResearchContent({ params }: Pick<Props, "params">) {
  const { ticker } = await params;
  const result = await load(getResearch(ticker));
  if (result.kind === "not-found") notFound();
  if (result.kind === "error") return <CompanyLoadError ticker={ticker} message={result.message} />;

  const { data } = result;
  const { company, source } = data;
  return (
    <CompanyFrame company={company} source={source} activeModule="research">
      <ResearchWorkspace key={company.ticker} data={data} />
      <RecordRecentView ticker={company.ticker} name={company.name} isMock={source.is_mock} />
    </CompanyFrame>
  );
}
