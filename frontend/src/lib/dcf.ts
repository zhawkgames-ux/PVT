/**
 * The DCF page's form: what the user can change, and how it becomes a request to the backend.
 * Nothing is valued here. The model runs in the backend (backend/app/finance/dcf.py).
 */

import type { DcfInputs, DcfStart, DcfValueName, SavedDcf } from "@/lib/api/types";

/** Inputs with one value per projected year. They're edited in the projection table. */
export type YearlyName = "revenue_growth" | "ebit_margin";
/** Inputs with a single value. The base revenue is reported, so it can't be edited. */
export type SingleName = Exclude<DcfValueName, YearlyName | "base_revenue">;

/** Null: nothing entered yet, or something that isn't a number. */
export type Entry = number | null;

export interface DcfForm {
  horizon: number;
  /** Per horizon, so that switching back and forth keeps what was entered. */
  yearly: Record<YearlyName, Record<string, Entry[]>>;
  single: Record<SingleName, Entry>;
  midYear: boolean;
}

export const LABELS: Record<DcfValueName, string> = {
  base_revenue: "Base revenue",
  revenue_growth: "Revenue growth",
  ebit_margin: "Operating margin",
  tax_rate: "Tax rate",
  depreciation_rate: "Depreciation and amortization, share of revenue",
  capex_rate: "Capital expenditures, share of revenue",
  working_capital_rate: "Working capital, share of added revenue",
  wacc: "Discount rate (WACC)",
  terminal_growth: "Terminal growth",
  terminal_depreciation_share: "Terminal D&A, share of capital expenditures",
  cash: "Cash and equivalents",
  investments: "Investments",
  debt: "Total debt",
  preferred_stock: "Preferred stock",
  outside_owners: "Outside owners of subsidiaries",
  diluted_shares: "Diluted shares",
};

/** The value per share needs these, but the enterprise value doesn't. */
const BRIDGE: readonly SingleName[] = [
  "cash",
  "investments",
  "debt",
  "preferred_stock",
  "outside_owners",
  "diluted_shares",
];

export function startingForm(start: DcfStart): DcfForm {
  const value = (name: SingleName) => start.values[name].value;
  return {
    horizon: start.default_horizon,
    yearly: {
      revenue_growth: start.revenue_growth,
      ebit_margin: Object.fromEntries(
        horizons(start).map((years) => [
          years,
          Array<Entry>(years).fill(start.values.ebit_margin.value),
        ]),
      ),
    },
    single: {
      tax_rate: value("tax_rate"),
      depreciation_rate: value("depreciation_rate"),
      capex_rate: value("capex_rate"),
      working_capital_rate: value("working_capital_rate"),
      wacc: value("wacc"),
      terminal_growth: value("terminal_growth"),
      terminal_depreciation_share: value("terminal_depreciation_share"),
      cash: value("cash"),
      investments: value("investments"),
      debt: value("debt"),
      preferred_stock: value("preferred_stock"),
      outside_owners: value("outside_owners"),
      diluted_shares: value("diluted_shares"),
    },
    midYear: true,
  };
}

/** The projection lengths on offer, shortest first. */
export function horizons(start: DcfStart): number[] {
  return Object.keys(start.revenue_growth)
    .map(Number)
    .sort((a, b) => a - b);
}

export function setSingle(form: DcfForm, name: SingleName, value: Entry): DcfForm {
  return { ...form, single: { ...form.single, [name]: value } };
}

/**
 * Changes one year. With `andLater`, the years after it follow, which saves typing for a margin
 * that is meant to stay the same.
 */
export function setYearly(
  form: DcfForm,
  name: YearlyName,
  year: number,
  value: Entry,
  andLater = false,
): DcfForm {
  const entries = form.yearly[name][form.horizon].map((entry, index) =>
    index === year || (andLater && index > year) ? value : entry,
  );
  const rows = { ...form.yearly[name], [form.horizon]: entries };
  return { ...form, yearly: { ...form.yearly, [name]: rows } };
}

/** The request for the backend, or the names of the inputs it can't do without. */
export function toInputs(
  form: DcfForm,
  start: DcfStart,
): { inputs: DcfInputs; missing: [] } | { inputs: null; missing: DcfValueName[] } {
  const growth = form.yearly.revenue_growth[form.horizon];
  const margin = form.yearly.ebit_margin[form.horizon];
  const missing: DcfValueName[] = [];
  if (growth.includes(null)) missing.push("revenue_growth");
  if (margin.includes(null)) missing.push("ebit_margin");
  for (const name of Object.keys(form.single) as SingleName[]) {
    if (form.single[name] === null && !BRIDGE.includes(name)) missing.push(name);
  }
  if (missing.length > 0) return { inputs: null, missing };
  const inputs = {
    ...form.single,
    base_revenue: start.values.base_revenue.value,
    revenue_growth: growth,
    ebit_margin: margin,
    mid_year: form.midYear,
  } as DcfInputs; // the checks above rule out the nulls that DcfInputs doesn't allow
  return { inputs, missing: [] };
}

