/**
 * Display formatting. The single place where numbers and dates become text, so every screen
 * formats them the same way. Negative amounts in tables are in parentheses, as in annual reports.
 *
 * Rule: a missing value renders as an em dash, never as 0 (docs/ARCHITECTURE.md, section 4).
 */

export const MISSING = "—";

const integerFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const relativeFormat = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

function isPresent(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** 10234 -> "10,234". */
export function formatCount(value: number | null | undefined): string {
  return isPresent(value) ? integerFormat.format(value) : MISSING;
}

/** 0.4567 -> "45.7%". `ratio` is a fraction, not a percentage. */
export function formatPercent(ratio: number | null | undefined, fractionDigits = 1): string {
  if (!isPresent(ratio)) return MISSING;
  return `${(ratio * 100).toFixed(fractionDigits)}%`;
}

/** How a table of amounts is scaled, for example "in millions" with one decimal. */
export interface AmountScale {
  divisor: number;
  digits: number;
  label: "millions" | "thousands";
}

/**
 * One scale for the whole table, so that its figures can be compared at a glance. Below 10
 * billion there is a decimal, unless the company only reports whole millions anyway.
 */
export function amountScale(amounts: Array<number | null>): AmountScale {
  const present = amounts.filter(isPresent);
  const largest = Math.max(0, ...present.map(Math.abs));
  if (largest > 0 && largest < 1e7) return { divisor: 1e3, digits: 0, label: "thousands" };
  const needsDecimal = largest < 1e10 && present.some((amount) => amount % 1e6 !== 0);
  return { divisor: 1e6, digits: needsDecimal ? 1 : 0, label: "millions" };
}

/** -1234567890 in millions -> "(1,235)". */
export function formatScaled(value: number | null | undefined, scale: AmountScale): string {
  if (!isPresent(value)) return MISSING;
  return accounting(value / scale.divisor, scale.digits);
}

/** -0.028 -> "(2.8%)", for tables. */
export function formatTablePercent(ratio: number | null | undefined): string {
  if (!isPresent(ratio)) return MISSING;
  const text = accounting(ratio * 100, 1);
  return text.endsWith(")") ? `${text.slice(0, -1)}%)` : `${text}%`;
}

/** 2.43 -> "2.4x" and -0.7 -> "(0.7x)", for tables. */
export function formatTableMultiple(multiple: number | null | undefined): string {
  if (!isPresent(multiple)) return MISSING;
  const text = accounting(multiple, 1);
  return text.endsWith(")") ? `${text.slice(0, -1)}x)` : `${text}x`;
}

function accounting(value: number, digits: number): string {
  const text = Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  // A tiny negative amount rounds to zero, and "(0)" would look odd.
  return value < 0 && /[1-9]/.test(text) ? `(${text})` : text;
}

/** 416161000000, "USD" -> "$416,161,000,000": every digit, to compare with a filing. */
export function formatExactAmount(
  value: number | null | undefined,
  currency: string | null,
): string {
  if (!isPresent(value)) return MISSING;
  if (currency === null) return value.toLocaleString("en-US");
  return value.toLocaleString("en-US", {
    style: "currency",
    currency,
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
}

/** 164.2276, "USD" -> "$164.23", for values per share. */
export function formatPrice(value: number | null | undefined, currency: string | null): string {
  if (!isPresent(value)) return MISSING;
  const digits = { minimumFractionDigits: 2, maximumFractionDigits: 2 };
  if (currency === null) return value.toLocaleString("en-US", digits);
  return value.toLocaleString("en-US", { style: "currency", currency, ...digits });
}

/** 416161000000, "USD" -> "$416.2B", for charts, where space is short. */
export function formatCompactAmount(
  value: number | null | undefined,
  currency: string | null,
): string {
  if (!isPresent(value)) return MISSING;
  return value.toLocaleString("en-US", {
    notation: "compact",
    minimumFractionDigits: 0,
    maximumFractionDigits: 1,
    ...(currency === null ? {} : { style: "currency", currency }),
  });
}

const dayFormat = new Intl.DateTimeFormat("en-US", {
  year: "numeric",
  month: "short",
  day: "numeric",
  timeZone: "UTC", // a calendar day, so it must not shift with the reader's time zone
});

/** "2025-09-27" -> "Sep 27, 2025". */
export function formatDay(isoDate: string | null | undefined): string {
  const date = parseDate(isoDate);
  return date ? dayFormat.format(date) : MISSING;
}

function parseDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** ISO timestamp -> "2026-12-11 15:02 UTC". Unambiguous, so used for data provenance. */
export function formatUtcTimestamp(iso: string | null | undefined): string {
  const date = parseDate(iso);
  return date ? `${date.toISOString().slice(0, 16).replace("T", " ")} UTC` : MISSING;
}

/** ISO timestamp -> "5 minutes ago", "yesterday", "3 days ago", relative to `now` (a Date or epoch ms). */
export function formatRelativeTime(iso: string | null | undefined, now: Date | number): string {
  const date = parseDate(iso);
  if (!date) return MISSING;
  const nowMs = typeof now === "number" ? now : now.getTime();
  const seconds = Math.round((date.getTime() - nowMs) / 1000); // negative = in the past
  const magnitude = Math.abs(seconds);
  if (magnitude < 45) return "just now";
  if (magnitude < 3_600) return relativeFormat.format(Math.round(seconds / 60), "minute");
  if (magnitude < 86_400) return relativeFormat.format(Math.round(seconds / 3_600), "hour");
  return relativeFormat.format(Math.round(seconds / 86_400), "day");
}
