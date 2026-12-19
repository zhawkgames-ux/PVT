"use client";

import { useSystemStatus } from "@/components/providers/system-status";

/** What the page is made from. The public version saves nothing, so it says that instead. */
export function ValuationIntro({ ticker }: { ticker: string }) {
  const isPublic = useSystemStatus().status?.public_mode ?? false;
  return (
    <p className="mb-4 max-w-3xl text-[13px] leading-5 text-ink-muted print:hidden">
      What {ticker} could be worth, seen from different sides.{" "}
      {isPublic
        ? "Nothing is saved in this public version, so it starts from the DCF's starting assumptions, without peers. Scenarios can be tried out below."
        : "It uses what you saved on the DCF and Comps pages. Changes there only count here once you have saved them."}
    </p>
  );
}
