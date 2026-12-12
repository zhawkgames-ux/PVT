"use client";

import { TriangleAlert, X } from "lucide-react";

import { NumberField } from "@/components/dcf/number-field";
import type { CompsResponse, CompsRow, MultipleStatistics } from "@/lib/api/types";
import { type CompsForm, MULTIPLES, multipleText, PRICE } from "@/lib/comps";
import { cx } from "@/lib/cx";
import type { Entry } from "@/lib/dcf";
import { formatCompactAmount, formatTableMultiple, formatTablePercent } from "@/lib/format";

const HEAD =
  "whitespace-nowrap border-b border-line px-3 py-2 text-[11px] font-medium text-ink-muted";
const CELL = "whitespace-nowrap px-3 py-1.5 text-right font-mono tabular-nums";
const FIRST = "sticky left-0 z-10 bg-panel px-3 text-left";

const STATISTICS: Array<{ id: keyof MultipleStatistics; label: string }> = [
  { id: "high", label: "75th percentile" },
  { id: "median", label: "Median" },
  { id: "mean", label: "Average" },
  { id: "low", label: "25th percentile" },
];

/** The company, its peers, and the statistics of the peers' multiples. */
export function CompsTable({
  data,
  form,
  onPrice,
  onRemove,
}: {
  data: CompsResponse;
  form: CompsForm;
  onPrice: (ticker: string, value: Entry | undefined) => void;
  onRemove: (ticker: string) => void;
}) {
  const row = (company: CompsRow, isTarget: boolean) => (
    <CompanyRow
      key={company.ticker}
      row={company}
      isTarget={isTarget}
      entered={form.prices[company.ticker]}
      onPrice={(value) => onPrice(company.ticker, value)}
      onRemove={() => onRemove(company.ticker)}
    />
  );
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full border-separate border-spacing-0 text-[13px]">
        <thead>
          <tr>
            <th scope="col" className={cx(HEAD, FIRST)}>
              Company
            </th>
            <th scope="col" className={cx(HEAD, "text-right")}>Share price</th>
            <th scope="col" className={cx(HEAD, "text-right")}>Market value</th>
            <th scope="col" className={cx(HEAD, "text-right")}>Enterprise value</th>
            {MULTIPLES.map(({ id, label }) => (
              <th key={id} scope="col" className={cx(HEAD, "text-right")}>{label}</th>
            ))}
            <th scope="col" className={cx(HEAD, "text-right")}>Growth</th>
            <th scope="col" className={cx(HEAD, "text-right")}>EBITDA margin</th>
            <th scope="col" className={cx(HEAD, "text-right")}>
              <span className="sr-only">Remove</span>
            </th>
          </tr>
        </thead>
        <tbody>{row(data.target, true)}</tbody>
        <tbody>
          {data.peers.map((peer) => row(peer, false))}
          {data.peers.length === 0 ? (
            <tr>
              <td colSpan={12} className="px-3 py-4 text-ink-muted">
                No peers yet. Add companies in the same business and of a similar size.
              </td>
            </tr>
          ) : null}
        </tbody>
        {data.peers.length > 0 ? (
          <tbody>
            {STATISTICS.map(({ id, label }, index) => (
              <tr key={id} className={id === "median" ? "font-semibold text-ink" : "text-ink-muted"}>
                <th
                  scope="row"
                  className={cx(FIRST, "py-1.5 font-[inherit]", index === 0 && "border-t border-line-strong")}
                >
                  {label}
                </th>
                <td colSpan={3} className={cx(index === 0 && "border-t border-line-strong")} />
                {MULTIPLES.map((multiple) => (
                  <td
                    key={multiple.id}
                    className={cx(CELL, index === 0 && "border-t border-line-strong")}
                  >
                    {formatTableMultiple(data.statistics[multiple.id]?.[id])}
                  </td>
                ))}
                <td colSpan={3} className={cx(index === 0 && "border-t border-line-strong")} />
              </tr>
            ))}
          </tbody>
        ) : null}
      </table>
    </div>
  );
}

function CompanyRow({
  row,
  isTarget,
  entered,
  onPrice,
  onRemove,
}: {
  row: CompsRow;
  isTarget: boolean;
  entered: Entry | undefined; // undefined while the user hasn't touched the price
  onPrice: (value: Entry | undefined) => void;
  onRemove: () => void;
}) {
  const { ticker, currency } = row;
  const line = isTarget && "border-b border-line-strong";
  const hasCaution = row.notes.some((note) => note.level === "caution");
  return (
    <tr>
      <th scope="row" className={cx(FIRST, "min-w-36 max-w-52 py-1.5 font-normal", line)}>
        <span className="flex items-center gap-1.5">
          <span className="font-mono font-medium text-accent">{ticker}</span>
          {hasCaution ? (
            <TriangleAlert aria-label="See the notes below" className="size-3 text-caution" />
          ) : null}
        </span>
        <span className="block truncate text-[11px] text-ink-subtle">
          {row.company?.name ?? "Not found"}
        </span>
      </th>
      <td className={cx(CELL, "py-1", line)}>
        {row.period !== null ? (
          <>
            <NumberField
              label={`Share price of ${ticker}${currency ? ` in ${currency}` : ""}`}
              value={entered === undefined ? row.price.value : entered}
              unit={PRICE}
              onChange={onPrice}
              className="w-24"
            />
            <span className="block text-[10px] leading-4 text-ink-subtle">
              {entered !== undefined ? (
                <button
                  type="button"
                  onClick={() => onPrice(undefined)}
                  aria-label={`Clear your price of ${ticker}`}
                  className="cursor-pointer text-accent hover:underline"
                >
                  yours, clear
                </button>
              ) : (
                (currency ?? "")
              )}
            </span>
          </>
        ) : (
          "—"
        )}
      </td>
      <td className={cx(CELL, line)}>{formatCompactAmount(row.market_cap, currency)}</td>
      <td className={cx(CELL, line)}>{formatCompactAmount(row.enterprise_value, currency)}</td>
      {MULTIPLES.map(({ id }) => {
        const reason = row.multiples[id]?.reason;
        return (
          <td
            key={id}
            title={reason ?? undefined}
            className={cx(CELL, line, reason ? "text-ink-subtle" : "text-ink")}
          >
            {multipleText(row, id)}
            {reason ? <span className="sr-only">: {reason}</span> : null}
          </td>
        );
      })}
      <td className={cx(CELL, line, "text-ink-muted")}>{formatTablePercent(row.revenue_growth)}</td>
      <td className={cx(CELL, line, "text-ink-muted")}>{formatTablePercent(row.ebitda_margin)}</td>
      <td className={cx("px-2", line)}>
        {isTarget ? null : (
          <button
            type="button"
            onClick={onRemove}
            aria-label={`Remove ${ticker}`}
            className="cursor-pointer rounded p-1 text-ink-subtle hover:text-ink"
          >
            <X aria-hidden className="size-3.5" />
          </button>
        )}
      </td>
    </tr>
  );
}
