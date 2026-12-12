import type { CompsResponse } from "@/lib/api/types";
import { distanceText, MULTIPLES } from "@/lib/comps";
import { cx } from "@/lib/cx";
import { formatPrice, formatTableMultiple } from "@/lib/format";

const HEAD = "whitespace-nowrap border-b border-line px-3 py-2 text-[11px] font-medium text-ink-muted";
const CELL = "whitespace-nowrap px-3 py-1.5 text-right font-mono tabular-nums";

/** What a share would be worth if the market valued the company like its peers. */
export function ImpliedValues({ data }: { data: CompsResponse }) {
  const { currency } = data.target;
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full border-separate border-spacing-0 text-[13px]">
        <thead>
          <tr>
            <th scope="col" className={cx(HEAD, "text-left")}>Multiple</th>
            <th scope="col" className={cx(HEAD, "text-right")}>Peer median</th>
            <th scope="col" className={cx(HEAD, "text-right")}>Low</th>
            <th scope="col" className={cx(HEAD, "text-right")}>Median</th>
            <th scope="col" className={cx(HEAD, "text-right")}>High</th>
            <th scope="col" className={cx(HEAD, "text-right")}>Median vs. price</th>
          </tr>
        </thead>
        <tbody>
          {MULTIPLES.map(({ id, label }) => {
            const value = data.implied[id];
            return (
              <tr key={id}>
                <th scope="row" className="whitespace-nowrap px-3 py-1.5 text-left font-normal text-ink">
                  {label}
                </th>
                <td className={cx(CELL, "text-ink-muted")}>
                  {formatTableMultiple(data.statistics[id]?.median)}
                </td>
                {value && value.median !== null ? (
                  <>
                    <td className={cx(CELL, "text-ink-muted")}>{formatPrice(value.low, currency)}</td>
                    <td className={cx(CELL, "font-semibold text-ink")}>
                      {formatPrice(value.median, currency)}
                    </td>
                    <td className={cx(CELL, "text-ink-muted")}>{formatPrice(value.high, currency)}</td>
                    <td className={cx(CELL, "text-ink-muted")}>{distanceText(value.median_to_price)}</td>
                  </>
                ) : (
                  <td colSpan={4} className="px-3 py-1.5 text-[12px] text-ink-subtle">
                    {value?.reason ?? "There are no figures for this company."}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
