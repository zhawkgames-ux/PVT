import { describe, expect, it } from "vitest";

import { addRecent, MAX_RECENT, parseRecent, type RecentCompany } from "@/lib/recent-companies";

function entry(ticker: string, viewedAt = "2026-12-11T12:00:00Z"): RecentCompany {
  return { ticker, name: `${ticker} Corp.`, isMock: false, viewedAt };
}

describe("addRecent", () => {
  it("puts the newest entry first", () => {
    const list = addRecent([entry("AAPL"), entry("MSFT")], entry("NVDA"));
    expect(list.map((item) => item.ticker)).toEqual(["NVDA", "AAPL", "MSFT"]);
  });

  it("moves a company that is already listed to the front instead of duplicating it", () => {
    const list = addRecent([entry("AAPL"), entry("MSFT")], entry("MSFT", "2026-12-11T13:00:00Z"));
    expect(list.map((item) => item.ticker)).toEqual(["MSFT", "AAPL"]);
    expect(list[0].viewedAt).toBe("2026-12-11T13:00:00Z");
  });

  it("keeps at most `max` entries", () => {
    const full = Array.from({ length: MAX_RECENT }, (_, index) => entry(`T${index}`));
    const list = addRecent(full, entry("NEW"));
    expect(list).toHaveLength(MAX_RECENT);
    expect(list[0].ticker).toBe("NEW");
    expect(list.some((item) => item.ticker === `T${MAX_RECENT - 1}`)).toBe(false);
  });

  it("does not modify the list it is given", () => {
    const original = [entry("AAPL")];
    addRecent(original, entry("MSFT"));
    expect(original.map((item) => item.ticker)).toEqual(["AAPL"]);
  });
});

describe("parseRecent", () => {
  it("round-trips a saved list", () => {
    const list = [entry("AAPL"), { ...entry("DEMO1"), isMock: true }];
    expect(parseRecent(JSON.stringify(list))).toEqual(list);
  });

  it("returns an empty list for missing, corrupted or unexpected data", () => {
    expect(parseRecent(null)).toEqual([]);
    expect(parseRecent("")).toEqual([]);
    expect(parseRecent("{not json")).toEqual([]);
    expect(parseRecent('{"ticker":"AAPL"}')).toEqual([]);
  });

  it("drops malformed entries and keeps the valid ones", () => {
    const raw = JSON.stringify([entry("AAPL"), { ticker: "MSFT" }, null, "NVDA", entry("KO")]);
    expect(parseRecent(raw).map((item) => item.ticker)).toEqual(["AAPL", "KO"]);
  });

  it("caps an oversized stored list", () => {
    const raw = JSON.stringify(Array.from({ length: 20 }, (_, index) => entry(`T${index}`)));
    expect(parseRecent(raw)).toHaveLength(MAX_RECENT);
  });
});
