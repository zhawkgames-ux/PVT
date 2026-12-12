import type { ValuationResponse } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { formatCompactAmount, formatPrice } from "@/lib/format";
import { hasRange, METHOD_LABELS, rangeScale } from "@/lib/valuation";

/**
 * All methods on one scale, known in banking as a football field. Low, middle and high are also
 * written out, so that nothing depends on hovering or on reading the bars exactly.
 */
export function RangeChart({ data }: { data: ValuationResponse }) {
  const { currency, price } = data;
  const { ticks, percentOf } = rangeScale(data);
  const priceAt = price.value === null ? null : `${percentOf(price.value)}%`;
  const line = "col-start-2 col-end-3";

  return (
    <div>
      <ul aria-label="Value per share by method" className="space-y-2.5">
        {data.methods.map((method) => (
          <li
            key={method.id}
            className="grid grid-cols-[6.5rem_minmax(0,1fr)] items-center gap-x-3 text-[12px] sm:grid-cols-[8.5rem_minmax(0,1fr)_13rem] print:grid-cols-[8.5rem_minmax(0,1fr)_13rem]"
          >
            <span className="text-ink">{METHOD_LABELS[method.id]}</span>
            {hasRange(method) ? (
              <>
                <span aria-hidden className="relative h-5">
                  <span
                    className={cx(
                      "absolute inset-y-0.5 min-w-1 rounded-sm",
                      method.id === "dcf" || method.id === "scenarios"
                        ? "bg-series-1"
                        : "bg-series-2",
                    )}
                    style={{
                      left: `${percentOf(method.low)}%`,
                      width: `${percentOf(method.high) - percentOf(method.low)}%`,
                    }}
                  />
                  <span
                    className="absolute inset-y-0.5 -ml-px w-0.5 bg-canvas"
                    style={{ left: `${percentOf(method.middle)}%` }}
                  />
                  {priceAt ? (
                    <span
                      className="absolute -top-1.5 bottom-0 -ml-px sm:-bottom-1.5 print:-bottom-1.5 border-l-2 border-dashed border-ink"
                      style={{ left: priceAt }}
                    />
                  ) : null}
                </span>
                <span className="col-start-2 whitespace-nowrap font-mono tabular-nums text-ink-muted sm:col-start-3 sm:text-right print:col-start-3 print:text-right">
                  <span className="sr-only">Low </span>
                  {formatPrice(method.low, currency)}
                  <span aria-hidden> · </span>
                  <span className="sr-only">, middle </span>
                  <span className="font-semibold text-ink">
                    {formatPrice(method.middle, currency)}
                  </span>
                  <span aria-hidden> · </span>
                  <span className="sr-only">, high </span>
                  {formatPrice(method.high, currency)}
                </span>
              </>
            ) : (
              <span className="leading-4 text-ink-subtle sm:col-span-2 print:col-span-2">
                {method.reason}
              </span>
            )}
          </li>
        ))}
      </ul>
      {data.methods.some(hasRange) ? (
        <>
          <div
            aria-hidden
            className="mt-2 grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 sm:grid-cols-[8.5rem_minmax(0,1fr)_13rem] print:grid-cols-[8.5rem_minmax(0,1fr)_13rem]"
          >
            <div
              className={cx(
                line,
                "relative h-5 border-t border-line-strong text-[11px] text-ink-subtle",
              )}
            >
              {ticks.map((tick, index) => (
                <span
                  key={tick}
                  className={cx(
                    "absolute top-1",
                    index === 0
                      ? ""
                      : index === ticks.length - 1
                        ? "-translate-x-full"
                        : "-translate-x-1/2",
                  )}
                  style={{ left: `${percentOf(tick)}%` }}
                >
                  {formatCompactAmount(tick, currency)}
                </span>
              ))}
            </div>
          </div>
          <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-ink-subtle">
            <span className="inline-flex items-center gap-1.5">
              <span aria-hidden className="size-2 rounded-sm bg-series-1" /> From its own cash flows
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span aria-hidden className="size-2 rounded-sm bg-series-2" /> At peer multiples, 25th
              to 75th percentile
            </span>
            {price.value !== null ? (
              <span className="inline-flex items-center gap-1.5">
                <span aria-hidden className="h-3 border-l-2 border-dashed border-ink" /> Share
                price, {formatPrice(price.value, currency)}
              </span>
            ) : null}
          </p>
        </>
      ) : null}
    </div>
  );
}
