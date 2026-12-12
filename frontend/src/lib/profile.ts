import type { CompanyProfile } from "@/lib/api/types";

/** Explanations shown under a company's sector and industry, also when one is missing. */

export function sectorHint({ sector }: CompanyProfile, isMock: boolean): string {
  if (isMock) return "Fictional";
  return sector
    ? "The SEC's own industry group. Other websites use GICS sectors, which can differ"
    : "The SEC hasn't put this company in an industry group";
}

export function industryHint({ industry, sic_code }: CompanyProfile, isMock: boolean): string {
  if (isMock) return "Fictional";
  if (!industry || !sic_code) {
    return "The SEC lists no industry code. That is normal for funds and some foreign companies";
  }
  const unspecific = /\bNEC$/.test(industry) ? ". NEC means “not elsewhere classified”" : "";
  return `SIC code ${sic_code}${unspecific}`;
}
