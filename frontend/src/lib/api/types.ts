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

/** Inputs of the DCF model. Rates are fractions, amounts are full units. Null means unknown. */
export interface DcfInputs {
  base_revenue: number;
  revenue_growth: number[]; // one per projected year
  ebit_margin: number[]; // one per projected year
  tax_rate: number;
  depreciation_rate: number;
  capex_rate: number;
  working_capital_rate: number;
  wacc: number;
  terminal_growth: number;
  terminal_depreciation_share: number;
  mid_year: boolean;
  cash: number | null;
  investments: number | null;
  debt: number | null;
  preferred_stock: number | null;
  outside_owners: number | null;
  diluted_shares: number | null;
}

/** One projected year. Capital expenditures and tax are positive numbers. */
export interface ProjectedCashFlow {
  growth: number;
  margin: number;
  revenue: number;
  ebit: number;
  tax: number;
  depreciation: number;
  capex: number;
  working_capital_increase: number;
  free_cash_flow: number;
}

export interface ProjectedYear extends ProjectedCashFlow {
  discount_factor: number;
  present_value: number;
}

export interface Sensitivity {
  waccs: number[];
  terminal_growths: number[];
  values: Array<Array<number | null>>; // [wacc][growth]; null where growth isn't below the WACC
  measure: "value_per_share" | "enterprise_value";
}

export interface DcfResult {
  years: ProjectedYear[];
  terminal_year: ProjectedCashFlow;
  terminal_value: number;
  terminal_discount_factor: number;
  present_value_of_years: number;
  present_value_of_terminal: number;
  terminal_share: number | null;
  terminal_ebitda_multiple: number | null;
  enterprise_value: number;
  equity_value: number | null; // null while an item between the two values is unknown
  value_per_share: number | null;
  sensitivity: Sensitivity;
  notes: Note[];
}

export interface StartingValue {
  value: number | null; // null when the user has to enter it
  kind: "reported" | "history" | "general" | "missing"; // "general" isn't specific to the company
  explanation: string;
  notes: Note[];
  filings: string[]; // keys of CompanyDcfResponse.filings
}

/** Twelve reported months. */
export interface PastYear {
  label: string;
  end: string;
  revenue: number | null;
  growth: number | null;
  ebit: number | null;
  margin: number | null;
  depreciation: number | null;
  capex: number | null;
}

/** The names of the starting values: those of the inputs, with one entry per yearly row. */
export type DcfValueName = Exclude<keyof DcfInputs, "mid_year">;

export interface DcfStart {
  valuation_date: string;
  history: PastYear[];
  default_horizon: number;
  revenue_growth: Record<string, number[]>; // by number of projected years
  values: Record<DcfValueName, StartingValue>;
}

export interface CompanyDcfResponse {
  company: CompanyDetail;
  status: "available" | "no_data" | "not_suitable";
  message: string | null; // why there is no model
  currency: string | null;
  start: DcfStart | null;
  result: DcfResult | null; // with the starting values; null while one is missing
  filings: Record<string, Filing>;
  notes: Note[];
  source: DataSource;
}

export type MultipleId =
  | "ev_revenue"
  | "ev_ebitda"
  | "ev_ebit"
  | "price_earnings"
  | "price_book";

export interface PeersResponse {
  peers: CompanyDetail[];
  message: string | null; // why there are no suggestions
}

/** Prices and debts are the user's own, by ticker. */
export interface CompsRequest {
  peers: string[];
  prices: Record<string, number>;
  debts: Record<string, number>;
}

export interface Multiple {
  value: number | null;
  status: "ok" | "not_meaningful" | "missing";
  reason: string | null;
}

export interface CompsRow {
  ticker: string;
  company: CompanyDetail | null; // null when the ticker isn't known
  problem: string | null; // why there are no figures or no market value
  is_financial: boolean;
  currency: string | null;
  period: string | null;
  period_end: string | null;
  price: {
    value: number | null;
    origin: "market" | "user" | "none";
    as_of: string | null;
    problem: string | null;
  };
  market_cap: number | null;
  enterprise_value: number | null;
  debt: number | null;
  debt_origin: "reported" | "user" | "none";
  revenue: number | null;
  revenue_growth: number | null;
  ebitda: number | null;
  ebitda_margin: number | null;
  net_income: number | null;
  multiples: Partial<Record<MultipleId, Multiple>>; // empty without figures
  notes: Note[];
  source: DataSource | null;
}

/** Of the peers with a meaningful multiple. Low and high are the 25th and 75th percentile. */
export interface MultipleStatistics {
  count: number;
  low: number;
  median: number;
  mean: number;
  high: number;
}

/** Value per share at the peers' low, median and high multiple. */
export interface ImpliedValue {
  low: number | null;
  median: number | null;
  high: number | null;
  median_to_price: number | null;
  reason: string | null;
}

