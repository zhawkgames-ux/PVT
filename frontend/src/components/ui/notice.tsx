import { CircleAlert, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

type NoticeTone = "info" | "caution" | "error";

const STYLES: Record<NoticeTone, string> = {
  info: "border-accent/30 bg-accent/5 text-ink-muted",
  caution: "border-caution/40 bg-caution/10 text-caution",
  error: "border-down/40 bg-down/10 text-down",
};

const ICONS = { info: Info, caution: TriangleAlert, error: CircleAlert } as const;

/** An inline caveat: data notices, warnings and errors. */
export function Notice({
  tone = "info",
  className,
  children,
}: {
  tone?: NoticeTone;
  className?: string;
  children: ReactNode;
}) {
  const Icon = ICONS[tone];
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cx("flex items-start gap-2 rounded-md border px-3 py-2 text-[13px] leading-5", STYLES[tone], className)}
    >
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
