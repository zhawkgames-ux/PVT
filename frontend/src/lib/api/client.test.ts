import { afterEach, describe, expect, it, vi } from "vitest";

import {
  API_UNREACHABLE_MESSAGE,
  ApiError,
  getCompany,
  getFinancials,
  searchCompanies,
} from "@/lib/api/client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubFetch(result: Response | Error) {
  const fetchMock = vi.fn(() =>
    result instanceof Error ? Promise.reject(result) : Promise.resolve(result),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function requestedUrl(fetchMock: ReturnType<typeof stubFetch>): URL {
  const call = fetchMock.mock.calls[0] as unknown[];
  return new URL(String(call[0]));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("searchCompanies", () => {
  it("sends the query and limit, and returns the response body", async () => {
    const body = { query: "apple inc", results: [] };
    const fetchMock = stubFetch(jsonResponse(body));

    await expect(searchCompanies("apple inc", { limit: 5 })).resolves.toEqual(body);

    const url = requestedUrl(fetchMock);
    expect(url.pathname).toBe("/api/companies/search");
    expect(url.searchParams.get("q")).toBe("apple inc");
    expect(url.searchParams.get("limit")).toBe("5");
  });

  it("turns FastAPI's error detail into an ApiError carrying that message", async () => {
    stubFetch(jsonResponse({ detail: "Query must not be empty." }, 422));

    const failure = searchCompanies("x");
    await expect(failure).rejects.toBeInstanceOf(ApiError);
    await expect(failure).rejects.toMatchObject({
      status: 422,
      message: "Query must not be empty.",
    });
  });

  it("reports an unreachable API when the request itself fails", async () => {
    stubFetch(new TypeError("fetch failed"));

    await expect(searchCompanies("x")).rejects.toMatchObject({
      status: null,
      message: API_UNREACHABLE_MESSAGE,
    });
  });

  it("treats a 5xx without a JSON body (the dev proxy failing) as an unreachable API", async () => {
    stubFetch(new Response("Internal Server Error", { status: 500 }));

    await expect(searchCompanies("x")).rejects.toMatchObject({
      status: 500,
      message: API_UNREACHABLE_MESSAGE,
    });
  });

  it("passes aborts through unchanged so callers can ignore them", async () => {
    const abort = new DOMException("The operation was aborted.", "AbortError");
    stubFetch(abort);

    await expect(searchCompanies("x")).rejects.toBe(abort);
  });
});

describe("getCompany", () => {
  it("returns null for an unknown ticker", async () => {
    stubFetch(jsonResponse({ detail: "No company with ticker 'ZZZZ'." }, 404));

    await expect(getCompany("ZZZZ")).resolves.toBeNull();
  });

  it("encodes the ticker into the path", async () => {
    const fetchMock = stubFetch(jsonResponse({ detail: "Not found" }, 404));

    await getCompany("BRK/B");

    expect(requestedUrl(fetchMock).pathname).toBe("/api/companies/BRK%2FB");
  });

  it("throws other failures as ApiError", async () => {
    stubFetch(jsonResponse({ detail: "The SEC returned HTTP 503." }, 503));

    await expect(getCompany("AAPL")).rejects.toMatchObject({
      status: 503,
      message: "The SEC returned HTTP 503.",
    });
  });
});

describe("getFinancials", () => {
  it("asks for annual figures and leaves the number of periods to the API", async () => {
    const fetchMock = stubFetch(jsonResponse({}));

    await getFinancials("AAPL");

    const url = requestedUrl(fetchMock);
    expect(url.pathname).toBe("/api/companies/AAPL/financials");
    expect(url.search).toBe("?frequency=annual");
  });

  it("passes the frequency and the number of periods on", async () => {
    const fetchMock = stubFetch(jsonResponse({}));

    await getFinancials("AAPL", { frequency: "quarterly", periods: 80 });

    const params = requestedUrl(fetchMock).searchParams;
    expect(params.get("frequency")).toBe("quarterly");
    expect(params.get("periods")).toBe("80");
  });

  it("returns null for an unknown ticker", async () => {
    stubFetch(jsonResponse({ detail: "No company with ticker 'ZZZZ'." }, 404));

    await expect(getFinancials("ZZZZ")).resolves.toBeNull();
  });
});
