import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

interface PanelProps {
  title: string;
  /** Anchor for in-page links, e.g. /#data-sources. */
  id?: string;
  /** Right side of the header: badges, small buttons. */
  actions?: ReactNode;
  children: ReactNode;
  /** For tables and lists that run from edge to edge: no padding around the content. */
  flush?: boolean;
  className?: string;
  bodyClassName?: string;
}

/** The basic building block of every screen: a bordered box with a compact uppercase header. */
export function Panel({
  title,
  id,
  actions,
  children,
  flush = false,
  className,
  bodyClassName,
}: PanelProps) {
  return (
    <section
      id={id}
      className={cx("flex min-w-0 flex-col rounded-md border border-line bg-panel", className)}
    >
      <header className="flex min-h-9 items-center justify-between gap-3 border-b border-line px-3 py-1.5">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-muted">
          {title}
        </h2>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </header>
      <div className={cx("flex-1", !flush && "p-3", bodyClassName)}>{children}</div>
    </section>
  );
}
