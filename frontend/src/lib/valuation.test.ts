import { describe, expect, it } from "vitest";

import type { ValuationMethod, ValuationResponse } from "@/lib/api/types";
import { sameModel } from "@/lib/saved";
import {
  firstAndLast,
  hasRange,
  METHOD_LABELS,
  positionSummary,
  rangeScale,
  type ScenarioForm,
  setShift,
  toScenarios,
} from "@/lib/valuation";

const method = (
  id: ValuationMethod["id"],
  values: [number, number, number] | null,
  price_position: ValuationMethod["price_position"] = null,
): ValuationMethod => ({
  id,
  low: values?.[0] ?? null,
  middle: values?.[1] ?? null,
  high: values?.[2] ?? null,
  price_position,
  reason: values ? null : "No peers.",
});

const response = (methods: ValuationMethod[], price: number | null) =>
  ({ methods, price: { value: price } }) as ValuationResponse;

const FLAT = { growth: 0, margin: 0, wacc: 0, terminal_growth: 0 };
const FORM: ScenarioForm = { bear: { ...FLAT, wacc: 0.01 }, bull: { ...FLAT, wacc: -0.01 } };

describe("the range chart", () => {
  it("covers all ranges and the price", () => {
    const { ticks, percentOf } = rangeScale(
      response([method("dcf", [40, 60, 90]), method("price_book", null)], 180),
    );
    expect(ticks).toEqual([0, 50, 100, 150, 200]);
    expect([0, 50, 200].map(percentOf)).toEqual([0, 25, 100]);
  });

  it("goes below zero for companies whose debt exceeds their value", () => {
    const { ticks, percentOf } = rangeScale(response([method("dcf", [-30, 10, 50])], null));
    expect(ticks[0]).toBeLessThanOrEqual(-30);
    expect(percentOf(-30)).toBeGreaterThanOrEqual(0);
  });

  it("works without any value", () => {
    expect(rangeScale(response([method("dcf", null)], null)).ticks).toEqual([0, 1]);
    expect(hasRange(method("dcf", null))).toBe(false);
  });

  it("has a label for every method", () => {
    expect(Object.values(METHOD_LABELS)).toHaveLength(7);
    expect(METHOD_LABELS.price_earnings).toBe("P / E");
  });

  it("sums up where the price is", () => {
    const values: [number, number, number] = [1, 2, 3];
    expect(
      positionSummary([
        method("dcf", values, "above"),
        method("scenarios", values, "above"),
        method("ev_ebit", values, "within"),
        method("price_book", null),
      ]),
    ).toBe("The share price is within 1 and above 2 of 3 ranges.");
    expect(positionSummary([method("dcf", values, "below")])).toBe(
      "The share price is below 1 of 1 range.",
    );
    expect(positionSummary([method("dcf", values)])).toBeNull();
  });
});

describe("scenarios", () => {
  it("are only calculated when every field makes sense", () => {
    expect(toScenarios(FORM)).toEqual(FORM);
    expect(toScenarios(setShift(FORM, "bear", "growth", null))).toBeNull();
    expect(toScenarios(setShift(FORM, "bull", "margin", 5))).toBeNull();
    expect(toScenarios(setShift(FORM, "bull", "margin", 0.05))?.bull.margin).toBe(0.05);
  });

  it("show a path of rates by its ends", () => {
    const format = (rate: number) => `${rate * 100}%`;
    expect(firstAndLast([0.5, 0.3, 0.25], format)).toBe("50% to 25%");
    expect(firstAndLast([0.5, 0.5], format)).toBe("50%");
  });
});

describe("sameModel", () => {
  it("ignores the order of keys but not of lists", () => {
    expect(sameModel({ a: 1, b: { c: [1, 2], d: 0 } }, { b: { d: 0, c: [1, 2] }, a: 1 })).toBe(
      true,
    );
    expect(sameModel({ c: [1, 2] }, { c: [2, 1] })).toBe(false);
    expect(sameModel(null, {})).toBe(false);
    expect(sameModel(null, null)).toBe(true);
  });
});
