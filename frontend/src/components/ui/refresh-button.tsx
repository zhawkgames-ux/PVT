"use client";

import { RotateCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { buttonClass } from "@/components/ui/button";
import { cx } from "@/lib/cx";

/** Re-fetches the current page's server data without a full reload. */
export function RefreshButton({ label = "Try again" }: { label?: string }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();

  return (
    <button
      type="button"
      disabled={pending}
      onClick={() => startTransition(() => router.refresh())}
      className={buttonClass}
    >
      <RotateCw aria-hidden className={cx("size-3.5", pending && "motion-safe:animate-spin")} />
      {label}
    </button>
  );
}
