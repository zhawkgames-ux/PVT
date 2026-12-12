import type { ReactNode } from "react";

/** A keyboard key hint, e.g. <Kbd>/</Kbd>. */
export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="rounded border border-line-strong bg-panel-raised px-1.5 font-mono text-[10px] leading-4 text-ink-muted">
      {children}
    </kbd>
  );
}
