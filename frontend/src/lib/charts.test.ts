import { describe, expect, it } from "vitest";

import type { FinancialsResponse, Note } from "@/lib/api/types";
import { buildCharts, type FinancialChart, isIsolated, roundTicks, shortPeriod } from "@/lib/charts";

const CAUTION: Note = { level: "caution", text: "Doubtful." };

function row(id: string, values: Array<number | null>, doubtful: number[] = []) {
  return {
    id,
    label: id,
    values: values.map((value, index) => ({
      value,
      notes: doubtful.includes(index) ? [CAUTION] : [],
      missing_reason: value === null ? "Banks don't report it." : null,
    })),
  };
}

function charts(
  metrics: ReturnType<typeof row>[],
  ratios: ReturnType<typeof row>[] = [],
): Record<string, FinancialChart> {
  const count = (metrics[0] ?? ratios[0]).values.length;
  const periods = Array.from({ length: count }, (_, i) => ({
    key: `FY-${2023 + i}`,
    label: `FY${2023 + i}`,
  }));
  const data = { metrics, ratios, periods, frequency: "annual" } as unknown as FinancialsResponse;
  return Object.fromEntries(buildCharts(data).map((chart) => [chart.id, chart]));
}

describe("buildCharts", () => {
  it("takes the values as they are, losses included", () => {
    const { earnings } = charts([row("net_income", [5, -3])], [row("free_cash_flow", [4, 2])]);
    expect(earnings.points.map((point) => point.values)).toEqual([
      { free_cash_flow: 4, net_income: 5 },
      { free_cash_flow: 2, net_income: -3 },
    ]);
    expect(earnings.notes).toEqual([]);
  });

  it("keeps a missing value missing and says so, unlike a real zero", () => {
    const { cash_and_debt } = charts([row("cash", [1, 2, 3]), row("debt", [0, null, 7])]);
    expect(cash_and_debt.points.map((point) => point.values.debt)).toEqual([0, null, 7]);
    expect(cash_and_debt.notes).toEqual([
      { tone: "info", text: "debt: not available for 1 of 3 years." },
    ]);
  });

  it("leaves out a series without values and gives the reason (free cash flow of a bank)", () => {
    const { earnings } = charts([row("net_income", [5])], [row("free_cash_flow", [null])]);
    expect(earnings.series.map(({ id, color }) => [id, color])).toEqual([["net_income", 2]]);
    expect(earnings.notes[0].text).toBe("free_cash_flow: not available. Banks don't report it.");
  });

  it("has an empty chart with a reason when nothing is known (a company without revenue)", () => {
    const { revenue } = charts([row("revenue", [null, null])]);
    expect(revenue.series).toEqual([]);
    expect(revenue.notes).toHaveLength(1);
  });

  it("marks doubtful values", () => {
    const { cash_and_debt } = charts([row("cash", [1, 2]), row("debt", [3, 4], [1])]);
    expect(cash_and_debt.points.map((point) => point.cautions)).toEqual([[], ["debt"]]);
    expect(cash_and_debt.notes).toEqual([
      { tone: "caution", text: "debt: read 1 of 2 figures with caution." },
    ]);
  });
});

describe("a long history", () => {
  const many = Array.from({ length: 31 }, (_, i) => i + 1);

  it("turns pairs of columns into lines, which stay readable", () => {
    const { cash_and_debt } = charts([row("cash", many), row("debt", many)]);
    expect(cash_and_debt.kind).toBe("lines");
  });

  it("keeps single columns", () => {
    expect(charts([row("revenue", many)]).revenue.kind).toBe("columns");
  });
});

describe("roundTicks", () => {
  it.each([
    [[480], [0, 200, 400, 600]],
    [[0.27, 0.34], [0, 0.1, 0.2, 0.3, 0.4]],
    [[-4, 12], [-5, 0, 5, 10, 15]],
    [[-3, -8], [-8, -6, -4, -2, 0]],
    [[null, 0], [0, 1]],
    [[], [0, 1]],
  ])("%j -> %j", (values, expected) => {
    expect(roundTicks(values)).toEqual(expected);
  });
});

describe("isIsolated", () => {
  it("finds points that a line can't connect", () => {
    const { margins } = charts([], [row("net_margin", [0.1, null, 0.2, 0.3])]);
    expect([0, 1, 2, 3].map((i) => isIsolated(margins.points, i, "net_margin"))).toEqual([
      true,
      false,
      false,
      false,
    ]);
  });
});

describe("shortPeriod", () => {
  it.each([
    ["FY2025", "2025"],
    ["Q3 FY2026", "Q3 ’26"],
  ])("%s -> %s", (label, expected) => expect(shortPeriod(label)).toBe(expected));
});
