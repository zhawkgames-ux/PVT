import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/client";
import { load } from "@/lib/api/load";

describe("load", () => {
  it("wraps the data", async () => {
    await expect(load(Promise.resolve({ ticker: "AAPL" }))).resolves.toEqual({
      kind: "found",
      data: { ticker: "AAPL" },
    });
  });

  it("recognizes an unknown company", async () => {
    await expect(load(Promise.resolve(null))).resolves.toEqual({ kind: "not-found" });
  });

  it("keeps the message of an expected failure", async () => {
    const failure = Promise.reject(new ApiError("Could not reach the SEC.", 503));
    await expect(load(failure)).resolves.toEqual({
      kind: "error",
      message: "Could not reach the SEC.",
    });
  });
});
