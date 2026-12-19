"use client";

import { Check } from "lucide-react";
import { useState } from "react";

import { useSystemStatus } from "@/components/providers/system-status";
import { buttonClass } from "@/components/ui/button";
import { errorMessage, saveModel } from "@/lib/api/client";
import type { SavedKind, SavedResponse } from "@/lib/api/types";
import { formatUtcTimestamp } from "@/lib/format";
import { sameModel } from "@/lib/saved";

/**
 * Saves the entries of a page. It shows whether the current ones are saved, so that nobody has to
 * guess what the Valuation page uses. A null model means the starting values: nothing to keep.
 */
export function SaveButton<Kind extends SavedKind>({
  ticker,
  kind,
  model,
  initial,
}: {
  ticker: string;
  kind: Kind;
  model: SavedResponse[Kind];
  initial: SavedResponse | null;
}) {
  const [saved, setSaved] = useState<{ model: SavedResponse[SavedKind]; at?: string }>({
    model: initial?.[kind] ?? null,
    at: initial?.saved_at[kind],
  });
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { status } = useSystemStatus();

  if (status?.public_mode) return null; // nothing can be saved there
  if (sameModel(model, saved.model)) {
    return saved.model === null ? null : (
      <span
        role="status"
        title={formatUtcTimestamp(saved.at)}
        className="inline-flex items-center gap-1 text-[12px] text-ink-muted print:hidden"
      >
        <Check aria-hidden className="size-3.5" /> Saved
      </span>
    );
  }

  async function save() {
    setIsSaving(true);
    setError(null);
    try {
      const answer = await saveModel(ticker, kind, model);
      setSaved({ model: answer[kind], at: answer.saved_at[kind] });
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <span className="inline-flex items-center gap-2 print:hidden">
      {error ? (
        <span role="alert" className="text-[12px] text-down">
          Not saved. {error}
        </span>
      ) : null}
      <button type="button" disabled={isSaving} onClick={save} className={buttonClass}>
        {isSaving ? "Saving…" : model === null ? "Remove saved" : "Save"}
      </button>
    </span>
  );
}
