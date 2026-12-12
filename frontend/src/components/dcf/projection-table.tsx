"use client";

import { NumberField } from "@/components/dcf/number-field";
import { CautionMark, hasCaution, ValueSource } from "@/components/dcf/value-source";
import type {
  CompanyDcfResponse,
  DcfResult,
  DcfStart,
  PastYear,
  ProjectedCashFlow,
} from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { type DcfForm, type Entry, PERCENT, type YearlyName, yearsLater } from "@/lib/dcf";
import { type AmountScale, formatDay, formatScaled, formatTablePercent } from "@/lib/format";

interface AmountRow {
  label: string;
  past?: (year: PastYear) => number | null;
  projected: (year: ProjectedCashFlow) => number;
  isTotal?: boolean;
}

// Amounts that reduce the cash flow are negative here, so that the column adds up.
const REVENUE: AmountRow = {
  label: "Revenue",
  past: (year) => year.revenue,
  projected: (year) => year.revenue,
};
const OPERATING_INCOME: AmountRow = {
  label: "Operating income (EBIT)",
  past: (year) => year.ebit,
  projected: (year) => year.ebit,
};
const CASH_FLOW_ROWS: AmountRow[] = [
  { label: "Tax on operating income", projected: (year) => -year.tax },
  {
    label: "Depreciation and amortization",
    past: (year) => year.depreciation,
    projected: (year) => year.depreciation,
  },
  {
    label: "Capital expenditures",
    past: (year) => (year.capex === null ? null : -year.capex),
    projected: (year) => -year.capex,
  },
  { label: "Change in working capital", projected: (year) => -year.working_capital_increase },
  { label: "Free cash flow", projected: (year) => year.free_cash_flow, isTotal: true },
];

const LABEL_CELL =
  "sticky left-0 z-10 border-r border-line bg-panel px-3 py-1.5 text-left font-normal text-ink max-sm:min-w-34 sm:whitespace-nowrap";
const NUMBER_CELL = "whitespace-nowrap px-3 py-1.5 text-right font-mono tabular-nums";
const PROJECTED = "bg-panel-raised/40"; // sets the model apart from what was reported

