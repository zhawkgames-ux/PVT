import { describe, expect, it } from "vitest";

import { industryHint, sectorHint } from "@/lib/profile";

const apple = { sector: "Technology", industry: "Electronic Computers", sic_code: "3571" };
const fund = { sector: null, industry: null, sic_code: null };

describe("hints about sector and industry", () => {
  it("names the SIC code", () => {
    expect(industryHint(apple, false)).toBe("SIC code 3571");
  });

  it("spells out the abbreviation NEC, but only as a word", () => {
    const visa = { ...apple, industry: "Services-Business Services, NEC", sic_code: "7389" };
    expect(industryHint(visa, false)).toContain("not elsewhere classified");
    expect(industryHint({ ...apple, industry: "CONNEC" }, false)).toBe("SIC code 3571");
  });

  it("warns that the sector isn't a GICS sector", () => {
    expect(sectorHint(apple, false)).toContain("GICS");
  });

  it("says why something is missing", () => {
    expect(sectorHint(fund, false)).toContain("hasn't");
    expect(industryHint(fund, false)).toContain("no industry code");
  });

  it("never presents mock data as the SEC's", () => {
    expect([sectorHint(apple, true), industryHint(apple, true)]).toEqual(["Fictional", "Fictional"]);
  });
});
