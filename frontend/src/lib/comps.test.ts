import { describe, expect, it } from "vitest";

import type { CompsResponse, CompsRow } from "@/lib/api/types";
import {
  addPeer,
  type CompsForm,
  distanceText,
  leftOut,
  MOST_PEERS,
  multipleText,
  needsDebt,
  parsePeers,
  peersHref,
  removePeer,
  setEntry,
  toRequest,
} from "@/lib/comps";

const FORM: CompsForm = { peers: ["MSFT", "BRK-B"], prices: {}, debts: {} };

describe("peers in the address", () => {
  it("tells no peers from none chosen yet", () => {
    expect(parsePeers(undefined)).toBeNull();
    expect(parsePeers("")).toEqual([]);
  });

  it("cleans up and limits what it finds", () => {
    expect(parsePeers(" msft,GOOGL,,MSFT ")).toEqual(["MSFT", "GOOGL"]);
    expect(parsePeers(["A", "B,C"])).toEqual(["A", "B", "C"]);
    const many = Array.from({ length: 20 }, (_, index) => `T${index}`).join(",");
    expect(parsePeers(many)).toHaveLength(MOST_PEERS);
  });

  it("survives a round trip", () => {
    const href = peersHref("/companies/AAPL/comps", FORM.peers);
    expect(parsePeers(new URL(href, "http://x").searchParams.get("peers")!)).toEqual(FORM.peers);
  });
});

describe("the form", () => {
  it("adds a peer once, and never the company itself", () => {
    expect(addPeer(FORM, "IBM", "AAPL").peers).toEqual(["MSFT", "BRK-B", "IBM"]);
    expect(addPeer(FORM, "MSFT", "AAPL")).toBe(FORM);
    expect(addPeer(FORM, "AAPL", "AAPL")).toBe(FORM);
    expect(removePeer(FORM, "MSFT").peers).toEqual(["BRK-B"]);
  });

  it("sends only usable entries of companies in the table", () => {
    let form = setEntry(FORM, "prices", "AAPL", 200);
    form = setEntry(form, "prices", "MSFT", null);
    form = setEntry(form, "prices", "BRK-B", 0);
    form = setEntry(form, "prices", "GONE", 5);
    form = setEntry(form, "debts", "MSFT", 0);
    expect(toRequest(form, "AAPL")).toEqual({
      peers: ["MSFT", "BRK-B"],
      prices: { AAPL: 200 },
      debts: { MSFT: 0 },
    });
    expect(setEntry(form, "prices", "AAPL", undefined).prices).not.toHaveProperty("AAPL");
  });
});

describe("the table", () => {
  const row = (changes: Partial<CompsRow>) =>
    ({ ticker: "X", period: "FY2025", is_financial: false, multiples: {}, ...changes }) as CompsRow;

  it("shows why there is no multiple", () => {
    const multiples = {
      ev_revenue: { value: 2.345, status: "ok", reason: null },
      ev_ebit: { value: null, status: "not_meaningful", reason: "A loss." },
      ev_ebitda: { value: null, status: "missing", reason: "Unknown." },
    } as const;
    expect(multipleText(row({ multiples }), "ev_revenue")).toBe("2.3x");
    expect(multipleText(row({ multiples }), "ev_ebit")).toBe("NM");
    expect(multipleText(row({ multiples }), "ev_ebitda")).toBe("—");
    expect(multipleText(row({}), "price_book")).toBe("—");
  });

  it("asks for debt only where it helps", () => {
    expect(needsDebt(row({ debt_origin: "none" }))).toBe(true);
    expect(needsDebt(row({ debt_origin: "user" }))).toBe(true);
    expect(needsDebt(row({ debt_origin: "reported" }))).toBe(false);
    expect(needsDebt(row({ debt_origin: "none", is_financial: true }))).toBe(false);
    expect(needsDebt(row({ debt_origin: "none", period: null }))).toBe(false);
  });

  it("names peers that were left out", () => {
    const response = { peers: [row({ ticker: "GOOGL" })] } as CompsResponse;
    expect(leftOut(["GOOGL", "GOOG"], response)).toEqual(["GOOG"]);
  });

  it("writes distances with a sign", () => {
    expect([0.123, -0.3, 0.001, null].map(distanceText)).toEqual(["+12%", "−30%", "0%", "—"]);
  });
});
