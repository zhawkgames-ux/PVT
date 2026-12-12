"use client";

import { ExternalLink, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { Panel } from "@/components/ui/panel";
import type { Fact, Figure, FigurePart, FinancialsResponse, Note, Period } from "@/lib/api/types";
import { type FinancialRow, periodText, rowValues } from "@/lib/financials";
import {
  formatDay,
  formatExactAmount,
  formatTableMultiple,
  formatTablePercent,
} from "@/lib/format";

/** Where one figure comes from: filings, tags, formula, and what to be careful about. */
export function FigureDetails({
  data,
  row,
  column,
  onSelectRow,
}: {
  data: FinancialsResponse;
  row: FinancialRow;
  column: number;
  onSelectRow: (rowId: string) => void;
}) {
  const period = data.periods[column];
  const cell = rowValues(row)[column];
  return (
    <Panel title="Source of the selected figure" bodyClassName="space-y-4 text-[13px]">
      <div>
        <p className="text-ink-muted">
          {row.label} <span className="text-ink-subtle">·</span> {period.label}
        </p>
        <p className="mt-0.5 break-words font-mono text-lg font-semibold tabular-nums text-ink">
          {exactText(row, cell.value, data.currency)}
        </p>
        <p className="mt-0.5 text-[11px] text-ink-subtle">{periodText(row, period)}</p>
      </div>

      {cell.missing_reason ? <p className="text-ink-muted">{cell.missing_reason}</p> : null}
      {cell.notes.length > 0 ? <NoteList notes={cell.notes} /> : null}

      {row.kind === "ratio" ? (
        <RatioSource data={data} row={row} column={column} onSelectRow={onSelectRow} />
      ) : (
        <FigureSource data={data} row={row} figure={row.metric.values[column]} period={period} />
      )}

      <p className="border-t border-line pt-3 text-[12px] leading-5 text-ink-subtle">
        {row.kind === "metric" ? row.metric.definition : row.ratio.meaning}
      </p>
    </Panel>
  );
}

export function NoteList({ notes }: { notes: Note[] }) {
  return (
    <ul className="space-y-2 text-[12px] leading-5 text-ink-muted">
      {notes.map((note) => (
        <li key={note.text} className="flex gap-2">
          {note.level === "caution" ? (
            <TriangleAlert aria-label="Caution" className="mt-1 size-3 shrink-0 text-caution" />
          ) : (
            <Info aria-label="Note" className="mt-1 size-3 shrink-0 text-ink-subtle" />
          )}
          <span>{note.text}</span>
        </li>
      ))}
    </ul>
  );
}

function FigureSource({
  data,
  row,
  figure,
  period,
}: {
  data: FinancialsResponse;
  row: FinancialRow;
  figure: Figure;
  period: Period;
}) {
  const unitCurrency = row.unit === "shares" ? null : data.currency;
  const restated = figure.restated_from;
  return (
    <>
      {figure.parts.length > 0 ? (
        <Section title={figure.formula ?? "As reported"}>
          <ul className="space-y-3">
            {figure.parts.map((part) => (
              <FactItem
                key={`${part.filing} ${part.tag}`}
                data={data}
                fact={part}
                period={period}
                currency={unitCurrency}
                isSum={figure.parts.length > 1}
              />
            ))}
          </ul>
        </Section>
      ) : null}

      {restated ? (
        <Section title="Reported at first">
          <p className="font-mono text-[12px] tabular-nums text-ink">
            {formatExactAmount(restated.value, unitCurrency)}
          </p>
          <FilingLink data={data} accession={restated.filing} />
        </Section>
      ) : null}

      {figure.others.length > 0 ? (
        <Section title="Also in the report, not included">
          <ul className="space-y-3">
            {figure.others.map((fact) => (
              <FactItem
                key={`${fact.filing} ${fact.tag}`}
                data={data}
                fact={fact}
                period={period}
                currency={unitCurrency}
              />
            ))}
          </ul>
        </Section>
      ) : null}
    </>
  );
}

function FactItem({
  data,
  fact,
  period,
  currency,
  isSum = false,
}: {
  data: FinancialsResponse;
  fact: Fact | FigurePart;
  period: Period;
  currency: string | null;
  isSum?: boolean;
}) {
  const sign = "sign" in fact && fact.sign === -1 ? "−" : "+";
  // Cash flow parts run from the start of the year, so their dates differ from the quarter's.
  const ownDates = fact.start !== null && fact.start !== period.start;
  return (
    <li>
      <p className="font-mono text-[12px] tabular-nums text-ink">
        {isSum ? <span className="text-ink-subtle">{sign} </span> : null}
        {formatExactAmount(fact.value, currency)}
      </p>
      <p className="break-all font-mono text-[11px] text-ink-muted">{fact.tag}</p>
      {ownDates ? (
        <p className="text-[11px] text-ink-subtle">
          {formatDay(fact.start)} to {formatDay(fact.end)}
        </p>
      ) : null}
      <FilingLink data={data} accession={fact.filing} />
    </li>
  );
}

function FilingLink({ data, accession }: { data: FinancialsResponse; accession: string }) {
  const filing = data.filings[accession];
  if (!filing) return null;
  const text = `${filing.form} filed ${formatDay(filing.filed)}`;
  if (filing.url === null) {
    return <p className="text-[11px] text-caution">{text} (fictional)</p>;
  }
  return (
    <a
      href={filing.url}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1 text-[11px] text-accent hover:underline"
    >
      {text}
      <ExternalLink aria-hidden className="size-3" />
      <span className="sr-only">(opens sec.gov in a new tab)</span>
    </a>
  );
}

function RatioSource({
  data,
  row,
  column,
  onSelectRow,
}: {
  data: FinancialsResponse;
  row: Extract<FinancialRow, { kind: "ratio" }>;
  column: number;
  onSelectRow: (rowId: string) => void;
}) {
  return (
    <Section title="Calculated">
      <p className="text-[12px] text-ink-muted">{row.ratio.formula}</p>
      <ul className="mt-2 space-y-1">
        {row.ratio.values[column].inputs.map((input) => (
          <li key={input.label}>
            <button
              type="button"
              onClick={() => onSelectRow(input.metric)}
              className="flex w-full cursor-pointer flex-wrap items-baseline justify-between gap-x-3 text-left text-[12px] text-accent hover:underline"
            >
              {input.label}
              <span className="font-mono tabular-nums text-ink">
                {formatExactAmount(input.value, data.currency)}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-1.5 text-[11px] text-ink-subtle">{title}</h3>
      {children}
    </section>
  );
}

function exactText(row: FinancialRow, value: number | null, currency: string | null): string {
  if (row.unit === "percent") return formatTablePercent(value);
  if (row.unit === "multiple") return formatTableMultiple(value);
  return formatExactAmount(value, row.unit === "shares" ? null : currency);
}
