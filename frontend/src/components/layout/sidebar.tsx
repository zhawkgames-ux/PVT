import { BookOpen, LayoutDashboard, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, Suspense, useEffect, useRef } from "react";

import { BrandMark } from "@/components/layout/brand-mark";
import { Badge } from "@/components/ui/badge";
import { useIsClient } from "@/hooks/use-is-client";
import { clearRecentCompanies, useRecentCompanies } from "@/hooks/use-recent-companies";
import { cx } from "@/lib/cx";
import { companyHref } from "@/lib/modules";

interface SidebarProps {
  /** Drawer state. Only matters below the md breakpoint, where the sidebar is a drawer. */
  open: boolean;
  /** Close the drawer and return focus to the menu button. */
  onClose: () => void;
  /** A link was followed: close the drawer without moving focus. */
  onNavigate: () => void;
}

export function Sidebar({ open, onClose, onNavigate }: SidebarProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  // Opening the drawer moves focus into it, so keyboard users start inside it.
  useEffect(() => {
    if (open) closeButtonRef.current?.focus();
  }, [open]);

  return (
    <>
      {open ? (
        <div aria-hidden className="fixed inset-0 z-30 bg-black/60 md:hidden" onClick={onClose} />
      ) : null}
      <aside
        id="app-sidebar"
        className={cx(
          "w-60 shrink-0 flex-col border-r border-line bg-panel md:static md:z-auto md:flex print:hidden",
          open ? "fixed inset-y-0 left-0 z-40 flex" : "hidden",
        )}
      >
        <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-line px-3 md:hidden">
          <span className="flex items-center gap-2 text-[13px] font-semibold tracking-tight">
            <BrandMark size={22} />
            Valuation Terminal
          </span>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="inline-flex size-9 items-center justify-center rounded-md text-ink-muted hover:bg-panel-raised hover:text-ink"
          >
            <X aria-hidden className="size-5" />
          </button>
        </div>
        {/* usePathname needs a Suspense boundary on pages with dynamic segments. The fallback
            renders the same links, just without highlighting the current page. */}
        <Suspense fallback={<SidebarNav pathname={null} onNavigate={onNavigate} />}>
          <CurrentSidebarNav onNavigate={onNavigate} />
        </Suspense>
        <SidebarFooter />
      </aside>
    </>
  );
}

function CurrentSidebarNav({ onNavigate }: { onNavigate: () => void }) {
  return <SidebarNav pathname={usePathname()} onNavigate={onNavigate} />;
}

function SidebarNav({
  pathname,
  onNavigate,
}: {
  pathname: string | null;
  onNavigate: () => void;
}) {
  return (
    <nav aria-label="Main" className="min-h-0 flex-1 overflow-y-auto px-2 py-3">
      <NavGroup title="Workspace">
        <ul>
          <li>
            <NavLink href="/" current={pathname === "/"} onNavigate={onNavigate}>
              <LayoutDashboard aria-hidden className="size-4 shrink-0" />
              Dashboard
            </NavLink>
          </li>
        </ul>
      </NavGroup>
      <RecentCompaniesNav pathname={pathname} onNavigate={onNavigate} />
    </nav>
  );
}

function RecentCompaniesNav({
  pathname,
  onNavigate,
}: {
  pathname: string | null;
  onNavigate: () => void;
}) {
  const isClient = useIsClient();
  const recents = useRecentCompanies();

  return (
    <NavGroup
      title="Recent"
      action={
        recents.length > 0 ? (
          <button
            type="button"
            onClick={clearRecentCompanies}
            aria-label="Clear recent companies"
            className="text-[10px] uppercase tracking-[0.1em] text-ink-subtle hover:text-ink"
          >
            Clear
          </button>
        ) : null
      }
    >
      {!isClient ? null : recents.length === 0 ? (
        <p className="px-2 text-[12px] leading-5 text-ink-subtle">Companies you open appear here.</p>
      ) : (
        <ul>
          {recents.map((company) => {
            const href = companyHref(company.ticker);
            const current =
              pathname !== null && (pathname === href || pathname.startsWith(`${href}/`));
            return (
              <li key={company.ticker}>
                <NavLink href={href} current={current} onNavigate={onNavigate}>
                  <span className="w-14 shrink-0 font-mono text-[12px] font-medium text-accent">
                    {company.ticker}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-[12px]">{company.name}</span>
                  {company.isMock ? <Badge tone="caution">Mock</Badge> : null}
                </NavLink>
              </li>
            );
          })}
        </ul>
      )}
    </NavGroup>
  );
}

function NavGroup({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="mb-4">
      <div className="mb-1 flex h-6 items-center justify-between px-2">
        <h2 className="text-[10px] font-semibold uppercase tracking-[0.1em] text-ink-subtle">
          {title}
        </h2>
        {action}
      </div>
      {children}
    </div>
  );
}

function NavLink({
  href,
  current,
  onNavigate,
  children,
}: {
  href: string;
  current: boolean;
  onNavigate: () => void;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      onClick={onNavigate}
      aria-current={current ? "page" : undefined}
      className={cx(
        "flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px]",
        current ? "bg-panel-raised text-ink" : "text-ink-muted hover:bg-panel-raised/60 hover:text-ink",
      )}
    >
      {children}
    </Link>
  );
}

function SidebarFooter() {
  return (
    <div className="shrink-0 space-y-1.5 border-t border-line px-3 py-2.5 text-[11px] text-ink-subtle">
      <a
        href="/api/docs"
        target="_blank"
        rel="noreferrer"
        className="flex items-center gap-1.5 hover:text-ink"
      >
        <BookOpen aria-hidden className="size-3.5" />
        API documentation
      </a>
      <p className="leading-4">For research and education. Not investment advice.</p>
    </div>
  );
}
