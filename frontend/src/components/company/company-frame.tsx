import { ExternalLink } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Notice } from "@/components/ui/notice";
import { SourceBadge } from "@/components/ui/source-badge";
import type { CompanyDetail, DataSource } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { COMPANY_MODULES, type CompanyModuleId, companyHref } from "@/lib/modules";

/** Header, module tabs and data notice shared by every page of a company workspace. */
export function CompanyFrame({
  company,
  source,
  activeModule,
  children,
}: {
  company: CompanyDetail;
  source: DataSource;
  activeModule: CompanyModuleId;
  children: ReactNode;
}) {
  return (
    <div>
      <header className="border-b border-line bg-panel px-4 pt-4">
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-mono text-2xl font-semibold tracking-tight text-ink">
                {company.ticker}
              </h1>
              {company.exchange ? <Badge>{company.exchange}</Badge> : null}
              <SourceBadge source={source} />
            </div>
            <p className="mt-1 text-[15px] text-ink-muted">{company.name}</p>
          </div>
          {company.edgar_url ? (
            <a
              href={company.edgar_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 text-[13px] text-accent hover:underline print:hidden"
            >
              SEC filings
              <ExternalLink aria-hidden className="size-3.5" />
              <span className="sr-only">(opens sec.gov in a new tab)</span>
            </a>
          ) : null}
        </div>

        <nav
          aria-label="Company modules"
          className="relative -mb-px mt-4 flex overflow-x-auto print:hidden [scrollbar-width:none]"
        >
          {COMPANY_MODULES.map((module) =>
            module.available ? (
              <Link
                key={module.id}
                href={companyHref(company.ticker, module)}
                aria-current={module.id === activeModule ? "page" : undefined}
                className={cx(
                  "whitespace-nowrap border-b-2 px-3 py-2 text-[13px] font-medium",
                  module.id === activeModule
                    ? "border-accent text-ink"
                    : "border-transparent text-ink-muted hover:text-ink",
                )}
              >
                {module.label}
              </Link>
            ) : (
              <span
                key={module.id}
                title={`Coming in Phase ${module.phase}`}
                className="flex cursor-not-allowed items-center gap-1.5 whitespace-nowrap border-b-2 border-transparent px-3 py-2 text-[13px] text-ink-subtle"
              >
                {module.label}
                <span aria-hidden className="font-mono text-[10px]">
                  P{module.phase}
                </span>
                <span className="sr-only">(coming in Phase {module.phase})</span>
              </span>
            ),
          )}
        </nav>
      </header>

      <div className="p-4">
        {source.notice ? (
          <Notice tone={source.is_mock || source.is_stale ? "caution" : "info"} className="mb-4">
            {source.notice}
          </Notice>
        ) : null}
        {children}
      </div>
    </div>
  );
}
