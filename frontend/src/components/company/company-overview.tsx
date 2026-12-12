import { ArrowRight, ExternalLink } from "lucide-react";
import Link from "next/link";

import { Panel } from "@/components/ui/panel";
import type { CompanyDetail, DataSource } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { formatUtcTimestamp, MISSING } from "@/lib/format";
import { COMPANY_MODULES, companyHref } from "@/lib/modules";

const FINANCIALS = COMPANY_MODULES.find((module) => module.id === "financials");

/** Overview module: the company's identity and listing, and the way to its figures. */
export function CompanyOverview({ company, source }: { company: CompanyDetail; source: DataSource }) {
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Panel title="Profile" className="lg:col-span-2">
        <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
          <Field label="Company name" value={company.name} />
          <Field label="Ticker" value={company.ticker} mono />
          <Field
            label="Exchange"
            value={company.exchange ?? MISSING}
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
            value={company.cik ?? MISSING}
            mono
            hint={
              company.cik ? "Central Index Key, the SEC's company ID" : "Mock companies have no CIK"
            }
          />
        </dl>
        <p className="mt-4 border-t border-line pt-2 text-[11px] text-ink-subtle">
          Source: {source.provider_name}
          {source.retrieved_at ? `, retrieved ${formatUtcTimestamp(source.retrieved_at)}` : ""}
          {source.dataset_url ? (
            <>
              {" · "}
              <a
                href={source.dataset_url}
                target="_blank"
                rel="noreferrer"
                className="text-accent hover:underline"
              >
                dataset
              </a>
            </>
          ) : null}
        </p>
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

function Field({
  label,
  value,
  hint,
  mono = false,
}: {
  label: string;
  value: string;
  hint?: string;
  mono?: boolean;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-ink-subtle">{label}</dt>
      <dd className={cx("mt-0.5 truncate text-[13px] text-ink", mono && "font-mono")} title={value}>
        {value}
      </dd>
      {hint ? <dd className="text-[11px] text-ink-subtle">{hint}</dd> : null}
    </div>
  );
}
