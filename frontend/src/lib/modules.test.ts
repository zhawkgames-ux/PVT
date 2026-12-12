import { describe, expect, it } from "vitest";

import { COMPANY_MODULES, companyHref } from "@/lib/modules";

describe("companyHref", () => {
  const dcf = COMPANY_MODULES.find((module) => module.id === "dcf");
  const overview = COMPANY_MODULES.find((module) => module.id === "overview");

  it("links to the overview by default", () => {
    expect(companyHref("AAPL")).toBe("/companies/AAPL");
    expect(companyHref("AAPL", overview)).toBe("/companies/AAPL");
  });

  it("links to a module's own segment", () => {
    expect(companyHref("AAPL", dcf)).toBe("/companies/AAPL/dcf");
  });

  it("encodes characters that are not safe in a path segment", () => {
    expect(companyHref("BRK/B")).toBe("/companies/BRK%2FB");
  });
});

describe("COMPANY_MODULES", () => {
  it("has unique ids and URL segments", () => {
    const ids = COMPANY_MODULES.map((module) => module.id);
    const segments = COMPANY_MODULES.map((module) => module.segment);
    expect(new Set(ids).size).toBe(ids.length);
    expect(new Set(segments).size).toBe(segments.length);
  });

  it("starts with the overview, the only module served at the company's root URL", () => {
    expect(COMPANY_MODULES[0].id).toBe("overview");
    expect(COMPANY_MODULES.filter((module) => module.segment === "")).toHaveLength(1);
  });

  it("lists modules in roadmap order", () => {
    const phases = COMPANY_MODULES.map((module) => module.phase);
    expect(phases).toEqual([...phases].sort((a, b) => a - b));
  });
});
