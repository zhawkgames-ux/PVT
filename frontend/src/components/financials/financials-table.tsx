"use client";

import { TriangleAlert } from "lucide-react";
import { type KeyboardEvent, useLayoutEffect, useRef } from "react";

import type { Figure, FinancialsResponse, RatioValue } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import {
  type CellPosition,
  type FinancialRow,
  isRestated,
  moveSelection,
  needsCaution,
  type RowGroup,
  rowValues,
} from "@/lib/financials";
import {
  type AmountScale,
  formatDay,
  formatExactAmount,
  formatScaled,
  formatTableMultiple,
  formatTablePercent,
} from "@/lib/format";

interface FinancialsTableProps {
  data: FinancialsResponse;
  groups: RowGroup[];
  scales: { money: AmountScale; shares: AmountScale };
  selected: CellPosition;
  /** The selection moved with the keyboard. */
  onMove: (position: CellPosition) => void;
  /** A figure was clicked. */
  onOpen: (position: CellPosition) => void;
}

/** The labels stay in place while the periods scroll. On a phone, long ones wrap to save room. */
const LABEL_CELL =
  "sticky left-0 z-10 border-r border-line bg-panel px-3 text-left font-normal max-sm:min-w-38 sm:whitespace-nowrap";

/**
 * Time runs from left to right, with the newest period in view first. Every figure is a button
 * that shows its source. The whole table is one stop for the Tab key; the arrow keys move
 * inside it.
 */
