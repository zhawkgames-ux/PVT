import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

export type BadgeTone = "neutral" | "accent" | "positive" | "caution" | "negative";

const TONES: Record<BadgeTone, string> = {
  neutral: "border-line-strong text-ink-muted",
  accent: "border-accent/40 text-accent",
  positive: "border-up/40 text-up",
  caution: "border-caution/50 bg-caution/10 text-caution",
  negative: "border-down/40 bg-down/10 text-down",
};

interface BadgeProps {
  tone?: BadgeTone;
  title?: string;
  className?: string;
  children: ReactNode;
}

export function Badge({ tone = "neutral", title, className, children }: BadgeProps) {
  return (
    <span
      title={title}
      className={cx(
        "inline-flex shrink-0 items-center gap-1 rounded-sm border px-1.5 font-mono text-[10px] font-medium uppercase leading-4 tracking-wide",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
