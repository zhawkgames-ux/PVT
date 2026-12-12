"use client";

import { Trash2 } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Panel } from "@/components/ui/panel";
import type { AnswerClaim, AnswerFigure, ResearchAnswer } from "@/lib/api/types";
import { formatDay, formatUtcTimestamp } from "@/lib/format";
import { answerTitle, costText, formatFigure, removedText } from "@/lib/research";

/** One answer. Every claim shows the figures and quotes it rests on. */
export function AnswerCard({
  answer,
  companyPath,
  onDelete,
}: {
  answer: ResearchAnswer;
  companyPath: string;
  onDelete: () => void;
}) {
  const title = answerTitle(answer);
  const removed = removedText(answer.removed);
  const cost = costText(answer.cost_usd);
  return (
    <Panel
      title="Answer"
      actions={
        <>
          <Badge>AI-written</Badge>
          <button
            type="button"
            onClick={onDelete}
            aria-label={`Delete the answer: ${title}`}
            className="rounded p-1 text-ink-subtle hover:text-ink"
          >
            <Trash2 aria-hidden className="size-3.5" />
          </button>
        </>
      }
    >
      <h3 className="break-words text-[15px] font-semibold text-ink">{title}</h3>
      {answer.claims.length > 0 ? (
        <ul className="mt-3 space-y-4">
          {answer.claims.map((claim, index) => (
            <li key={index} className="border-l-2 border-line-strong pl-3">
              <Claim claim={claim} answer={answer} companyPath={companyPath} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-[13px] leading-5 text-ink-muted">
          {removed
            ? "No part of the answer passed the source checks, so there is nothing to show."
            : "The company's figures and annual report don't answer this question."}
        </p>
      )}
      <div className="mt-4 space-y-1 border-t border-line pt-3 text-[11px] leading-4 text-ink-subtle">
        {removed ? <p>{removed}</p> : null}
        {answer.left_out.length > 0 ? (
          <p>Too long to include: {answer.left_out.join(", ")}.</p>
        ) : null}
        <p>
          {answer.model}, {formatUtcTimestamp(answer.asked_at)}
          {cost ? `, ${cost}` : ""}
          {answer.report_period_end
            ? `. Annual report for the year to ${formatDay(answer.report_period_end)}`
            : ""}
        </p>
      </div>
    </Panel>
  );
}

function Claim({
  claim,
  answer,
  companyPath,
}: {
  claim: AnswerClaim;
  answer: ResearchAnswer;
  companyPath: string;
}) {
  return (
    <>
      <p className="max-w-3xl text-[14px] leading-6 text-ink">
        {claim.parts.map((part, index) =>
          typeof part === "string" ? (
            part
          ) : (
            <Figure key={index} figure={part} answer={answer} companyPath={companyPath} />
          ),
        )}
      </p>
      {claim.quotes.map((quote) => (
        <blockquote
          key={quote.text}
          className="mt-1.5 max-w-3xl text-[12px] leading-5 text-ink-muted"
        >
          “{quote.text}”{" "}
          {answer.report_url && quote.section_title !== "Notes on the DCF assumptions" ? (
            <a
              href={answer.report_url}
              target="_blank"
              rel="noreferrer"
              className="whitespace-nowrap text-accent hover:underline"
            >
              10-K, {quote.section_title}
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
          ) : (
            <span className="text-ink-subtle">{quote.section_title}</span>
          )}
        </blockquote>
      ))}
    </>
  );
}

/** A stored figure. It links to the filing, or to the page of this app that explains it. */
function Figure({
  figure,
  answer,
  companyPath,
}: {
  figure: AnswerFigure;
  answer: ResearchAnswer;
  companyPath: string;
}) {
  const text = formatFigure(figure, answer.currency);
  const source = `${figure.label}, ${figure.period}${figure.is_doubtful ? " (doubtful)" : ""}`;
  const style =
    "font-mono text-[13px] font-medium tabular-nums text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent";
  return figure.url ? (
    <a href={figure.url} target="_blank" rel="noreferrer" title={source} className={style}>
      {text}
      <span className="sr-only"> ({source}, opens the filing in a new tab)</span>
    </a>
  ) : (
    <Link href={`${companyPath}/${figure.page}`} title={source} className={style}>
      {text}
      <span className="sr-only"> ({source})</span>
    </Link>
  );
}
