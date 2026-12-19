"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

import { PublicModeNotice } from "@/components/layout/public-mode-notice";
import { Sidebar } from "@/components/layout/sidebar";
import { StatusBar } from "@/components/layout/status-bar";
import { TopBar } from "@/components/layout/top-bar";

/**
 * The frame around every page: top bar (brand, search, data mode), sidebar, the page itself and
 * a status bar. Below the md breakpoint the sidebar becomes a drawer opened from the top bar.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  function closeMenu({ restoreFocus }: { restoreFocus: boolean }) {
    setMenuOpen(false);
    if (restoreFocus) menuButtonRef.current?.focus();
  }

  // Escape closes the drawer and returns focus to the button that opened it.
  useEffect(() => {
    if (!menuOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setMenuOpen(false);
      menuButtonRef.current?.focus();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [menuOpen]);

  return (
    <div className="flex h-dvh flex-col print:block print:h-auto">
      <a
        href="#main"
        className="sr-only rounded-md bg-panel-raised px-3 py-2 text-[13px] text-ink focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50"
      >
        Skip to content
      </a>
      <TopBar
        menuOpen={menuOpen}
        onMenuOpen={() => setMenuOpen(true)}
        menuButtonRef={menuButtonRef}
      />
      <PublicModeNotice />
      <div className="flex min-h-0 flex-1 print:block">
        <Sidebar
          open={menuOpen}
          onClose={() => closeMenu({ restoreFocus: true })}
          onNavigate={() => closeMenu({ restoreFocus: false })}
        />
        {/* "relative" keeps sr-only labels inside this scroll area: they are positioned
            absolutely and would otherwise make the whole document scroll as well. */}
        <main
          id="main"
          tabIndex={-1}
          className="relative min-w-0 flex-1 overflow-y-auto outline-none print:overflow-visible"
        >
          {children}
        </main>
      </div>
      <StatusBar />
    </div>
  );
}
