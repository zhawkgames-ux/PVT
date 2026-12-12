/**
 * Chooses what the Financials charts show. Pure logic, no React.
 *
 * A missing figure stays null, so that the chart leaves a gap. It looks the same as a bar of
 * height zero, which is why every chart also says in words what's missing.
 */

import type { FinancialsResponse, Frequency, Note } from "@/lib/api/types";
import { needsCaution } from "@/lib/financials";

export type SeriesColor = 1 | 2; // --color-series-1 and --color-series-2

export interface ChartSeries {
  id: string;
  label: string;
  color: SeriesColor;
}

export interface ChartPoint {
  key: string;
  label: string;
  values: Record<string, number | null>; // series id -> value
  cautions: string[]; // ids of the series whose value is doubtful here
}

export interface ChartNote {
  tone: "caution" | "info";
  text: string;
}

export interface FinancialChart {
  id: string;
  title: string;
  kind: "columns" | "lines";
  unit: "currency" | "percent";
  ticks: number[]; // round steps; the first and last are the ends of the scale
  series: ChartSeries[]; // the ones that have any value; empty when there's nothing to draw
  points: ChartPoint[];
  notes: ChartNote[];
}

/** Two bars per period get too thin to read beyond this. Lines don't. */
const MOST_COLUMN_PAIRS = 30;

/**
 * Revenue and margins are two charts on purpose. One chart with two scales would suggest
 * relationships that only come from how the scales happen to line up.
 * The second color belongs to what is left for, or owed to, others: net income and debt.
 */
const CHARTS: ReadonlyArray<
  Pick<FinancialChart, "id" | "title" | "kind" | "unit"> & {
    series: ReadonlyArray<{ id: string; color: SeriesColor }>;
  }
> = [
  {
    id: "revenue",
    title: "Revenue",
    kind: "columns",
    unit: "currency",
    series: [{ id: "revenue", color: 1 }],
  },
  {
    id: "margins",
    title: "Margins",
    kind: "lines",
    unit: "percent",
    series: [
      { id: "operating_margin", color: 1 },
      { id: "net_margin", color: 2 },
    ],
  },
  {
    id: "earnings",
    title: "Free cash flow and net income",
    kind: "columns",
    unit: "currency",
    series: [
      { id: "free_cash_flow", color: 1 },
      { id: "net_income", color: 2 },
    ],
  },
  {
    id: "cash_and_debt",
    title: "Cash and debt",
    kind: "columns",
    unit: "currency",
    series: [
      { id: "cash", color: 1 },
      { id: "debt", color: 2 },
    ],
  },
];

interface Row {
  label: string;
  values: Array<{ value: number | null; notes: Note[]; missing_reason: string | null }>;
}

export function buildCharts(data: FinancialsResponse): FinancialChart[] {
  const rows = new Map<string, Row>([...data.metrics, ...data.ratios].map((row) => [row.id, row]));
  return CHARTS.map(({ series: wanted, ...chart }) => {
    const known = wanted.flatMap(({ id, color }) => {
      const row = rows.get(id);
      return row ? [{ id, color, row }] : [];
    });
    const drawn = known.filter(({ row }) => row.values.some((cell) => cell.value !== null));
    const isDense = drawn.length > 1 && data.periods.length > MOST_COLUMN_PAIRS;
    return {
      ...chart,
      kind: isDense ? "lines" : chart.kind,
      ticks: roundTicks(drawn.flatMap(({ row }) => row.values.map((cell) => cell.value))),
      series: drawn.map(({ id, color, row }) => ({ id, color, label: row.label })),
      points: data.periods.map((period, index) => ({
        key: period.key,
        label: period.label,
        values: Object.fromEntries(drawn.map(({ id, row }) => [id, row.values[index].value])),
        cautions: drawn.filter(({ row }) => needsCaution(row.values[index])).map(({ id }) => id),
      })),
      notes: known.flatMap(({ row }) => notesAbout(row, data.frequency)),
    };
  });
}

function notesAbout(row: Row, frequency: Frequency): ChartNote[] {
  const total = row.values.length;
  const present = row.values.filter((cell) => cell.value !== null);
  if (present.length === 0) {
    const reason = row.values.at(-1)?.missing_reason ?? "";
    return [{ tone: "info", text: `${row.label}: not available. ${reason}`.trim() }];
  }
  const periods = frequency === "annual" ? "years" : "quarters";
  const doubtful = present.filter(needsCaution).length;
  const notes: ChartNote[] = [];
  if (present.length < total) {
    const text = `${row.label}: not available for ${total - present.length} of ${total} ${periods}.`;
    notes.push({ tone: "info", text });
  }
  if (doubtful > 0) {
    const text = `${row.label}: read ${doubtful} of ${present.length} figures with caution.`;
    notes.push({ tone: "caution", text });
  }
  return notes;
}

/** Steps of 1, 2, 2.5 or 5 times a power of ten that cover all values and zero. */
export function roundTicks(values: Array<number | null>, intervals = 4): number[] {
  const present = values.filter((value) => value !== null);
  const low = Math.min(0, ...present);
  const high = Math.max(0, ...present);
  if (low === high) return [0, 1]; // all zero: any scale will do, but it needs some height
  const rough = (high - low) / intervals;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = ([1, 2, 2.5, 5].find((factor) => factor * power >= rough) ?? 10) * power;
  const first = Math.floor(low / step);
  const last = Math.ceil(high / step);
  // Multiplying each time keeps rounding errors from adding up; toPrecision removes the rest.
  return Array.from({ length: last - first + 1 }, (_, i) =>
    Number(((first + i) * step).toPrecision(12)),
  );
}

/** "Q3 FY2025" -> "Q3 ’25" and "FY2025" -> "2025", so that more labels fit below a chart. */
export function shortPeriod(label: string): string {
  return label.replace(/^FY/, "").replace(/ FY\d\d/, " ’");
}

/** A line needs a point on both sides. Without them, a value would be invisible. */
export function isIsolated(points: ChartPoint[], index: number, seriesId: string): boolean {
  const has = (position: number) => (points[position]?.values[seriesId] ?? null) !== null;
  return has(index) && !has(index - 1) && !has(index + 1);
}