/** The entries worth saving: only what differs from the starting values. Null if nothing does. */
export function toSaved(form: DcfForm, start: DcfStart): SavedDcf | null {
  const before = startingForm(start);
  const values: SavedDcf["values"] = {};
  for (const name of Object.keys(form.single) as SingleName[]) {
    const value = form.single[name];
    if (value !== null && value !== before.single[name]) values[name] = value;
  }
  const changedYears = (name: YearlyName) => {
    const entries = form.yearly[name][form.horizon];
    const isComplete = (rates: Entry[]): rates is number[] => !rates.includes(null);
    const isSame = entries.every(
      (entry, year) => entry === before.yearly[name][form.horizon][year],
    );
    return isSame || !isComplete(entries) ? null : entries;
  };
  const saved: SavedDcf = {
    valuation_date: start.valuation_date,
    horizon: form.horizon,
    mid_year: form.midYear,
    values,
    revenue_growth: changedYears("revenue_growth"),
    ebit_margin: changedYears("ebit_margin"),
  };
  const isUnchanged =
    Object.keys(values).length === 0 &&
    saved.revenue_growth === null &&
    saved.ebit_margin === null &&
    form.horizon === before.horizon &&
    form.midYear === before.midYear;
  return isUnchanged ? null : saved;
}

/** The form with saved entries on top of the current starting values. */
export function fromSaved(saved: SavedDcf | null, start: DcfStart): DcfForm {
  const form = startingForm(start);
  if (saved === null) return form;
  const years = (name: YearlyName) =>
    saved[name] ? { ...form.yearly[name], [saved.horizon]: saved[name] } : form.yearly[name];
  return {
    horizon: saved.horizon,
    midYear: saved.mid_year,
    single: { ...form.single, ...saved.values },
    yearly: { revenue_growth: years("revenue_growth"), ebit_margin: years("ebit_margin") },
  };
}

/** Bridge items without a value. Until they have one, there is no value per share. */
export function missingInBridge(form: DcfForm): SingleName[] {
  return BRIDGE.filter((name) => form.single[name] === null);
}

export function isChanged(form: DcfForm, start: DcfStart): boolean {
  return JSON.stringify(form) !== JSON.stringify(startingForm(start));
}

/** "debt", "debt and cash", "debt, cash and tax rate". */
export function listNames(names: DcfValueName[]): string {
  const labels = names.map((name) => {
    const [label] = LABELS[name].split(","); // without ", share of revenue"
    return label.charAt(0).toLowerCase() + label.slice(1);
  });
  return labels.length < 2
    ? labels.join("")
    : `${labels.slice(0, -1).join(", ")} and ${labels[labels.length - 1]}`;
}

// ------------------------------------------------------------------ text in number fields

/** How a field shows its number: the text is the value times `perUnit`. */
export interface FieldUnit {
  perUnit: number; // 100 for percentages, 0.000001 for millions
  digits: number; // the most decimals shown
  suffix: string;
}

export const PERCENT: FieldUnit = { perUnit: 100, digits: 2, suffix: "%" };

/** What was typed, as a value; null if it isn't a number. Accepts "1,250", "7.5%" and "(3)". */
export function parseEntry(text: string, unit: FieldUnit): Entry {
  const compact = text.replace(/[\s,%$€£]/g, "").replace("−", "-");
  const negative = /^\((.+)\)$/.exec(compact);
  const digits = negative ? `-${negative[1]}` : compact;
  if (!/^-?(\d+\.?\d*|\.\d+)$/.test(digits)) return null;
  // Rounded, so that 7.7% is exactly 0.077 and typing a number again isn't a change.
  return unit.perUnit >= 1
    ? Number((Number(digits) / unit.perUnit).toFixed(10))
    : Math.round(Number(digits) * Math.round(1 / unit.perUnit));
}

/** 0.077 -> "7.7" and 36305000000 in millions -> "36,305". */
export function entryText(value: Entry, unit: FieldUnit): string {
  if (value === null) return "";
  return (value * unit.perUnit).toLocaleString("en-US", {
    minimumFractionDigits: unit.suffix === "%" ? 1 : 0,
    maximumFractionDigits: unit.digits,
  });
}

/** "2026-09-26" and 2 -> "2028-09-26": the end of a projected year. */
export function yearsLater(isoDate: string, years: number): string {
  const date = new Date(`${isoDate}T00:00:00Z`);
  date.setUTCFullYear(date.getUTCFullYear() + years);
  return date.toISOString().slice(0, 10);
}
