"use client";

import { useState } from "react";

import type { CompsResponse, MultipleId } from "@/lib/api/types";
import { MULTIPLES, multipleText } from "@/lib/comps";
import { cx } from "@/lib/cx";
import { formatTableMultiple } from "@/lib/format";

/** One multiple across all companies. Every bar has its number, so nothing depends on hovering. */
export function MultipleChart({ data }: { data: CompsResponse }) {
  const [selected, setSelected] = useState<MultipleId>("ev_ebitda");
  const rows = [data.target, ...data.peers].filter((row) => row.period !== null);
  const values = rows.map((row) => row.multiples[selected]?.value ?? 0);
  const largest = Math.max(...values, 0);
  const median = data.statistics[selected]?.median;
  const label = MULTIPLES.find(({ id }) => id === selected)?.label;
  const share = (value: number) => `${largest > 0 ? (value / largest) * 100 : 0}%`;

  return (
    <div>
      <div role="group" aria-label="Multiple to compare" className="mb-3 flex flex-wrap gap-1">
        {MULTIPLES.map((multiple) => (
          <button
            key={multiple.id}
            type="button"
            aria-pressed={multiple.id === selected}
            onClick={() => setSelected(multiple.id)}
            className={cx(
              "cursor-pointer rounded border px-2 py-0.5 text-[12px] font-medium",
              multiple.id === selected
                ? "border-line-strong bg-line-strong text-ink"
                : "border-line text-ink-muted hover:text-ink",
            )}
          >
            {multiple.label}
          </button>
        ))}
      </div>
      <ul aria-label={`${label} by company`} className="space-y-1.5">
        {rows.map((row, index) => {
          const value = row.multiples[selected]?.value;
          return (
            <li key={row.ticker} className="flex items-center gap-2 text-[12px]">
              <span
                className={cx(
                  "w-16 shrink-0 truncate font-mono",
                  index === 0 ? "font-semibold text-ink" : "text-ink-muted",
                )}
              >
                {row.ticker}
              </span>
              <span className="relative h-4 min-w-0 flex-1">
                {value ? (
                  <span
                    aria-hidden
                    className={cx(
                      "absolute inset-y-0 left-0 rounded-r",
                      index === 0 ? "bg-series-2" : "bg-series-1",
                    )}
                    style={{ width: share(value) }}
                  />
                ) : null}
                {median !== undefined ? (
                  <span
                    aria-hidden
                    className="absolute -inset-y-1 w-0.5 bg-ink"
                    style={{ left: share(median) }}
                  />
                ) : null}
              </span>
              <span className="w-14 shrink-0 text-right font-mono tabular-nums text-ink">
                {multipleText(row, selected)}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-subtle">
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden className="size-2 rounded-sm bg-series-2" /> {data.target.ticker}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden className="size-2 rounded-sm bg-series-1" /> Peers
        </span>
        {median !== undefined ? (
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="h-3 w-0.5 bg-ink" /> Median of the peers,{" "}
            {formatTableMultiple(median)}
          </span>
        ) : null}
      </p>
    </div>
  );
}
