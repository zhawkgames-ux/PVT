import type { ReactNode } from "react";

/** A centered message card for not-found and error pages. */
export function StatusMessage({
  code,
  title,
  actions,
  children,
}: {
  code: string;
  title: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex justify-center px-4 py-16">
      <div className="w-full max-w-md rounded-md border border-line bg-panel p-6">
        <p className="font-mono text-[11px] uppercase tracking-[0.08em] text-ink-subtle">{code}</p>
        <h1 className="mt-1 text-lg font-semibold tracking-tight text-ink">{title}</h1>
        <div className="mt-2 text-[13px] leading-5 text-ink-muted">{children}</div>
        {actions ? <div className="mt-5 flex flex-wrap gap-2">{actions}</div> : null}
      </div>
    </div>
  );
}
