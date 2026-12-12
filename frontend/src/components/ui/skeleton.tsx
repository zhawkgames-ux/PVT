import { cx } from "@/lib/cx";

/** Placeholder block shown while data loads (pulses only if the user allows motion). */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cx("rounded bg-panel-raised motion-safe:animate-pulse", className)} />;
}
