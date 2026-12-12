"use client";

import { ExternalLink, TriangleAlert } from "lucide-react";

import { NoteList } from "@/components/financials/figure-details";
import type { CompanyDcfResponse, StartingValue } from "@/lib/api/types";
import { type Entry, entryText, type FieldUnit } from "@/lib/dcf";
import { formatDay } from "@/lib/format";

const KINDS: Record<StartingValue["kind"], string> = {
  reported: "From the latest report",
  history: "From past years",
  general: "General value, not specific to this company",
  missing: "Not available",
};

/** A short tag behind a label, so that assumptions never look like facts. */
export function kindTag(start: StartingValue, isChanged: boolean): string {
  if (isChanged) return "yours";
  if (start.kind === "general") return "general";
  return start.kind === "missing" ? "to enter" : "";
}

export function hasCaution(start: StartingValue): boolean {
  return start.notes.some((note) => note.level === "caution");
}

export function CautionMark() {
  return <TriangleAlert aria-label="Read with caution" className="size-3 shrink-0 text-caution" />;
}

/** Where a starting value comes from, and a way back to it after a change. */
export function ValueSource({
  data,
  start,
  current,
  unit,
  onReset,
}: {
  data: CompanyDcfResponse;
  start: StartingValue;
  /** Left out for rows with one value per year. */
  current?: Entry;
  unit: FieldUnit;
  onReset?: () => void;
}) {
  const isChanged = current !== undefined && current !== start.value;
  return (
    <div className="space-y-2 rounded border border-line bg-canvas px-2.5 py-2 text-[12px] leading-5 text-ink-muted">
      <p>
        <span className="text-ink">{KINDS[start.kind]}.</span> {start.explanation}
      </p>
      {start.notes.length > 0 ? <NoteList notes={start.notes} /> : null}
      {start.filings.map((accession) => {
        const filing = data.filings[accession];
        const text = `${filing.form} filed ${formatDay(filing.filed)}`;
        return filing.url === null ? (
          <p key={accession} className="text-[11px] text-caution">
            {text} (fictional)
          </p>
        ) : (
          <a
            key={accession}
            href={filing.url}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 text-[11px] text-accent hover:underline"
          >
            {text}
            <ExternalLink aria-hidden className="size-3" />
            <span className="sr-only">(opens sec.gov in a new tab)</span>
          </a>
        );
      })}
      {isChanged && start.value !== null && onReset ? (
        <button
          type="button"
          onClick={onReset}
          className="cursor-pointer text-accent hover:underline"
        >
          Back to {entryText(start.value, unit)}
          {unit.suffix}
        </button>
      ) : null}
    </div>
  );
}
