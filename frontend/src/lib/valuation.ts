/**
 * The Valuation page: labels, the scale of the range chart, and the scenario form. All values come
 * from the backend (app/services/company_valuation.py).
 */

import type {
  KeyAssumption,
  SavedScenarios,
  ScenarioShifts,
  ValuationMethod,
  ValuationResponse,
} from "@/lib/api/types";
import { roundTicks } from "@/lib/charts";
import { MULTIPLES } from "@/lib/comps";
import type { Entry } from "@/lib/dcf";

export const METHOD_LABELS: Record<ValuationMethod["id"], string> = {
  dcf: "DCF, other rates",
  scenarios: "DCF, bear to bull",
  ...(Object.fromEntries(MULTIPLES.map(({ id, label }) => [id, label])) as Record<
    (typeof MULTIPLES)[number]["id"],
    string
  >),
};

export const SHIFTS: ReadonlyArray<{ name: keyof ScenarioShifts; label: string }> = [
  { name: "growth", label: "Revenue growth, every year" },
  { name: "margin", label: "Operating margin, every year" },
  { name: "wacc", label: "Discount rate (WACC)" },
  { name: "terminal_growth", label: "Terminal growth" },
];

export const ORIGINS: Record<KeyAssumption["origin"], string> = {
  yours: "Yours",
  reported: "Latest report",
  history: "Past years",
  general: "General value",
  missing: "To enter",
};

export type RangedMethod = ValuationMethod & { low: number; middle: number; high: number };

export function hasRange(method: ValuationMethod): method is RangedMethod {
  return method.low !== null && method.middle !== null && method.high !== null;
}

export interface RangeScale {
  ticks: number[];
  /** Where a value lies between the ends of the scale, from 0 to 100. */
  percentOf: (value: number) => number;
}

/** One scale for all ranges and the share price. It starts at zero, or below for losses. */
export function rangeScale(data: ValuationResponse): RangeScale {
  const ranges = data.methods.filter(hasRange);
  const ticks = roundTicks([...ranges.flatMap(({ low, high }) => [low, high]), data.price.value]);
  const [first, last] = [ticks[0], ticks[ticks.length - 1]];
  return { ticks, percentOf: (value) => ((value - first) / (last - first)) * 100 };
}

/** "The share price is below 2, within 3 and above 1 of 6 ranges." Null without a price. */
export function positionSummary(methods: ValuationMethod[]): string | null {
  const positions = methods.map((method) => method.price_position).filter((p) => p !== null);
  if (positions.length === 0) return null;
  const parts = (["below", "within", "above"] as const)
    .map((position) => [position, positions.filter((p) => p === position).length] as const)
    .filter(([, count]) => count > 0)
    .map(([position, count]) => `${position} ${count}`);
  const list = parts.length < 2 ? parts[0] : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`;
  return `The share price is ${list} of ${positions.length} ${positions.length === 1 ? "range" : "ranges"}.`;
}

export type ScenarioForm = Record<keyof SavedScenarios, Record<keyof ScenarioShifts, Entry>>;

export function setShift(
  form: ScenarioForm,
  scenario: keyof SavedScenarios,
  name: keyof ScenarioShifts,
  value: Entry,
): ScenarioForm {
  return { ...form, [scenario]: { ...form[scenario], [name]: value } };
}

/** The scenarios to calculate, or null while a field is empty or out of bounds. */
export function toScenarios(form: ScenarioForm): SavedScenarios | null {
  const entries = [form.bear, form.bull].flatMap((shifts) => Object.values(shifts));
  const areUsable = entries.every((entry) => entry !== null && Math.abs(entry) <= 1);
  return areUsable ? (form as SavedScenarios) : null;
}

/** [0.15, 0.1, 0.05] -> the first and the last, or one of them if they are the same. */
export function firstAndLast(rates: number[], format: (rate: number) => string): string {
  const [first, last] = [format(rates[0]), format(rates[rates.length - 1])];
  return first === last ? first : `${first} to ${last}`;
}