export function FinancialsTable({
  data,
  groups,
  scales,
  selected,
  onMove,
  onOpen,
}: FinancialsTableProps) {
  const scroller = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = scroller.current;
    if (element) element.scrollLeft = element.scrollWidth; // to the newest period
  }, []);

  const rowIds = groups.flatMap((group) => group.rows.map((row) => row.id));

  function handleKeyDown(event: KeyboardEvent<HTMLTableElement>) {
    const next = moveSelection(selected, event.key, rowIds, data.periods.length);
    if (!next) return;
    event.preventDefault(); // otherwise the arrow keys also scroll the page
    onMove(next);
    event.currentTarget
      .querySelector<HTMLButtonElement>(`[data-cell="${next.rowId}:${next.column}"]`)
      ?.focus();
  }

  return (
    <>
      <div ref={scroller} className="relative overflow-x-auto">
        <table
          onKeyDown={handleKeyDown}
          className="w-full border-separate border-spacing-0 text-[13px]"
        >
          <caption className="sr-only">
            Financials of {data.company.name}. Use the arrow keys to move between figures.
          </caption>
          <thead>
            <tr>
              <th scope="col" className={cx(LABEL_CELL, "border-b py-2 align-bottom")}>
                <span className="text-[11px] text-ink-subtle">
                  {data.currency ?? "Amounts"} in {scales.money.label}
                </span>
              </th>
              {data.periods.map((period) => (
                <th
                  key={period.key}
                  scope="col"
                  className="border-b border-line px-3 py-2 text-right font-normal"
                >
                  <span className="block whitespace-nowrap font-mono text-[12px] font-medium text-ink">
                    {period.label}
                  </span>
                  <span className="block whitespace-nowrap text-[11px] text-ink-subtle">
                    {formatDay(period.end)}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          {groups.map((group) => (
            <tbody key={group.title}>
              <tr>
                <th scope="rowgroup" className={cx(LABEL_CELL, "pb-1 pt-4")}>
                  <span className="whitespace-nowrap text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-subtle">
                    {group.title}
                  </span>
                </th>
                <td colSpan={data.periods.length} />
              </tr>
              {group.rows.map((row) => (
                <tr key={row.id}>
                  <th scope="row" className={LABEL_CELL}>
                    <RowLabel row={row} scales={scales} />
                  </th>
                  {rowValues(row).map((cell, column) => (
                    <td key={data.periods[column].key} className="p-0">
                      <FigureButton
                        row={row}
                        cell={cell}
                        text={cellText(row, cell.value, scales)}
                        description={describeCell(data, row, column)}
                        position={{ rowId: row.id, column }}
                        isSelected={selected.rowId === row.id && selected.column === column}
                        onOpen={onOpen}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
      <Legend data={data} />
    </>
  );
}

function RowLabel({ row, scales }: { row: FinancialRow; scales: { shares: AmountScale } }) {
  return (
    <span
      className={cx(
        "block py-1.5",
        row.kind === "ratio" ? "pl-3 text-ink-muted" : "text-ink",
      )}
    >
      {row.label}
      {row.unit === "shares" ? (
        <span className="text-[11px] text-ink-subtle"> ({scales.shares.label})</span>
      ) : null}
    </span>
  );
}

function FigureButton({
  row,
  cell,
  text,
  description,
  position,
  isSelected,
  onOpen,
}: {
  row: FinancialRow;
  cell: Figure | RatioValue;
  text: string;
  description: string;
  position: CellPosition;
  isSelected: boolean;
  onOpen: (position: CellPosition) => void;
}) {
  return (
    <button
      type="button"
      data-cell={`${position.rowId}:${position.column}`}
      tabIndex={isSelected ? 0 : -1}
      aria-pressed={isSelected}
      aria-label={description}
      onClick={() => onOpen(position)}
      className={cx(
        "flex w-full cursor-pointer items-center justify-end gap-1 whitespace-nowrap px-3 py-1.5 font-mono tabular-nums focus-visible:-outline-offset-2",
        row.kind === "ratio" || cell.value === null ? "text-ink-muted" : "text-ink",
        isSelected ? "bg-accent/20" : "hover:bg-panel-raised",
      )}
    >
      {needsCaution(cell) ? <TriangleAlert aria-hidden className="size-3 text-caution" /> : null}
      {isRestated(cell) ? (
        <span aria-hidden className="text-[10px] text-ink-subtle">
          R
        </span>
      ) : null}
      <span>
        {text}
        {/* Keeps the digits of positive numbers in line with those in parentheses. */}
        {text.endsWith(")") ? null : (
          <span aria-hidden className="invisible">
            )
          </span>
        )}
      </span>
    </button>
  );
}

function Legend({ data }: { data: FinancialsResponse }) {
  const cells = [...data.metrics, ...data.ratios].flatMap<Figure | RatioValue>((row) => row.values);
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1 border-t border-line px-3 py-2 text-[11px] text-ink-subtle">
      <span>Select a figure to see where it comes from.</span>
      {cells.some(needsCaution) ? (
        <span className="inline-flex items-center gap-1">
          <TriangleAlert aria-hidden className="size-3 text-caution" />
          read with caution
        </span>
      ) : null}
      {cells.some(isRestated) ? (
        <span>
          <span className="font-mono">R</span> restated in a later report
        </span>
      ) : null}
      {cells.some((cell) => cell.value === null) ? (
        <span>
          <span className="font-mono">—</span> not available
        </span>
      ) : null}
    </p>
  );
}

function cellText(
  row: FinancialRow,
  value: number | null,
  scales: { money: AmountScale; shares: AmountScale },
): string {
  if (row.unit === "percent") return formatTablePercent(value);
  if (row.unit === "multiple") return formatTableMultiple(value);
  return formatScaled(value, row.unit === "shares" ? scales.shares : scales.money);
}

/** What a screen reader says for one figure. */
function describeCell(data: FinancialsResponse, row: FinancialRow, column: number): string {
  const cell = rowValues(row)[column];
  const amount =
    cell.value === null
      ? "not available"
      : row.unit === "percent"
        ? `${(cell.value * 100).toFixed(1)}%`
        : row.unit === "multiple"
          ? `${cell.value.toFixed(1)} times`
          : row.unit === "shares"
            ? `${formatExactAmount(cell.value, null)} shares`
            : formatExactAmount(cell.value, data.currency);
  const flags = [
    needsCaution(cell) ? ", read with caution" : "",
    isRestated(cell) ? ", restated" : "",
  ];
  return `${row.label}, ${data.periods[column].label}: ${amount}${flags.join("")}`;
}
