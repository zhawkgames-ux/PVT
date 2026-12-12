import { describe, expect, it } from "vitest";

import type { DcfStart, DcfValueName, StartingValue } from "@/lib/api/types";
import {
  entryText,
  type FieldUnit,
  fromSaved,
  horizons,
  isChanged,
  listNames,
  missingInBridge,
  parseEntry,
  PERCENT,
  setSingle,
  setYearly,
  startingForm,
  toInputs,
  toSaved,
  yearsLater,
} from "@/lib/dcf";

const MILLIONS: FieldUnit = { perUnit: 1e-6, digits: 3, suffix: "" };

const VALUES: Record<DcfValueName, number | null> = {
  base_revenue: 1_000,
  revenue_growth: 0.1,
  ebit_margin: 0.2,
  tax_rate: 0.25,
  depreciation_rate: 0.05,
  capex_rate: 0.06,
  working_capital_rate: 0.1,
  wacc: 0.09,
  terminal_growth: 0.025,
  terminal_depreciation_share: 0.85,
  cash: 100,
  investments: 0,
  debt: 300,
  preferred_stock: 0,
  outside_owners: 0,
  diluted_shares: 50,
};

function start(changes: Partial<typeof VALUES> = {}): DcfStart {
  const values = Object.fromEntries(
    Object.entries({ ...VALUES, ...changes }).map(([name, value]) => [
      name,
      { value, kind: "reported", explanation: "", notes: [], filings: [] },
    ]),
  ) as unknown as Record<DcfValueName, StartingValue>;
  return {
    valuation_date: "2025-12-31",
    history: [],
    default_horizon: 5,
    revenue_growth: {
      "10": [0.1, 0.09, 0.08, 0.07, 0.06, 0.05, 0.04, 0.03, 0.03, 0.025],
      "5": [0.1, 0.08, 0.06, 0.04, 0.025],
    },
    values,
  };
}

describe("the form", () => {
  it("starts with the backend's values and sends them back unchanged", () => {
    const { inputs } = toInputs(startingForm(start()), start());
    expect(inputs).toEqual({
      ...VALUES,
      revenue_growth: [0.1, 0.08, 0.06, 0.04, 0.025],
      ebit_margin: [0.2, 0.2, 0.2, 0.2, 0.2],
      mid_year: true,
    });
  });

  it("offers the horizons from short to long", () => {
    expect(horizons(start())).toEqual([5, 10]);
  });

  it("keeps entries per horizon", () => {
    const edited = setYearly(startingForm(start()), "revenue_growth", 0, 0.3);
    const longer = { ...edited, horizon: 10 };
    expect(toInputs(longer, start()).inputs?.revenue_growth).toHaveLength(10);
    expect(toInputs(longer, start()).inputs?.revenue_growth[0]).toBe(0.1);
    expect(toInputs({ ...longer, horizon: 5 }, start()).inputs?.revenue_growth[0]).toBe(0.3);
  });

  it("applies a change to one year, or to the later ones as well", () => {
    const form = startingForm(start());
    expect(setYearly(form, "ebit_margin", 2, 0.3).yearly.ebit_margin[5]).toEqual([
      0.2, 0.2, 0.3, 0.2, 0.2,
    ]);
    expect(setYearly(form, "ebit_margin", 2, 0.3, true).yearly.ebit_margin[5]).toEqual([
      0.2, 0.2, 0.3, 0.3, 0.3,
    ]);
  });

  it("knows whether something was changed", () => {
    const form = startingForm(start());
    const changed = setSingle(form, "wacc", 0.1);
    expect(isChanged(changed, start())).toBe(true);
    expect(isChanged(setSingle(changed, "wacc", 0.09), start())).toBe(false);
  });
});

describe("missing values", () => {
  it("names what the model can't do without", () => {
    const incomplete = start({ ebit_margin: null, capex_rate: null });
    const { inputs, missing } = toInputs(startingForm(incomplete), incomplete);
    expect(inputs).toBeNull();
    expect(missing).toEqual(["ebit_margin", "capex_rate"]);
    expect(listNames(missing)).toBe("operating margin and capital expenditures");
  });

  it("sends an unknown debt as null, never as zero", () => {
    const unknown = start({ debt: null });
    const form = startingForm(unknown);
    expect(toInputs(form, unknown).inputs?.debt).toBeNull();
    expect(missingInBridge(form)).toEqual(["debt"]);
  });
});

describe("number fields", () => {
  it("reads numbers the way people type them", () => {
    expect(parseEntry("7.7", PERCENT)).toBe(0.077);
    expect(parseEntry(" 9 % ", PERCENT)).toBe(0.09);
    expect(parseEntry("-2.5", PERCENT)).toBe(-0.025);
    expect(parseEntry("(2.5)", PERCENT)).toBe(-0.025);
    expect(parseEntry("36,305", MILLIONS)).toBe(36_305_000_000);
    expect(parseEntry("15,004.697", MILLIONS)).toBe(15_004_697_000);
  });

  it("refuses anything else instead of guessing", () => {
    for (const text of ["", "-", "abc", "1e5", "1.2.3", "5-3"]) {
      expect(parseEntry(text, PERCENT)).toBeNull();
    }
  });

  it("shows values in the field's unit", () => {
    expect(entryText(0.077, PERCENT)).toBe("7.7");
    expect(entryText(0.0725, PERCENT)).toBe("7.25");
    expect(entryText(0.09, PERCENT)).toBe("9.0");
    expect(entryText(36_305_000_000, MILLIONS)).toBe("36,305");
    expect(entryText(0, MILLIONS)).toBe("0");
    expect(entryText(null, MILLIONS)).toBe("");
  });

  it("gives the same value back for what it shows", () => {
    for (let tenths = -200; tenths <= 1000; tenths += 1) {
      const value = Number((tenths / 1000).toFixed(3));
      expect(parseEntry(entryText(value, PERCENT), PERCENT)).toBe(value);
    }
  });
});

describe("yearsLater", () => {
  it("counts full years", () => {
    expect(yearsLater("2026-09-26", 2)).toBe("2028-09-26");
  });
});

describe("saving", () => {
  it("keeps only what differs from the starting values", () => {
    const form = setSingle(startingForm(start()), "wacc", 0.08);
    expect(toSaved(form, start())).toEqual({
      valuation_date: "2025-12-31",
      horizon: form.horizon,
      mid_year: true,
      values: { wacc: 0.08 },
      revenue_growth: null,
      ebit_margin: null,
    });
    expect(toSaved(startingForm(start()), start())).toBeNull();
  });

  it("brings the same form back", () => {
    let form = setYearly(startingForm(start()), "ebit_margin", 1, 0.3, true);
    form = { ...setSingle(form, "debt", 0), midYear: false };
    expect(fromSaved(toSaved(form, start()), start())).toEqual(form);
    expect(fromSaved(null, start())).toEqual(startingForm(start()));
  });

  it("puts old entries on top of new reports", () => {
    const saved = toSaved(setSingle(startingForm(start()), "wacc", 0.08), start());
    const form = fromSaved(saved, start({ cash: 999 }));
    expect([form.single.wacc, form.single.cash]).toEqual([0.08, 999]);
  });

  it("leaves out empty fields", () => {
    const form = setYearly(
      setSingle(startingForm(start()), "cash", null),
      "revenue_growth",
      0,
      null,
    );
    expect(toSaved(form, start())).toBeNull();
  });
});