/** Reported years, the projection with its yearly inputs, and the year after it. */
export function ProjectionTable({
  data,
  start,
  form,
  result,
  scale,
  open,
  onOpen,
  onChange,
}: {
  data: CompanyDcfResponse;
  start: DcfStart;
  form: DcfForm;
  result: DcfResult | null;
  scale: AmountScale;
  open: string;
  onOpen: (name: YearlyName) => void;
  onChange: (name: YearlyName, year: number, value: Entry) => void;
}) {
  const years = Array.from({ length: form.horizon }, (_, index) => index);

  const amounts = (row: AmountRow) => (
    <tr key={row.label}>
      <th scope="row" className={cx(LABEL_CELL, row.isTotal && "border-t font-semibold")}>
        {row.label}
      </th>
      {start.history.map((year) => (
        <td key={year.label} className={cx(NUMBER_CELL, "text-ink-muted", row.isTotal && "border-t border-line")}>
          {row.past ? formatScaled(row.past(year), scale) : null}
        </td>
      ))}
      {years.map((index) => {
        const year = result?.years[index];
        return (
          <td
            key={index}
            className={cx(NUMBER_CELL, PROJECTED, "text-ink", row.isTotal && "border-t border-line font-semibold")}
          >
            {formatScaled(year && row.projected(year), scale)}
          </td>
        );
      })}
      <td className={cx(NUMBER_CELL, "border-l border-line text-ink", row.isTotal && "border-t font-semibold")}>
        {formatScaled(result && row.projected(result.terminal_year), scale)}
      </td>
    </tr>
  );

  const inputs = (
    name: YearlyName,
    label: string,
    past: (year: PastYear) => number | null,
    terminal: number | undefined,
  ) => (
    <tr>
      <th scope="row" className={cx(LABEL_CELL, "py-1")}>
        <button
          type="button"
          aria-expanded={open === name}
          onClick={() => onOpen(name)}
          className="inline-flex cursor-pointer items-center gap-1.5 pl-3 text-left text-ink-muted hover:text-ink"
        >
          {label}
          {hasCaution(start.values[name]) ? <CautionMark /> : null}
        </button>
      </th>
      {start.history.map((year) => (
        <td key={year.label} className={cx(NUMBER_CELL, "text-ink-muted")}>
          {formatTablePercent(past(year))}
        </td>
      ))}
      {years.map((index) => (
        <td key={index} className={cx("px-1.5 py-1 text-right", PROJECTED)}>
          <NumberField
            label={`${label}, year ${index + 1}`}
            value={form.yearly[name][form.horizon][index]}
            unit={PERCENT}
            onChange={(value) => onChange(name, index, value)}
            onFocus={() => onOpen(name)}
            className="w-[4.75rem]"
          />
        </td>
      ))}
      <td className={cx(NUMBER_CELL, "border-l border-line text-ink-muted")}>
        {formatTablePercent(terminal)}
      </td>
    </tr>
  );

  return (
    <>
      <div className="relative overflow-x-auto">
        <table className="w-full border-separate border-spacing-0 text-[13px]">
          <caption className="sr-only">
            Reported and projected free cash flow of {data.company.name}
          </caption>
          <thead>
            <tr>
              <th scope="col" className={cx(LABEL_CELL, "border-b align-bottom")}>
                <span className="text-[11px] text-ink-subtle">
                  {data.currency ?? "Amounts"} in {scale.label}
                </span>
              </th>
              {start.history.map((year) => (
                <HeaderCell
                  key={year.label}
                  title={year.label.startsWith("FY") ? year.label : "Last 4 quarters"}
                  note={formatDay(year.end)}
                />
              ))}
              {years.map((index) => (
                <HeaderCell
                  key={index}
                  title={`Year ${index + 1}`}
                  note={formatDay(yearsLater(start.valuation_date, index + 1))}
                  className={PROJECTED}
                />
              ))}
              <HeaderCell title="After" note="first year" className="border-l" />
            </tr>
          </thead>
          <tbody>
            {amounts(REVENUE)}
            {inputs("revenue_growth", "Growth", (year) => year.growth, result?.terminal_year.growth)}
            {amounts(OPERATING_INCOME)}
            {inputs("ebit_margin", "Margin", (year) => year.margin, result?.terminal_year.margin)}
            {CASH_FLOW_ROWS.map(amounts)}
            <tr>
              <th scope="row" className={cx(LABEL_CELL, "text-ink-muted")}>
                Discount factor
              </th>
              <td colSpan={start.history.length} />
              {years.map((index) => (
                <td key={index} className={cx(NUMBER_CELL, PROJECTED, "text-ink-muted")}>
                  {result?.years[index]?.discount_factor.toFixed(3) ?? "—"}
                </td>
              ))}
              <td className="border-l border-line" />
            </tr>
            <tr>
              <th scope="row" className={LABEL_CELL}>
                Value today
              </th>
              <td colSpan={start.history.length} />
              {years.map((index) => (
                <td key={index} className={cx(NUMBER_CELL, PROJECTED, "text-ink")}>
                  {formatScaled(result?.years[index]?.present_value, scale)}
                </td>
              ))}
              <td className="border-l border-line" />
            </tr>
          </tbody>
        </table>
      </div>
      <div className="border-t border-line p-3">
        {open === "revenue_growth" || open === "ebit_margin" ? (
          <ValueSource data={data} start={start.values[open]} unit={PERCENT} />
        ) : (
          <p className="text-[12px] leading-5 text-ink-subtle">
            Blue numbers can be changed. A new margin also applies to the years after it. The last
            column is the first year after the projection, which the terminal value is based on.
          </p>
        )}
      </div>
    </>
  );
}

function HeaderCell({ title, note, className }: { title: string; note: string; className?: string }) {
  return (
    <th
      scope="col"
      className={cx("border-b border-line px-3 py-2 text-right font-normal", className)}
    >
      <span className="block whitespace-nowrap font-mono text-[12px] font-medium text-ink">{title}</span>
      <span className="block whitespace-nowrap text-[11px] text-ink-subtle">{note}</span>
    </th>
  );
}
