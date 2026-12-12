import { describe, expect, it } from "vitest";

import {
  amountScale,
  formatCompactAmount,
  formatCount,
  formatDay,
  formatExactAmount,
  formatPercent,
  formatRelativeTime,
  formatScaled,
  formatTableMultiple,
  formatTablePercent,
  formatUtcTimestamp,
  MISSING,
} from "@/lib/format";

describe("formatCount", () => {
  it("groups thousands", () => {
    expect(formatCount(10234)).toBe("10,234");
    expect(formatCount(1_234_567)).toBe("1,234,567");
  });

  it("shows zero as zero: it is a value, not a missing one", () => {
    expect(formatCount(0)).toBe("0");
  });

  it("shows missing or invalid values as a dash, never as 0", () => {
    expect(formatCount(null)).toBe(MISSING);
    expect(formatCount(undefined)).toBe(MISSING);
    expect(formatCount(Number.NaN)).toBe(MISSING);
    expect(formatCount(Number.POSITIVE_INFINITY)).toBe(MISSING);
  });
});

describe("formatPercent", () => {
  it("treats the input as a ratio", () => {
    expect(formatPercent(0.4567)).toBe("45.7%");
    expect(formatPercent(1)).toBe("100.0%");
    expect(formatPercent(-0.05)).toBe("-5.0%");
  });

  it("uses the requested number of decimals", () => {
    expect(formatPercent(0.12345, 2)).toBe("12.35%");
    expect(formatPercent(0.5, 0)).toBe("50%");
  });

  it("keeps zero and dashes out missing values", () => {
    expect(formatPercent(0)).toBe("0.0%");
    expect(formatPercent(null)).toBe(MISSING);
    expect(formatPercent(Number.NaN)).toBe(MISSING);
  });
});

describe("amountScale", () => {
  it("shows large companies in whole millions", () => {
    expect(amountScale([416_161_000_000, 12_000_000])).toEqual({
      divisor: 1e6,
      digits: 0,
      label: "millions",
    });
  });

  it("adds a decimal for mid-sized companies", () => {
    expect(amountScale([2_412_300_000, null])).toMatchObject({ label: "millions", digits: 1 });
  });

  it("leaves the decimal out when the company reports whole millions", () => {
    expect(amountScale([4_353_000_000, 4_179_000_000])).toMatchObject({ digits: 0 });
  });

  it("uses thousands for very small companies", () => {
    expect(amountScale([3_200_000, -900_000])).toMatchObject({ label: "thousands", digits: 0 });
  });

  it("looks at the size of negative amounts too", () => {
    expect(amountScale([5_000_000, -20_000_000_000])).toMatchObject({ digits: 0 });
  });

  it("falls back to millions when there is nothing to show", () => {
    expect(amountScale([])).toMatchObject({ label: "millions" });
    expect(amountScale([null, 0])).toMatchObject({ label: "millions" });
  });
});

describe("formatScaled", () => {
  const millions = amountScale([50_000_000_000]);

  it("divides and groups thousands", () => {
    expect(formatScaled(416_161_000_000, millions)).toBe("416,161");
  });

  it("puts negative amounts in parentheses", () => {
    expect(formatScaled(-1_234_567_890, millions)).toBe("(1,235)");
  });

  it("never shows a rounded zero as negative", () => {
    expect(formatScaled(-400, millions)).toBe("0");
  });

  it("keeps zero and missing apart", () => {
    expect(formatScaled(0, millions)).toBe("0");
    expect(formatScaled(null, millions)).toBe(MISSING);
    expect(formatScaled(undefined, millions)).toBe(MISSING);
  });
});

describe("formatTablePercent", () => {
  it("uses the same parentheses as amounts", () => {
    expect(formatTablePercent(0.3197)).toBe("32.0%");
    expect(formatTablePercent(-0.028)).toBe("(2.8%)");
    expect(formatTablePercent(null)).toBe(MISSING);
  });
});

describe("formatExactAmount", () => {
  it("shows every digit with the currency", () => {
    expect(formatExactAmount(416_161_000_000, "USD")).toBe("$416,161,000,000");
    expect(formatExactAmount(-5, "USD")).toBe("-$5");
    expect(formatExactAmount(32_667_300_000, "EUR")).toBe("€32,667,300,000");
  });

  it("shows share counts without one", () => {
    expect(formatExactAmount(14_776_353_000, null)).toBe("14,776,353,000");
  });

  it("dashes out missing values", () => {
    expect(formatExactAmount(null, "USD")).toBe(MISSING);
  });
});

describe("formatDay", () => {
  it("shows the calendar day, whatever the reader's time zone", () => {
    expect(formatDay("2025-09-27")).toBe("Sep 27, 2025");
    expect(formatDay("2025-01-01")).toBe("Jan 1, 2025");
  });

  it("dashes out missing dates", () => {
    expect(formatDay(null)).toBe(MISSING);
  });
});

describe("formatUtcTimestamp", () => {
  it("formats in UTC whatever the input offset", () => {
    expect(formatUtcTimestamp("2026-12-11T15:02:59Z")).toBe("2026-12-11 15:02 UTC");
    expect(formatUtcTimestamp("2026-12-11T10:02:00-05:00")).toBe("2026-12-11 15:02 UTC");
  });

  it("dashes out missing or unparseable timestamps", () => {
    expect(formatUtcTimestamp(null)).toBe(MISSING);
    expect(formatUtcTimestamp("")).toBe(MISSING);
    expect(formatUtcTimestamp("not a date")).toBe(MISSING);
  });
});

describe("formatRelativeTime", () => {
  const now = new Date("2026-12-11T12:00:00Z");

  it("describes past times at a readable granularity", () => {
    expect(formatRelativeTime("2026-12-11T11:59:30Z", now)).toBe("just now");
    expect(formatRelativeTime("2026-12-11T11:55:00Z", now)).toBe("5 minutes ago");
    expect(formatRelativeTime("2026-12-11T09:00:00Z", now)).toBe("3 hours ago");
    expect(formatRelativeTime("2026-12-10T12:00:00Z", now)).toBe("yesterday");
    expect(formatRelativeTime("2026-12-01T12:00:00Z", now)).toBe("10 days ago");
  });

  it("handles future times", () => {
    expect(formatRelativeTime("2026-12-13T12:00:00Z", now)).toBe("in 2 days");
  });

  it("accepts the current time as epoch milliseconds", () => {
    expect(formatRelativeTime("2026-12-11T11:55:00Z", now.getTime())).toBe("5 minutes ago");
  });

  it("dashes out missing or unparseable timestamps", () => {
    expect(formatRelativeTime(null, now)).toBe(MISSING);
    expect(formatRelativeTime("garbage", now)).toBe(MISSING);
  });
});

describe("formatCompactAmount", () => {
  it.each([
    [416_161_000_000, "USD", "$416.2B"],
    [400_000_000_000, "USD", "$400B"],
    [-1_250_000, "USD", "-$1.3M"],
    [32_667_300_000, "EUR", "€32.7B"],
    [0, "USD", "$0"],
    [null, "USD", "—"],
    [1_500, null, "1.5K"],
  ])("%s %s -> %s", (value, currency, expected) => {
    expect(formatCompactAmount(value, currency)).toBe(expected);
  });
});

describe("formatTableMultiple", () => {
  it("adds an x and puts negative multiples in parentheses", () => {
    expect([2.43, -0.7, 0, null].map(formatTableMultiple)).toEqual(["2.4x", "(0.7x)", "0.0x", "—"]);
  });
});
