import { Info, TriangleAlert } from "lucide-react";

import { FinancialChartView } from "@/components/financials/financial-chart";
import { Panel } from "@/components/ui/panel";
import type { FinancialsResponse } from "@/lib/api/types";
import { buildCharts, type ChartNote, type FinancialChart } from "@/lib/charts";
import { cx } from "@/lib/cx";

/** The key figures at a glance. The table below has every number and its source. */
export function ChartGrid({ data }: { data: FinancialsResponse }) {
  return (
    <div className="mb-4 grid gap-4 lg:grid-cols-2">
      {buildCharts(data).map((chart) => (
        <Panel
          key={chart.id}
          title={chart.title}
          actions={isNamedByTitle(chart) ? null : <Legend chart={chart} />}
          bodyClassName="flex flex-col gap-2"
        >
          {chart.series.length > 0 ? (
            <FinancialChartView
              chart={chart}
              currency={data.currency}
              companyName={data.company.name}
            />
          ) : null}
          {chart.notes.length > 0 ? <Notes notes={chart.notes} /> : null}
        </Panel>
      ))}
    </div>
  );
}

/** With one series the title is enough, unless it names more than is shown (a bank's margins). */
function isNamedByTitle({ series, title }: FinancialChart): boolean {
  return series.length === 1 && series[0].label === title;
}

function Legend({ chart }: { chart: FinancialChart }) {
  return (
    <ul className="flex flex-wrap justify-end gap-x-3 text-[11px] text-ink-muted">
      {chart.series.map((series) => (
        <li key={series.id} className="flex items-center gap-1.5">
          <span
            aria-hidden
            className={cx(
              series.color === 1 ? "bg-series-1" : "bg-series-2",
              chart.kind === "lines" ? "h-0.5 w-3" : "size-2 rounded-[2px]",
            )}
          />
          {series.label}
        </li>
      ))}
    </ul>
  );
}

function Notes({ notes }: { notes: ChartNote[] }) {
  return (
    <ul className="space-y-0.5 text-[11px] leading-4 text-ink-muted">
      {notes.map((note) => (
        <li key={note.text} className="flex gap-1.5">
          {note.tone === "caution" ? (
            <TriangleAlert aria-label="Caution" className="mt-0.5 size-3 shrink-0 text-caution" />
          ) : (
            <Info aria-label="Note" className="mt-0.5 size-3 shrink-0 text-ink-subtle" />
          )}
          <span>{note.text}</span>
        </li>
      ))}
    </ul>
  );
}
