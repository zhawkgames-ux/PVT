/**
 * Which data the app is showing right now: a short label for the top bar and a sentence for
 * tooltips and screen readers. Derived from the latest /api/status check.
 */

import type { SystemStatus } from "@/lib/api/types";
import { formatUtcTimestamp } from "@/lib/format";

export type DataModeId = "connecting" | "offline" | "live" | "stale" | "mock";

export interface DataMode {
  id: DataModeId;
  label: string;
  description: string;
}

export function describeDataMode({
  status,
  error,
}: {
  status: SystemStatus | null;
  error: string | null;
}): DataMode {
  if (error !== null) {
    return { id: "offline", label: "API offline", description: error };
  }
  if (status === null) {
    return { id: "connecting", label: "Connecting", description: "Checking the API server." };
  }
  const source = status.company_directory.source;
  if (source.is_mock) {
    return {
      id: "mock",
      label: "Mock data",
      description: source.notice ?? "Every company shown is fictional demo data.",
    };
  }
  if (source.is_stale) {
    return {
      id: "stale",
      label: "Stale data",
      description:
        source.notice ??
        `${source.provider_name} data from ${formatUtcTimestamp(source.retrieved_at)} is past its refresh window.`,
    };
  }
  return {
    id: "live",
    label: source.provider_name,
    description: `Company data from ${source.provider_name}, retrieved ${formatUtcTimestamp(source.retrieved_at)}.`,
  };
}
