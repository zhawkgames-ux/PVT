"use client";

import Link from "next/link";

import { useSystemStatus } from "@/components/providers/system-status";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { cx } from "@/lib/cx";
import { describeDataMode, type DataModeId } from "@/lib/data-mode";

const TONES: Record<DataModeId, BadgeTone> = {
  connecting: "neutral",
  offline: "negative",
  live: "positive",
  stale: "caution",
  mock: "caution",
};

/** Says which data is on screen (SEC, stale, mock, or none). Links to the data source details. */
export function DataModeBadge({ className }: { className?: string }) {
  const mode = describeDataMode(useSystemStatus());

  return (
    <Link href="/#data-sources" title={mode.description} className={cx("rounded-sm", className)}>
      <Badge tone={TONES[mode.id]}>
        <span aria-hidden className="size-1.5 rounded-full bg-current" />
        {mode.label}
      </Badge>
      <span className="sr-only">. {mode.description} Show data source details.</span>
    </Link>
  );
}
