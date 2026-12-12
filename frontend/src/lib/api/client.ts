/**
 * Typed client for the FastAPI backend.
 *
 * - In the browser, requests go to same-origin /api/*, which Next.js forwards to FastAPI.
 * - On the server (Server Components), requests go straight to API_BASE_URL.
 * Errors become ApiError with a message that is safe to show to the user.
 */

import type {
  CompanyDcfResponse,
  CompanyResponse,
  CompsRequest,
  CompsResponse,
  CompanySearchResponse,
  DcfInputs,
  DcfResult,
  FinancialsResponse,
  Frequency,
  PeersResponse,
  ProfileResponse,
  ResearchAnswer,
  ResearchResponse,
  ResearchTopic,
  SavedKind,
  SavedResponse,
  SavedScenarios,
  SystemStatus,
  ValuationResponse,
} from "@/lib/api/types";

const SERVER_API_BASE_URL = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

export const API_UNREACHABLE_MESSAGE =
  "Can't reach the API server. Is the backend running (make dev-backend)?";

export class ApiError extends Error {
  /** HTTP status, or null when the server could not be reached at all. */
  readonly status: number | null;

  constructor(message: string, status: number | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function isAbortError(error: unknown): boolean {
  return (error as { name?: unknown } | null)?.name === "AbortError";
}

export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

function resolveUrl(path: string): string {
  return typeof window === "undefined" ? `${SERVER_API_BASE_URL}${path}` : path;
}

async function readErrorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    const detail = (body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail; // FastAPI's {"detail": "..."} shape
  } catch {
    // Not JSON. For a 5xx that usually means the Next.js proxy couldn't reach FastAPI.
  }
  return response.status >= 500
    ? API_UNREACHABLE_MESSAGE
    : `The request failed (HTTP ${response.status}).`;
}

function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { headers: { Accept: "application/json" }, signal });
}

function apiPost<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const headers = { Accept: "application/json", "Content-Type": "application/json" };
  return request<T>(path, { method: "POST", headers, body: JSON.stringify(body), signal });
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(resolveUrl(path), init);
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError(API_UNREACHABLE_MESSAGE, null);
  }
  if (!response.ok) {
    throw new ApiError(await readErrorMessage(response), response.status);
  }
  if (response.status === 204) return null as T; // no content
  return (await response.json()) as T;
}

export function searchCompanies(
  query: string,
  { limit = 8, signal }: { limit?: number; signal?: AbortSignal } = {},
): Promise<CompanySearchResponse> {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  return apiGet<CompanySearchResponse>(`/api/companies/search?${params}`, signal);
}

/** Like apiGet, but returns null when no company has this ticker (HTTP 404). */
function getForTicker<T>(ticker: string, path = ""): Promise<T | null> {
  return nullIfNotFound(apiGet<T>(`/api/companies/${encodeURIComponent(ticker)}${path}`));
}

async function nullIfNotFound<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

export function getCompany(ticker: string): Promise<CompanyResponse | null> {
  return getForTicker<CompanyResponse>(ticker);
}

/** Sector and industry. */
export function getProfile(ticker: string): Promise<ProfileResponse | null> {
  return getForTicker<ProfileResponse>(ticker, "/profile");
}

/** The latest periods; `periods` is how many (the API's default is 10 years or 12 quarters). */
export function getFinancials(
  ticker: string,
  { frequency = "annual", periods }: { frequency?: Frequency; periods?: number } = {},
): Promise<FinancialsResponse | null> {
  const params = new URLSearchParams({ frequency });
  if (periods !== undefined) params.set("periods", String(periods));
  return getForTicker<FinancialsResponse>(ticker, `/financials?${params}`);
}

/** Starting assumptions for a DCF, and the valuation they lead to. */
export function getCompanyDcf(ticker: string): Promise<CompanyDcfResponse | null> {
  return getForTicker<CompanyDcfResponse>(ticker, "/dcf");
}

/** The model itself runs in the backend, so that there is only one, tested, implementation. */
export function calculateDcf(inputs: DcfInputs, signal?: AbortSignal): Promise<DcfResult> {
  return apiPost<DcfResult>("/api/valuation/dcf", inputs, signal);
}

/** Companies that the market data source considers similar. */
export function getPeers(ticker: string): Promise<PeersResponse | null> {
  return getForTicker<PeersResponse>(ticker, "/peers");
}

/** A company next to its peers, or null when no company has this ticker. */
export function compareCompanies(
  ticker: string,
  request: CompsRequest,
  signal?: AbortSignal,
): Promise<CompsResponse | null> {
  const path = `/api/companies/${encodeURIComponent(ticker)}/comps`;
  return nullIfNotFound(apiPost<CompsResponse>(path, request, signal));
}

/** DCF, scenarios and peer multiples together. `scenarios` are tried out without saving them. */
export function getValuation(
  ticker: string,
  scenarios: SavedScenarios | null = null,
  signal?: AbortSignal,
): Promise<ValuationResponse | null> {
  const path = `/api/companies/${encodeURIComponent(ticker)}/valuation`;
  return nullIfNotFound(apiPost<ValuationResponse>(path, { scenarios }, signal));
}

/** What the user saved for this company earlier. */
export function getSaved(ticker: string): Promise<SavedResponse | null> {
  return getForTicker<SavedResponse>(ticker, "/saved");
}

/** Saves the user's entries, or removes what was saved when `model` is null. */
export function saveModel(
  ticker: string,
  kind: SavedKind,
  model: SavedResponse[SavedKind],
): Promise<SavedResponse> {
  const path = `/api/companies/${encodeURIComponent(ticker)}/saved/${kind}`;
  const headers = { Accept: "application/json", "Content-Type": "application/json" };
  return request<SavedResponse>(
    path,
    model === null
      ? { method: "DELETE", headers }
      : { method: "PUT", headers, body: JSON.stringify(model) },
  );
}

/** Notable changes, the annual report and earlier answers. Costs nothing. */
export function getResearch(ticker: string): Promise<ResearchResponse | null> {
  return getForTicker<ResearchResponse>(ticker, "/research");
}

/** Asks the assistant. Every call is billed to the owner of the API key. */
export function askAssistant(
  ticker: string,
  topic: ResearchTopic,
  question = "",
): Promise<ResearchAnswer> {
  const path = `/api/companies/${encodeURIComponent(ticker)}/research`;
  return apiPost<ResearchAnswer>(path, { topic, question });
}

export async function deleteAnswer(ticker: string, id: number): Promise<void> {
  const path = `/api/companies/${encodeURIComponent(ticker)}/research/${id}`;
  await request<null>(path, { method: "DELETE" });
}

export function getSystemStatus(signal?: AbortSignal): Promise<SystemStatus> {
  return apiGet<SystemStatus>("/api/status", signal);
}
