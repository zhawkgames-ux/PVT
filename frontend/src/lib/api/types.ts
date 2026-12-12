/**
 * TypeScript mirror of the backend's response models (backend/app/schemas).
 * Keep the two in sync. The live contract is browsable at /api/docs.
 */

/** Provenance included in every data response. Check it before trusting a value. */
export interface DataSource {
  provider_id: string; // "sec_edgar" | "mock" | ...
  provider_name: string;
  is_mock: boolean; // fictional demo data
  retrieved_at: string | null; // ISO timestamp (UTC); null for mock data
  is_stale: boolean; // cached data older than its refresh window
  notice: string | null; // caveat to display next to the data
  dataset_url: string | null;
  provider_url: string | null;
}

export type MatchType =
  | "ticker_exact"
  | "ticker_prefix"
  | "name_prefix"
  | "name_word_prefix"
  | "name_contains";

export interface CompanySummary {
  ticker: string;
  name: string;
  cik: string | null; // 10-digit SEC Central Index Key; null for mock companies
  exchange: string | null;
}

export interface CompanySearchResult extends CompanySummary {
  match_type: MatchType;
}

export interface CompanySearchResponse {
  query: string;
  results: CompanySearchResult[];
  source: DataSource;
}

export interface CompanyDetail extends CompanySummary {
  edgar_url: string | null;
}

export interface CompanyResponse {
  company: CompanyDetail;
  source: DataSource;
}

/** What kind of business a company is. Null means that the source doesn't say. */
export interface CompanyProfile {
  sector: string | null; // the SEC's industry group, not a GICS sector
  industry: string | null; // description of the SIC code
  sic_code: string | null;
}

export interface ProfileResponse {
  ticker: string;
  profile: CompanyProfile;
  source: DataSource;
}

/** "caution" means a figure may be incomplete or not comparable. */
export interface Note {
  level: "info" | "caution";
  text: string;
}

export type Frequency = "annual" | "quarterly";

export interface Period {
  key: string; // unique; labels can repeat when a company changes its fiscal year
  label: string; // "FY2025", "Q3 FY2026"
  start: string; // ISO date
  end: string;
  fiscal_year: number;
  quarter: number | null;
}

export interface Filing {
  form: string; // "10-K"
  filed: string; // ISO date
  url: string | null; // null for mock data
}

/** One number exactly as filed. */
export interface Fact {
  tag: string;
  value: number;
  start: string | null; // null for an amount at a point in time, such as cash
  end: string;
  filing: string; // key of FinancialsResponse.filings
}

export interface FigurePart extends Fact {
  sign: 1 | -1;
}

export interface Figure {
  value: number | null; // null when missing, never zero as a stand-in
  parts: FigurePart[];
  formula: string | null; // null when the figure is in the report as is
  notes: Note[];
  others: Fact[]; // related facts that were left out
  restated_from: { value: number; filing: string } | null;
  missing_reason: string | null;
}

export interface Metric {
  id: string;
  label: string;
  statement: "income_statement" | "cash_flow" | "balance_sheet" | "shares";
  unit: "currency" | "shares";
  definition: string;
  values: Figure[]; // one per period, in the same order
}

/** An amount that went into a ratio, such as "Average total debt". */
export interface RatioInput {
  metric: string; // id of the metric it comes from
  label: string;
  value: number | null;
}

export interface RatioValue {
  value: number | null;
  inputs: RatioInput[];
  notes: Note[];
  missing_reason: string | null;
}

export interface Ratio {
  id: string;
  label: string;
  unit: "currency" | "percent" | "multiple"; // percentages are fractions: 0.25 means 25%
  meaning: string;
  formula: string;
  values: RatioValue[];
}

export interface FinancialsResponse {
  company: CompanyDetail;
  frequency: Frequency;
  status: "available" | "no_data" | "ifrs_only" | "no_reports";
  message: string | null; // why there are no figures
  currency: string | null; // the company's reporting currency; nothing is converted
  periods: Period[]; // oldest first
  total_periods: number; // including ones that were not returned
  metrics: Metric[];
  ratios: Ratio[];
  filings: Record<string, Filing>; // by accession number
  notes: Note[]; // about the company's data as a whole
  source: DataSource;
}

export interface ExchangeCount {
  exchange: string;
  tickers: number;
}

export interface CompanyDirectoryStatus {
  source: DataSource;
  ticker_count: number;
  company_count: number;
  exchanges: ExchangeCount[];
  auto_refresh_enabled: boolean;
  max_age_hours: number;
  last_error: string | null;
}

export interface SystemStatus {
  status: "ok";
  version: string;
  environment: string;
  data_provider: "sec" | "mock";
  sec_user_agent_configured: boolean;
  company_directory: CompanyDirectoryStatus;
}
