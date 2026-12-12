import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { CompanyFrame } from "@/components/company/company-frame";
import { CompanyLoadError } from "@/components/company/company-load-error";
import { CompanySkeleton } from "@/components/company/company-skeleton";
import { RecordRecentView } from "@/components/company/record-recent-view";
import { Skeleton } from "@/components/ui/skeleton";
import { ValuationWorkspace } from "@/components/valuation/valuation-workspace";
import { getSaved, getValuation } from "@/lib/api/client";
import { load } from "@/lib/api/load";

type Props = PageProps<"/companies/[ticker]/valuation">;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { ticker } = await params;
  return { title: `${ticker.toUpperCase()} valuation` };
}

/** DCF, scenarios and peer multiples on one page, made for printing as well. */
export default function ValuationPage({ params }: Props) {
  return (
    <Suspense
      fallback={
        <CompanySkeleton>
          <Skeleton className="h-28" />
          <Skeleton className="mt-4 h-72" />
        </CompanySkeleton>
      }
    >
      <ValuationContent params={params} />
    </Suspense>
  );
}

async function ValuationContent({ params }: Pick<Props, "params">) {
  const { ticker } = await params;
  const [result, saved] = await Promise.all([load(getValuation(ticker)), load(getSaved(ticker))]);
  if (result.kind === "not-found" || saved.kind === "not-found") notFound();
  if (result.kind === "error") return <CompanyLoadError ticker={ticker} message={result.message} />;
  if (saved.kind === "error") return <CompanyLoadError ticker={ticker} message={saved.message} />;

  const { data } = result;
  const { company, source } = data;
  return (
    <CompanyFrame company={company} source={source} activeModule="valuation">
      <p className="mb-4 max-w-3xl text-[13px] leading-5 text-ink-muted print:hidden">
        What {company.ticker} could be worth, seen from different sides. It uses what you saved on
        the DCF and Comps pages. Changes there only count here once you have saved them.
      </p>
      {/* A new key when something was saved or the price moved, so that old results can't stay. */}
      <ValuationWorkspace
        key={`${company.ticker} ${JSON.stringify(data.saved_at)} ${data.price.value}`}
        data={data}
        saved={saved.data}
      />
      <RecordRecentView ticker={company.ticker} name={company.name} isMock={source.is_mock} />
    </CompanyFrame>
  );
}
