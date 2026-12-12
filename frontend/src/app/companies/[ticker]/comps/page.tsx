import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { CompanyFrame } from "@/components/company/company-frame";
import { CompanyLoadError } from "@/components/company/company-load-error";
import { CompanySkeleton } from "@/components/company/company-skeleton";
import { RecordRecentView } from "@/components/company/record-recent-view";
import { CompsWorkspace } from "@/components/comps/comps-workspace";
import { Notice } from "@/components/ui/notice";
import { Skeleton } from "@/components/ui/skeleton";
import { compareCompanies, getPeers, getSaved } from "@/lib/api/client";
import { load } from "@/lib/api/load";
import { parsePeers } from "@/lib/comps";

type Props = PageProps<"/companies/[ticker]/comps">;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { ticker } = await params;
  return { title: `${ticker.toUpperCase()} comps` };
}

/** The company next to similar ones: what the market pays for them, applied to this one. */
export default function CompsPage({ params, searchParams }: Props) {
  return (
    <Suspense
      fallback={
        <CompanySkeleton>
          <Skeleton className="h-80" />
          <Skeleton className="mt-4 h-60" />
        </CompanySkeleton>
      }
    >
      <CompsContent params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function CompsContent({ params, searchParams }: Props) {
  const { ticker } = await params;
  const chosen = parsePeers((await searchParams).peers);
  const saved = await load(getSaved(ticker));
  if (saved.kind === "not-found") notFound();
  // Starting over with an empty form would hide the user's work, and saving would replace it.
  if (saved.kind === "error") return <CompanyLoadError ticker={ticker} message={saved.message} />;

  const { comps } = saved.data;
  const peers = chosen ?? comps?.peers ?? (await suggestedPeers(ticker));
  const entries = { peers, prices: comps?.prices ?? {}, debts: comps?.debts ?? {} };
  const result = await load(compareCompanies(ticker, entries));
  if (result.kind === "not-found") notFound();
  if (result.kind === "error") return <CompanyLoadError ticker={ticker} message={result.message} />;

  const { data } = result;
  const { company, source, problem, period } = data.target;
  if (company === null || source === null) notFound();
  return (
    <CompanyFrame company={company} source={source} activeModule="comps">
      <p className="mb-4 max-w-3xl text-[13px] leading-5 text-ink-muted">
        What the market pays for similar companies, and what {company.ticker} would be worth at the
        same multiples. The choice of peers decides the result, so pick companies with a similar
        business, growth and margin.
      </p>
      {period === null ? <Notice className="mb-4">{problem}</Notice> : null}
      <CompsWorkspace
        key={company.ticker}
        data={data}
        entries={entries}
        saved={saved.data}
        isMock={source.is_mock}
      />
      <RecordRecentView ticker={company.ticker} name={company.name} isMock={source.is_mock} />
    </CompanyFrame>
  );
}

/** Suggestions are a convenience. Without them the page starts with an empty list. */
async function suggestedPeers(ticker: string): Promise<string[]> {
  const result = await load(getPeers(ticker));
  return result.kind === "found" ? result.data.peers.map((peer) => peer.ticker) : [];
}
