"use client";

import { NumberField } from "@/components/dcf/number-field";
import type { SavedScenarios, Scenario, ScenarioName, ValuationResponse } from "@/lib/api/types";
import { distanceText } from "@/lib/comps";
import { cx } from "@/lib/cx";
import { type Entry, PERCENT } from "@/lib/dcf";
import { formatCompactAmount, formatPercent, formatPrice } from "@/lib/format";
import { firstAndLast, type ScenarioForm, SHIFTS } from "@/lib/valuation";

const COLUMNS: ReadonlyArray<{ name: ScenarioName; label: string }> = [
  { name: "bear", label: "Bear" },
  { name: "base", label: "Base" },
  { name: "bull", label: "Bull" },
];
const CELL = "whitespace-nowrap px-3 py-1.5 text-right font-mono tabular-nums";
const LABEL = "px-3 py-1.5 text-left font-normal text-ink-muted";

/** What changes in each scenario, what that means for the assumptions, and the result. */
export function ScenarioTable({
  data,
  form,
  onChange,
}: {
  data: ValuationResponse;
  form: ScenarioForm;
  onChange: (
    scenario: keyof SavedScenarios,
    name: (typeof SHIFTS)[number]["name"],
    value: Entry,
  ) => void;
}) {
  const { currency } = data;
  const results: Array<{
    label: string;
    text: (scenario: Scenario) => string;
    isMain?: boolean;
  }> = [
    {
      label: "Growth, first to last year",
      text: (s) => firstAndLast(s.revenue_growth, formatPercent),
    },
    {
      label: "Margin, first to last year",
      text: (s) => firstAndLast(s.ebit_margin, formatPercent),
    },
    {
      label: "WACC / terminal growth",
      text: (s) => `${formatPercent(s.wacc)} / ${formatPercent(s.terminal_growth)}`,
    },
    {
      label: "Enterprise value",
      text: (s) => formatCompactAmount(s.enterprise_value, currency),
    },
    {
      label: "Value per share",
      text: (s) => formatPrice(s.value_per_share, currency),
      isMain: true,
    },
    { label: "Compared with the price", text: (s) => distanceText(s.to_price) },
  ];
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full border-separate border-spacing-0 text-[13px]">
        <thead>
          <tr>
            <th
              scope="col"
              className="border-b border-line px-3 py-2 text-left text-[11px] font-medium text-ink-muted"
            >
              Change in percentage points
            </th>
            {COLUMNS.map(({ name, label }) => (
              <th
                key={name}
                scope="col"
                className="border-b border-line px-3 py-2 text-right text-[12px] font-semibold text-ink"
              >
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {SHIFTS.map(({ name, label }) => (
            <tr key={name}>
              <th scope="row" className={LABEL}>
                {label}
              </th>
              {COLUMNS.map((column) => (
                <td key={column.name} className={cx(CELL, "py-1")}>
                  {column.name === "base" ? (
                    <span className="text-[12px] text-ink-subtle">as in DCF</span>
                  ) : (
                    <NumberField
                      label={`${label}, ${column.label}, change in percentage points`}
                      value={form[column.name][name]}
                      unit={{ ...PERCENT, suffix: "" }}
                      onChange={(value) =>
                        onChange(column.name as keyof SavedScenarios, name, value)
                      }
                      className="w-16"
                    />
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        <tbody>
          {results.map(({ label, text, isMain }, index) => (
            <tr key={label}>
              <th
                scope="row"
                className={cx(
                  LABEL,
                  index === 0 && "border-t border-line",
                  isMain && "font-semibold text-ink",
                )}
              >
                {label}
              </th>
              {COLUMNS.map(({ name }) => {
                const scenario = data.scenarios[name];
                return (
                  <td
                    key={name}
                    className={cx(
                      CELL,
                      index === 0 && "border-t border-line",
                      isMain ? "font-semibold text-ink" : "text-ink-muted",
                    )}
                  >
                    {scenario ? text(scenario) : "—"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