export interface CompsResponse {
  target: CompsRow;
  peers: CompsRow[];
  statistics: Record<MultipleId, MultipleStatistics | null>;
  implied: Partial<Record<MultipleId, ImpliedValue>>; // empty when the company has no figures
  notes: Note[];
}

/** The DCF assumptions that differ from the starting ones. */
export interface SavedDcf {
  valuation_date: string; // of the report the user worked with
  horizon: number;
  mid_year: boolean;
  values: Partial<Record<DcfValueName, number>>;
  revenue_growth: number[] | null; // one per projected year
  ebit_margin: number[] | null;
}

/** Changes to the DCF in fractions: 0.02 means two percentage points more. */
export interface ScenarioShifts {
  growth: number;
  margin: number;
  wacc: number;
  terminal_growth: number;
}

export interface SavedScenarios {
  bear: ScenarioShifts;
  bull: ScenarioShifts;
}

/** What the user saved for a company. Null where nothing is saved. */
export interface SavedResponse {
  dcf: SavedDcf | null;
  comps: CompsRequest | null;
  scenarios: SavedScenarios | null;
  saved_at: Partial<Record<SavedKind, string>>;
}

export type SavedKind = "dcf" | "comps" | "scenarios";
export type ScenarioName = "bear" | "base" | "bull";

export interface Scenario {
  shifts: ScenarioShifts;
  revenue_growth: number[];
  ebit_margin: number[];
  wacc: number;
  terminal_growth: number;
  enterprise_value: number | null;
  value_per_share: number | null;
  to_price: number | null; // 0.1: 10% above the share price
  problem: string | null;
}

/** One way to value the company, as a range of values per share. */
export interface ValuationMethod {
  id: "dcf" | "scenarios" | MultipleId;
  low: number | null;
  middle: number | null; // the DCF's result, or the value at the peers' median
  high: number | null;
  price_position: "below" | "within" | "above" | null;
  reason: string | null; // why there is no range
}

export interface KeyAssumption {
  value: number | null; // null for growth and margin, which have one value per year
  origin: "yours" | StartingValue["kind"];
}

export interface ValuationResponse {
  company: CompanyDetail;
  currency: string | null;
  valuation_date: string | null;
  price: CompsRow["price"];
  methods: ValuationMethod[];
  scenarios: Partial<Record<ScenarioName, Scenario>>; // empty when there is no DCF
  scenarios_are_general: boolean;
  assumptions: Partial<Record<DcfValueName, KeyAssumption>>;
  peers: string[];
  peers_origin: "saved" | "suggested" | "none";
  saved_at: Partial<Record<SavedKind, string>>;
  notes: Note[];
  source: DataSource;
}

export type ResearchTopic =
  | "performance"
  | "changes"
  | "business"
  | "risks"
  | "assumptions"
  | "question";

/** A stored figure inside an answer. The language model only chose which one to show. */
export interface AnswerFigure {
  id: string;
  label: string;
  period: string;
  value: number;
  unit: "currency" | "per_share" | "shares" | "percent" | "multiple";
  page: "financials" | "dcf";
  url: string | null; // the filing, for a figure taken from one
  is_doubtful: boolean;
}

export interface AnswerClaim {
  parts: Array<string | AnswerFigure>;
  quotes: Array<{ text: string; section_title: string }>; // found word for word in the source
}

export interface ResearchAnswer {
  id: number;
  asked_at: string;
  topic: ResearchTopic;
  question: string;
  claims: AnswerClaim[]; // empty when the sources gave no answer
  removed: Record<string, number>; // claims that failed a check, by reason
  left_out: string[];
  report_url: string | null;
  report_period_end: string | null;
  currency: string | null;
  model: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null; // an estimate
}

export interface NotableChange {
  metric_id: string;
  label: string;
  unit: "percent" | "currency" | "shares";
  period: string;
  before_period: string;
  before: number;
  after: number;
  difference: number | null; // a fraction; null when the sign changed
  kind: "points" | "percent";
  threshold: number;
  is_doubtful: boolean;
}

export interface ResearchResponse {
  company: CompanyDetail;
  currency: string | null;
  report: { url: string; filed: string; period_end: string; sections: string[] } | null;
  report_problem: string | null;
  changes: NotableChange[];
  message: string | null;
  answers: ResearchAnswer[]; // newest first
  assistant: { is_configured: boolean; model: string; used: number; limit: number };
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
  public_mode: boolean; // nothing is saved; the assistant and live prices are off
  sec_user_agent_configured: boolean;
  company_directory: CompanyDirectoryStatus;
  market_data: { provider_name: string; is_configured: boolean };
  assistant: { is_configured: boolean; model: string; used: number; limit: number };
}
