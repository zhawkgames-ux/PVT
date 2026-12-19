"use client";

import { useState } from "react";

import { AnswerCard } from "@/components/research/answer-card";
import { ChangesTable } from "@/components/research/changes-table";
import { AssistantKeyHelp } from "@/components/dashboard/data-sources-panel";
import { buttonClass } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { useSystemStatus } from "@/components/providers/system-status";
import { Panel } from "@/components/ui/panel";
import { askAssistant, deleteAnswer, errorMessage } from "@/lib/api/client";
import type { ResearchResponse, ResearchTopic } from "@/lib/api/types";
import { formatDay } from "@/lib/format";
import { companyHref } from "@/lib/modules";
import { canAsk, TOPICS } from "@/lib/research";

const LONGEST_QUESTION = 500;

/** Notable changes found by fixed rules, and an assistant that has to prove what it says. */
export function ResearchWorkspace({ data }: { data: ResearchResponse }) {
  const { ticker } = data.company;
  const { assistant, report } = data;
  const [answers, setAnswers] = useState(data.answers);
  const [used, setUsed] = useState(assistant.used);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState<ResearchTopic | null>(null);
  const [error, setError] = useState<string | null>(null);
  const isPublic = useSystemStatus().status?.public_mode ?? false;
  const isBlocked = !assistant.is_configured || pending !== null || used >= assistant.limit;

  async function ask(topic: ResearchTopic) {
    setPending(topic);
    setError(null);
    try {
      const answer = await askAssistant(ticker, topic, topic === "question" ? question.trim() : "");
      setAnswers((current) => [answer, ...current]);
      setUsed((count) => count + 1);
      if (topic === "question") setQuestion("");
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(null);
    }
  }

  async function remove(id: number) {
    setError(null);
    try {
      await deleteAnswer(ticker, id);
      setAnswers((current) => current.filter((answer) => answer.id !== id));
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <div className="space-y-4">
      <Panel title="Notable changes" flush>
        {data.changes.length > 0 ? (
          <ChangesTable changes={data.changes} currency={data.currency} />
        ) : (
          <p className="p-3 text-[13px] text-ink-muted">
            {data.message ?? "No figure moved more than usual compared with the year before."}
          </p>
        )}
        <p className="border-t border-line p-3 text-[12px] leading-5 text-ink-subtle">
          Found by fixed rules, without AI: for example a margin that moved by 4 points or more, or
          debt that changed by a quarter.
        </p>
      </Panel>

      <Panel title={`Ask about ${ticker}`}>
        {assistant.is_configured ? null : (
          <Notice className="mb-3">
            {isPublic ? (
              <p>
                The assistant is switched off in this public version, because every question costs
                money. The notable changes above work without it.
              </p>
            ) : (
              <AssistantKeyHelp />
            )}
          </Notice>
        )}
        {data.report_problem ? (
          <p className="mb-3 text-[13px] leading-5 text-ink-muted">{data.report_problem}</p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          {TOPICS.map((topic) => (
            <button
              key={topic.id}
              type="button"
              disabled={isBlocked || !canAsk(topic, data)}
              onClick={() => ask(topic.id)}
              className={buttonClass}
            >
              {topic.label}
            </button>
          ))}
        </div>
        <form
          className="mt-3 flex flex-col gap-2 sm:flex-row"
          onSubmit={(event) => {
            event.preventDefault();
            if (question.trim() && !isBlocked) void ask("question");
          }}
        >
          <input
            type="text"
            aria-label={`Your question about ${ticker}`}
            placeholder="Or ask your own question"
            value={question}
            maxLength={LONGEST_QUESTION}
            disabled={!assistant.is_configured}
            onChange={(event) => setQuestion(event.target.value)}
            className="h-8 min-w-0 shrink-0 rounded-md sm:flex-1 sm:shrink border border-line-strong bg-panel-raised px-2.5 text-[13px] text-ink placeholder:text-ink-subtle disabled:cursor-not-allowed disabled:opacity-60"
          />
          <button type="submit" disabled={isBlocked || !question.trim()} className={buttonClass}>
            Ask
          </button>
        </form>
        <div aria-live="polite">
          {pending ? (
            <p className="mt-3 text-[13px] text-ink-muted">
              Reading the sources and checking the answer. This can take a minute or two…
            </p>
          ) : null}
          {error ? (
            <Notice tone="error" className="mt-3">
              {error}
            </Notice>
          ) : null}
        </div>
        <div className="mt-3 space-y-1 text-[12px] leading-5 text-ink-subtle">
          {report ? (
            <p>
              It reads the{" "}
              <a
                href={report.url}
                target="_blank"
                rel="noreferrer"
                className="text-accent hover:underline"
              >
                annual report (10-K)
                <span className="sr-only"> (opens in a new tab)</span>
              </a>{" "}
              for the year to {formatDay(report.period_end)}, the figures of the last six years and
              five quarters, and your saved DCF. Each question stands alone.
            </p>
          ) : null}
          <p>
            Your question and these sources go to Anthropic, the maker of Claude. Share prices are
            not sent. {used} of {assistant.limit} questions used in the last 24 hours.
          </p>
        </div>
      </Panel>

      {answers.map((answer) => (
        <AnswerCard
          key={answer.id}
          answer={answer}
          companyPath={companyHref(ticker)}
          onDelete={() => void remove(answer.id)}
        />
      ))}

      <Panel title="How answers are checked">
        <ul className="max-w-4xl list-disc space-y-1.5 pl-4 text-[12px] leading-5 text-ink-muted">
          <li>
            <span className="text-ink">Figures</span> from the statements and the DCF are filled in
            by this app. The AI only chooses which one to show.
          </li>
          <li>
            <span className="text-ink">Quotes</span> have to be in the annual report word for word,
            and any other number has to be in a quote. Claims that fail are left out.
          </li>
          <li>
            <span className="text-ink">Not checked:</span> whether a claim reads its quote
            correctly, and whether something important is missing. Compare the claim with the quote
            below it.
          </li>
          <li>For research and education. Not investment advice.</li>
        </ul>
      </Panel>
    </div>
  );
}
