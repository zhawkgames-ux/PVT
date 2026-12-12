/**
 * Analysis modules of a company workspace: the single source of truth for the company tabs and
 * the dashboard's module overview. A module becomes `available` in the roadmap phase that
 * builds it (docs/ROADMAP.md).
 */

export type CompanyModuleId =
  | "overview"
  | "financials"
  | "dcf"
  | "comps"
  | "valuation"
  | "research";

export interface CompanyModule {
  id: CompanyModuleId;
  label: string;
  description: string;
  phase: number;
  available: boolean;
  /** URL segment under /companies/[ticker]; "" for the overview page itself. */
  segment: string;
}

export const COMPANY_MODULES: readonly CompanyModule[] = [
  {
    id: "overview",
    label: "Overview",
    description: "Company identity, listing and links to its SEC filings.",
    phase: 1,
    available: true,
    segment: "",
  },
  {
    id: "financials",
    label: "Financials",
    description: "Up to 20 years of figures from SEC filings, each traceable to its source.",
    phase: 2,
    available: true,
    segment: "financials",
  },
  {
    id: "dcf",
    label: "DCF",
    description: "Editable discounted cash flow model with a sensitivity table.",
    phase: 3,
    available: false,
    segment: "dcf",
  },
  {
    id: "comps",
    label: "Comps",
    description: "Trading multiples of peer companies applied to the target.",
    phase: 4,
    available: false,
    segment: "comps",
  },
  {
    id: "valuation",
    label: "Valuation",
    description: "DCF and comps combined: value ranges and bull/base/bear scenarios.",
    phase: 5,
    available: false,
    segment: "valuation",
  },
  {
    id: "research",
    label: "Research",
    description: "AI assistant that explains the data and cites a source for every claim.",
    phase: 6,
    available: false,
    segment: "research",
  },
];

export function companyHref(ticker: string, module?: CompanyModule): string {
  const base = `/companies/${encodeURIComponent(ticker)}`;
  return module?.segment ? `${base}/${module.segment}` : base;
}
