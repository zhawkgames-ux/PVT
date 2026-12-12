/**
 * Turns the API's financials into the rows of the Financials table. Pure logic, no React.
 */

import type {
  Figure,
  FinancialsResponse,
  Frequency,
  Metric,
  Note,
  Ratio,
  RatioValue,
} from "@/lib/api/types";
import { type AmountScale, amountScale } from "@/lib/format";

/** Figures from filings and figures calculated from them share one table. */
export type FinancialRow =
  | { kind: "metric"; id: string; label: string; unit: Metric["unit"]; metric: Metric }
  | { kind: "ratio"; id: string; label: string; unit: Ratio["unit"]; ratio: Ratio };

export interface RowGroup {
  title: string;
  rows: FinancialRow[];
}

export interface CellPosition {
  rowId: string;
  column: number;
}

/** Margins and growth stand right below the line they belong to, as analysts expect. */
const LAYOUT = [
  {
    title: "Income statement",
    rows: [
      "revenue",
      "revenue_growth",
      "operating_income",
      "operating_margin",
      "ebitda",
      "net_income",
      "net_margin",
    ],
  },
  {
    title: "Cash flow",
    rows: [
      "operating_cash_flow",
      "capital_expenditures",
      "free_cash_flow",
      "depreciation_and_amortization",
    ],
  },
  { title: "Balance sheet", rows: ["cash", "debt", "net_debt", "shares_outstanding"] },
];

export function buildRowGroups(data: FinancialsResponse): RowGroup[] {
  const rows = new Map<string, FinancialRow>();
  for (const metric of data.metrics) {
    rows.set(metric.id, { kind: "metric", id: metric.id, label: metric.label, unit: metric.unit, metric });
  }
  for (const ratio of data.ratios) {
    rows.set(ratio.id, { kind: "ratio", id: ratio.id, label: ratio.label, unit: ratio.unit, ratio });
  }
  const groups = LAYOUT.map(({ title, rows: ids }) => ({
    title,
    rows: ids.flatMap((id) => {
      const row = rows.get(id);
      rows.delete(id);
      return row ? [row] : [];
    }),
  }));
  // Anything the API adds later still shows up instead of silently disappearing.
  groups.push({ title: "Other", rows: [...rows.values()] });
  return groups.filter((group) => group.rows.length > 0);
}

export function rowValues(row: FinancialRow): Array<Figure | RatioValue> {
  return row.kind === "metric" ? row.metric.values : row.ratio.values;
}

export function isRestated(cell: Figure | RatioValue): boolean {
  return "restated_from" in cell && cell.restated_from !== null;
}

export function needsCaution(cell: { notes: Note[] }): boolean {
  return cell.notes.some((note) => note.level === "caution");
}

/** One scale for all amounts of money, and a separate one for share counts. */
export function tableScales(data: FinancialsResponse): { money: AmountScale; shares: AmountScale } {
  const values = (unit: Metric["unit"]) =>
    data.metrics
      .filter((metric) => metric.unit === unit)
      .flatMap((metric) => metric.values.map((figure) => figure.value));
  return { money: amountScale(values("currency")), shares: amountScale(values("shares")) };
}

/** Where the keyboard takes the selection, staying inside the table. */
export function moveSelection(
  position: CellPosition,
  key: string,
  rowIds: string[],
  columns: number,
): CellPosition | null {
  const row = rowIds.indexOf(position.rowId);
  const clamp = (value: number, length: number) => Math.min(Math.max(value, 0), length - 1);
  switch (key) {
    case "ArrowLeft":
      return { ...position, column: clamp(position.column - 1, columns) };
    case "ArrowRight":
      return { ...position, column: clamp(position.column + 1, columns) };
    case "ArrowUp":
      return { ...position, rowId: rowIds[clamp(row - 1, rowIds.length)] };
    case "ArrowDown":
      return { ...position, rowId: rowIds[clamp(row + 1, rowIds.length)] };
    case "Home":
      return { ...position, column: 0 };
    case "End":
      return { ...position, column: columns - 1 };
    default:
      return null;
  }
}

/** The view is part of the URL, so it can be linked to and survives a reload. */
export interface FinancialsView {
  frequency: Frequency;
  all: boolean; // the whole history instead of the latest periods
}

type SearchParams = Record<string, string | string[] | undefined>;

export function parseView(params: SearchParams): FinancialsView {
  return {
    frequency: params.view === "quarterly" ? "quarterly" : "annual",
    all: params.periods === "all",
  };
}

export function viewHref(path: string, { frequency, all }: FinancialsView): string {
  const params = new URLSearchParams();
  if (frequency === "quarterly") params.set("view", "quarterly");
  if (all) params.set("periods", "all");
  const query = params.toString();
  return query ? `${path}?${query}` : path;
}
