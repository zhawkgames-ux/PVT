"use client";

import { useSystemStatus } from "@/components/providers/system-status";

/** Says once, on every page, what the public version leaves out. */
export function PublicModeNotice() {
  const { status } = useSystemStatus();
  if (!status?.public_mode) return null;
  return (
    <p className="shrink-0 border-b border-line bg-panel px-3 py-1.5 text-[12px] leading-5 text-ink-muted print:hidden">
      <span className="font-medium text-ink">Public demo.</span> Everything you enter is kept only
      until you reload, and live share prices and the AI assistant are switched off.
    </p>
  );
}
