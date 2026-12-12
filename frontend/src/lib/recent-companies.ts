/**
 * "Recently viewed companies": pure list logic plus a tiny localStorage store.
 * The list lives only in this browser and is never sent anywhere.
 */

export interface RecentCompany {
  ticker: string;
  name: string;
  isMock: boolean; // so mock companies keep their MOCK badge in the list
  viewedAt: string; // ISO timestamp
}

export const RECENT_STORAGE_KEY = "vt.recentCompanies.v1";
export const MAX_RECENT = 8;

/** Put `entry` first, drop an older entry for the same ticker, and keep at most `max`. */
export function addRecent(
  list: readonly RecentCompany[],
  entry: RecentCompany,
  max: number = MAX_RECENT,
): RecentCompany[] {
  return [entry, ...list.filter((item) => item.ticker !== entry.ticker)].slice(0, max);
}

/** Parse stored JSON defensively: corrupted or outdated data yields an empty list, not a crash. */
export function parseRecent(raw: string | null): RecentCompany[] {
  if (!raw) return [];
  try {
    const value: unknown = JSON.parse(raw);
    return Array.isArray(value) ? value.filter(isRecentCompany).slice(0, MAX_RECENT) : [];
  } catch {
    return [];
  }
}

function isRecentCompany(value: unknown): value is RecentCompany {
  if (typeof value !== "object" || value === null) return false;
  const item = value as Record<string, unknown>;
  return (
    typeof item.ticker === "string" &&
    typeof item.name === "string" &&
    typeof item.isMock === "boolean" &&
    typeof item.viewedAt === "string"
  );
}
