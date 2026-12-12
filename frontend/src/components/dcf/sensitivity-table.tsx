import { useId } from "react";

import type { Sensitivity } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { formatCompactAmount, formatPercent, formatPrice } from "@/lib/format";

/** The result for other discount and terminal growth rates. The middle is the model above. */
export function SensitivityTable({
  table,
  currency,
}: {
  table: Sensitivity;
  currency: string | null;
}) {
  const format = table.measure === "value_per_share" ? formatPrice : formatCompactAmount;
  const captionId = useId();
  const middle = { row: (table.waccs.length - 1) / 2, column: (table.terminal_growths.length - 1) / 2 };
  return (
    <>
      <p id={captionId} className="px-3 pt-2 text-[12px] leading-5 text-ink-subtle">
        {table.measure === "value_per_share" ? "Value per share" : "Enterprise value"} for other
        discount rates (down) and terminal growth rates (across)
      </p>
      <div className="relative overflow-x-auto">
        <table
          aria-labelledby={captionId}
          className="w-full border-separate border-spacing-0 text-[13px]"
        >
          <thead>
            <tr>
              <th scope="col" className="border-b border-r border-line px-3 py-2 text-left text-[11px] font-normal text-ink-subtle">
                WACC
              </th>
              {table.terminal_growths.map((growth, column) => (
                <th
                  key={growth}
                  scope="col"
                  className={cx(
                    "border-b border-line px-3 py-2 text-right font-mono text-[12px] font-medium",
                    column === middle.column ? "text-ink" : "text-ink-muted",
                  )}
                >
                  {formatPercent(growth)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.waccs.map((wacc, row) => (
              <tr key={wacc}>
                <th
                  scope="row"
                  className={cx(
                    "border-r border-line px-3 py-1.5 text-left font-mono text-[12px] font-medium",
                    row === middle.row ? "text-ink" : "text-ink-muted",
                  )}
                >
                  {formatPercent(wacc)}
                </th>
                {table.values[row].map((value, column) => (
                  <td
                    key={table.terminal_growths[column]}
                    className={cx(
                      "whitespace-nowrap px-3 py-1.5 text-right font-mono tabular-nums",
                      row === middle.row && column === middle.column
                        ? "bg-accent/20 font-semibold text-ink"
                        : "text-ink-muted",
                    )}
                  >
                    {format(value, currency)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
