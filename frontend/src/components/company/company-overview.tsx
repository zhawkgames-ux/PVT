import { ArrowRight, ExternalLink } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { CompanyIndustry } from "@/components/company/company-industry";
import { Field } from "@/components/company/field";
import { SourceLine } from "@/components/company/source-line";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import type { CompanyDetail, DataSource } from "@/lib/api/types";
import { COMPANY_MODULES, companyHref } from "@/lib/modules";

const FINANCIALS = COMPANY_MODULES.find((module) => module.id === "financials");

/** Overview module: the company's identity, listing and industry, and the way to its figures. */
export function CompanyOverview({ company, source }: { company: CompanyDetail; source: DataSource }) {
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Panel title="Profile" className="lg:col-span-2">
        <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
          <Field label="Company name" value={company.name} />
          <Field label="Ticker" value={company.ticker} mono />
          <Field
            label="Exchange"
            value={company.exchange}
            hint={
              company.exchange
                ? undefined
                : source.is_mock
                  ? "Mock companies have no listing"
                  : "No exchange listed in the SEC directory"
            }
          />
          <Field
            label="SEC CIK"
            value={company.cik}
            mono
            hint={
              company.cik ? "Central Index Key, the SEC's company ID" : "Mock companies have no CIK"
            }
          />
        </dl>
        <SourceLine source={source} />
      </Panel>

      <Panel title="SEC filings">
        {company.edgar_url ? (
          <div className="space-y-3 text-[13px] text-ink-muted">
            <p>Annual reports (10-K), quarterly reports (10-Q) and every other filing are on EDGAR.</p>
            <a
              href={company.edgar_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 text-accent hover:underline"
            >
              Open the filing index
              <ExternalLink aria-hidden className="size-3.5" />
              <span className="sr-only">(opens sec.gov in a new tab)</span>
            </a>
          </div>
        ) : (
          <p className="text-[13px] text-ink-muted">
            This is a fictional mock company, so it has no SEC filings.
          </p>
        )}
      </Panel>

      <div className="lg:col-span-3">
        <Suspense fallback={<Skeleton className="h-36" />}>
          <CompanyIndustry ticker={company.ticker} />
        </Suspense>
      </div>

      <Panel title="Financials" className="lg:col-span-3">
        <p className="text-[13px] text-ink-muted">
          {source.is_mock
            ? "Yearly and quarterly revenue, profit, cash flow, debt and ratios. Like the company itself, the figures are fictional."
            : "Yearly and quarterly revenue, profit, cash flow, debt and ratios from the company's reports. Every figure links to the filing it came from."}
        </p>
        <Link
          href={companyHref(company.ticker, FINANCIALS)}
          className="mt-3 inline-flex items-center gap-1.5 text-[13px] text-accent hover:underline"
        >
          Open the financials
          <ArrowRight aria-hidden className="size-3.5" />
        </Link>
      </Panel>
    </div>
  );
}
