import { Menu } from "lucide-react";
import Link from "next/link";
import type { RefObject } from "react";

import { BrandMark } from "@/components/layout/brand-mark";
import { DataModeBadge } from "@/components/layout/data-mode-badge";
import { CompanySearch } from "@/components/search/company-search";

interface TopBarProps {
  menuOpen: boolean;
  onMenuOpen: () => void;
  menuButtonRef: RefObject<HTMLButtonElement | null>;
}

export function TopBar({ menuOpen, onMenuOpen, menuButtonRef }: TopBarProps) {
  return (
    <header className="flex print:hidden h-12 shrink-0 items-center gap-2 border-b border-line bg-panel px-2 md:gap-4 md:px-3">
      <button
        ref={menuButtonRef}
        type="button"
        onClick={onMenuOpen}
        aria-label="Open navigation"
        aria-expanded={menuOpen}
        aria-controls="app-sidebar"
        className="inline-flex size-9 shrink-0 items-center justify-center rounded-md text-ink-muted hover:bg-panel-raised hover:text-ink md:hidden"
      >
        <Menu aria-hidden className="size-5" />
      </button>
      {/* On md+ the brand block is as wide as the sidebar, so the search lines up with the page. */}
      <Link
        href="/"
        aria-label="Valuation Terminal home"
        className="flex shrink-0 items-center gap-2 rounded-sm md:w-[14.25rem]"
      >
        <BrandMark size={22} />
        <span className="hidden text-[13px] font-semibold tracking-tight text-ink sm:inline">
          Valuation Terminal
        </span>
      </Link>
      <div className="min-w-0 flex-1 md:max-w-xl">
        <CompanySearch />
      </div>
      <DataModeBadge className="ml-auto shrink-0" />
    </header>
  );
}
