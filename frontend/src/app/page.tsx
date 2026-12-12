import type { Metadata } from "next";

import { CoveragePanel } from "@/components/dashboard/coverage-panel";
import { DataSourcesPanel } from "@/components/dashboard/data-sources-panel";
import { ModulesPanel } from "@/components/dashboard/modules-panel";
import { RecentCompaniesPanel } from "@/components/dashboard/recent-companies-panel";
import { PageHeader } from "@/components/layout/page-header";
import { Kbd } from "@/components/ui/kbd";

// The layout's "%s · Valuation Terminal" template skips pages in its own segment, so spell it out.
export const metadata: Metadata = { title: { absolute: "Dashboard · Valuation Terminal" } };

export default function DashboardPage() {
  return (
    <div className="p-4">
      <PageHeader
        title="Dashboard"
        description={
          <>
            Look up any company that files with the SEC by ticker or name. Press <Kbd>/</Kbd> to
            search.
          </>
        }
      />
      <div className="grid gap-4 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-4 xl:col-span-2">
          <CoveragePanel />
          <RecentCompaniesPanel />
        </div>
        <DataSourcesPanel />
        <ModulesPanel className="xl:col-span-3" />
      </div>
    </div>
  );
}
