"use client";

import { useEffect } from "react";

import { buttonClass } from "@/components/ui/button";
import { StatusMessage } from "@/components/ui/status-message";

/**
 * Last-resort error page for unexpected failures. Expected ones (API unreachable, unknown
 * ticker) are handled where they happen, with a specific message.
 */
export default function ErrorPage({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  // In production, errors from Server Components carry a digest instead of their message.
  const digest =
    error instanceof Error && "digest" in error && typeof error.digest === "string"
      ? error.digest
      : null;

  return (
    <StatusMessage
      code="Error"
      title="Something went wrong"
      actions={
        <button type="button" onClick={() => retry()} className={buttonClass}>
          Try again
        </button>
      }
    >
      <p>
        An unexpected error stopped this page from loading. Trying again usually helps; if it
        keeps happening, check the frontend and API logs.
      </p>
      {digest ? (
        <p className="mt-2 font-mono text-[11px] text-ink-subtle">Reference: {digest}</p>
      ) : null}
    </StatusMessage>
  );
}
