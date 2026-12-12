import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { CompanyFrame } from "@/components/company/company-frame";
import { CompanyLoadError } from "@/components/company/company-load-error";
import { CompanySkeleton } from "@/components/company/company-skeleton";
import { RecordRecentView } from "@/components/company/record-recent-view";
import { DcfWorkspace } from "@/components/dcf/dcf-workspace";
import { NoteList } from "@/components/financials/figure-details";
import { Notice } from "@/components/ui/notice";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { getCompanyDcf, getSaved } from "@/lib/api/client";
import { load } from "@/lib/api/load";

type Props = PageProps<"/companies/[ticker]/dcf">;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { ticker } = await params;
  return { title: `${ticker.toUpperCase()} DCF` };
}

/** A discounted cash flow model that starts from the company's reports. */
export default function DcfPage({ params }: Props) {
  return (
    <Suspense
      fallback={
        <CompanySkeleton>
          <Skeleton className="h-32" />
          <Skeleton className="mt-4 h-[26rem]" />
        </CompanySkeleton>
      }
    >
      <DcfContent params={params} />
    </Suspense>
  );
}

async function DcfContent({ params }: Pick<Props, "params">) {
  const { ticker } = await params;
  const [result, saved] = await Promise.all([load(getCompanyDcf(ticker)), load(getSaved(ticker))]);
  if (result.kind === "not-found") notFound();
  if (result.kind === "error") return <CompanyLoadError ticker={ticker} message={result.message} />;

  // Starting over with an empty form would hide the user's work, and saving would replace it.
  if (saved.kind === "error") return <CompanyLoadError ticker={ticker} message={saved.message} />;

  const { data } = result;
  const { company, source, start } = data;
  return (
    <CompanyFrame company={company} source={source} activeModule="dcf">
      {start ? (
        <>
          <p className="mb-4 max-w-3xl text-[13px] leading-5 text-ink-muted">
            What the company is worth if these assumptions come true. They start from its reports
            and are not a forecast. Change them to match your own view, and select any of them to
            see where it comes from.
          </p>
          {/* A new key per report, so that the model starts over when new figures arrive. */}
          <DcfWorkspace
            key={`${company.ticker} ${start.valuation_date}`}
            data={data}
            start={start}
            saved={saved.kind === "found" ? saved.data : null}
          />
          {data.notes.length > 0 ? (
            <Panel title="About this data" className="mt-4">
              <NoteList notes={data.notes} />
            </Panel>
          ) : null}
        </>
      ) : (
        <Notice>{data.message}</Notice>
      )}
      <RecordRecentView ticker={company.ticker} name={company.name} isMock={source.is_mock} />
    </CompanyFrame>
  );
}
