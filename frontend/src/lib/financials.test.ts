import { describe, expect, it } from "vitest";

import type { Figure, FinancialsResponse, Metric, Note, Ratio } from "@/lib/api/types";
import {
  buildRowGroups,
  isRestated,
  moveSelection,
  needsCaution,
  parseView,
  periodText,
  rowValues,
  tableScales,
  viewHref,
} from "@/lib/financials";

function figure(value: number | null, changes: Partial<Figure> = {}): Figure {
  return {
    value,
    parts: [],
    formula: null,
    notes: [],
    others: [],
    restated_from: null,
    missing_reason: value === null ? "Not reported." : null,
    ...changes,
  };
}

function metric(id: string, values: Array<number | null>, unit: Metric["unit"] = "currency"): Metric {
  return {
    id,
    label: id,
    statement: "income_statement",
    unit,
    definition: "",
    values: values.map((value) => figure(value)),
  };
}

function ratio(id: string, values: Array<number | null>): Ratio {
  return {
    id,
    label: id,
    unit: "percent",
    meaning: "",
    formula: "",
    values: values.map((value) => ({ value, inputs: [], notes: [], missing_reason: null })),
  };
}

function response(metrics: Metric[], ratios: Ratio[] = []): FinancialsResponse {
  return { metrics, ratios } as unknown as FinancialsResponse;
}

describe("buildRowGroups", () => {
  it("puts margins and growth below the line they belong to", () => {
    const groups = buildRowGroups(
      response(
        [metric("cash", [1]), metric("net_income", [1]), metric("revenue", [1])],
        [ratio("net_margin", [0.1]), ratio("revenue_growth", [0.2])],
      ),
    );
    expect(groups.map((group) => [group.title, group.rows.map((row) => row.id)])).toEqual([
      ["Income statement", ["revenue", "revenue_growth", "net_income", "net_margin"]],
      ["Balance sheet", ["cash"]],
    ]);
  });

  it("says that quarterly returns cover four quarters", () => {
    const data = response([], [ratio("return_on_equity", [0.2])]);
    expect(buildRowGroups(data)[0].title).toBe("Returns and leverage");
    expect(buildRowGroups({ ...data, frequency: "quarterly" })[0].title).toMatch(/last four/);
  });

  it("still shows a metric it doesn't know", () => {
    const groups = buildRowGroups(response([metric("revenue", [1]), metric("goodwill", [2])]));
    expect(groups.at(-1)).toMatchObject({ title: "Other", rows: [{ id: "goodwill" }] });
  });

  it("keeps the values of both kinds of rows", () => {
    const [group] = buildRowGroups(
      response([metric("revenue", [7])], [ratio("revenue_growth", [0.2])]),
    );
    expect(group.rows.map((row) => rowValues(row)[0].value)).toEqual([7, 0.2]);
  });
});

describe("tableScales", () => {
  it("scales money and shares separately", () => {
    const scales = tableScales(
      response([
        metric("revenue", [50_000_000_000, null]),
        metric("shares_outstanding", [912_345_678], "shares"),
      ]),
    );
    expect(scales.money.digits).toBe(0);
    expect(scales.shares.digits).toBe(1);
  });
});

describe("markers", () => {
  const caution: Note = { level: "caution", text: "Check this." };
  const info: Note = { level: "info", text: "Just so you know." };

  it("marks a figure only for cautions, not for plain notes", () => {
    expect(needsCaution(figure(1, { notes: [info] }))).toBe(false);
    expect(needsCaution(figure(1, { notes: [info, caution] }))).toBe(true);
  });

  it("recognizes restated figures; calculated ones never are", () => {
    expect(isRestated(figure(1))).toBe(false);
    expect(isRestated(figure(1, { restated_from: { value: 2, filing: "x" } }))).toBe(true);
    expect(isRestated({ value: 1, inputs: [], notes: [], missing_reason: null })).toBe(false);
  });
});

describe("moveSelection", () => {
  const rows = ["revenue", "net_income", "cash"];
  const middle = { rowId: "net_income", column: 1 };
  const move = (key: string, from = middle) => moveSelection(from, key, rows, 3);

  it("moves one cell with the arrow keys", () => {
    expect(move("ArrowLeft")).toEqual({ rowId: "net_income", column: 0 });
    expect(move("ArrowRight")).toEqual({ rowId: "net_income", column: 2 });
    expect(move("ArrowUp")).toEqual({ rowId: "revenue", column: 1 });
    expect(move("ArrowDown")).toEqual({ rowId: "cash", column: 1 });
  });

  it("jumps to the oldest and newest period", () => {
    expect(move("Home")).toEqual({ rowId: "net_income", column: 0 });
    expect(move("End")).toEqual({ rowId: "net_income", column: 2 });
  });

  it("stops at the edges", () => {
    const corner = { rowId: "revenue", column: 0 };
    expect(move("ArrowUp", corner)).toEqual(corner);
    expect(move("ArrowLeft", corner)).toEqual(corner);
  });

  it("ignores every other key", () => {
    expect(move("Enter")).toBeNull();
    expect(move("a")).toBeNull();
  });
});

describe("the view in the URL", () => {
  it("shows recent years unless the URL says otherwise", () => {
    expect(parseView({})).toEqual({ frequency: "annual", all: false });
    expect(parseView({ view: "nonsense", periods: "12" })).toEqual({
      frequency: "annual",
      all: false,
    });
  });

  it("survives the round trip through a link", () => {
    for (const view of [
      { frequency: "annual", all: false },
      { frequency: "annual", all: true },
      { frequency: "quarterly", all: false },
      { frequency: "quarterly", all: true },
    ] as const) {
      const url = new URL(viewHref("/companies/AAPL/financials", view), "http://localhost");
      expect(url.pathname).toBe("/companies/AAPL/financials");
      expect(parseView(Object.fromEntries(url.searchParams))).toEqual(view);
    }
  });

  it("keeps the usual view's link short", () => {
    expect(viewHref("/x", { frequency: "annual", all: false })).toBe("/x");
  });
});

describe("periodText", () => {
  const quarter = {
    key: "Q",
    label: "Q2 FY2025",
    start: "2025-04-01",
    end: "2025-06-30",
    fiscal_year: 2025,
    quarter: 2,
  };
  const rowOf = (id: string) => buildRowGroups(response([], [ratio(id, [1])]))[0].rows[0];

  it("names the day of a balance and the time span of income", () => {
    expect(periodText(rowOf("debt_to_equity"), quarter)).toBe("At Jun 30, 2025");
    expect(periodText(rowOf("net_margin"), quarter)).toBe("Apr 1, 2025 to Jun 30, 2025");
  });

  it("says that a quarterly return covers a year", () => {
    expect(periodText(rowOf("return_on_equity"), quarter)).toBe("Four quarters to Jun 30, 2025");
    expect(periodText(rowOf("return_on_equity"), { ...quarter, quarter: null })).toMatch(/ to /);
  });
});
