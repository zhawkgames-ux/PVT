import { describe, expect, it } from "vitest";

import type { DataSource, SystemStatus } from "@/lib/api/types";
import { describeDataMode } from "@/lib/data-mode";

const SEC_SOURCE: DataSource = {
  provider_id: "sec_edgar",
  provider_name: "SEC EDGAR",
  is_mock: false,
  retrieved_at: "2026-12-11T12:00:00Z",
  is_stale: false,
  notice: null,
  dataset_url: "https://www.sec.gov/files/company_tickers_exchange.json",
  provider_url: "https://www.sec.gov/edgar/search/",
};

function statusWith(source: Partial<DataSource>): SystemStatus {
  return {
    status: "ok",
    version: "0.1.0",
    environment: "test",
    data_provider: "sec",
    public_mode: false,
    sec_user_agent_configured: true,
    company_directory: {
      source: { ...SEC_SOURCE, ...source },
      ticker_count: 10,
      company_count: 9,
      exchanges: [],
      auto_refresh_enabled: true,
      max_age_hours: 24,
      last_error: null,
    },
    market_data: { provider_name: "Finnhub", is_configured: false },
    assistant: { is_configured: false, model: "test-model", used: 0, limit: 20 },
  };
}

describe("describeDataMode", () => {
  it("is 'connecting' before the first status check finishes", () => {
    expect(describeDataMode({ status: null, error: null }).id).toBe("connecting");
  });

  it("is 'offline' when the latest check failed, even after an earlier success", () => {
    const mode = describeDataMode({ status: statusWith({}), error: "Can't reach the API server." });
    expect(mode).toMatchObject({ id: "offline", description: "Can't reach the API server." });
  });

  it("names the provider when serving fresh real data", () => {
    const mode = describeDataMode({ status: statusWith({}), error: null });
    expect(mode).toMatchObject({ id: "live", label: "SEC EDGAR" });
    expect(mode.description).toContain("2026-12-11 12:00 UTC");
  });

  it("flags stale data and passes the backend's notice through", () => {
    const notice = "This company directory was last refreshed 2026-12-01 12:00 UTC.";
    const mode = describeDataMode({ status: statusWith({ is_stale: true, notice }), error: null });
    expect(mode).toMatchObject({ id: "stale", label: "Stale data", description: notice });
  });

  it("flags mock data, which outranks staleness", () => {
    const mode = describeDataMode({
      status: statusWith({
        provider_id: "mock",
        provider_name: "Mock data (fictional)",
        is_mock: true,
        is_stale: true,
        retrieved_at: null,
        notice: null,
      }),
      error: null,
    });
    expect(mode).toMatchObject({ id: "mock", label: "Mock data" });
    expect(mode.description).toMatch(/fictional/);
  });
});
