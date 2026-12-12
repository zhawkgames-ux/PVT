"use client";

import { Printer } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState, useTransition } from "react";

import { NoteList } from "@/components/financials/figure-details";
import { buttonClass } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Panel } from "@/components/ui/panel";
import { SaveButton } from "@/components/ui/save-button";
import { Stat } from "@/components/ui/stat";
import { RangeChart } from "@/components/valuation/range-chart";
import { ScenarioTable } from "@/components/valuation/scenario-table";
import { useCalculation } from "@/hooks/use-calculation";
import { ApiError, errorMessage, getValuation, saveModel } from "@/lib/api/client";
import type { SavedResponse, SavedScenarios, ValuationResponse } from "@/lib/api/types";
import { distanceText } from "@/lib/comps";
import { LABELS } from "@/lib/dcf";
import { formatDay, formatPercent, formatPrice, formatUtcTimestamp } from "@/lib/format";
import { companyHref } from "@/lib/modules";
import {
  firstAndLast,
  METHOD_LABELS,
  ORIGINS,
  positionSummary,
  type ScenarioForm,
  setShift,
  toScenarios,
} from "@/lib/valuation";

/** All methods next to each other. Only the scenarios are edited here. */
export function ValuationWorkspace({
  data: initial,
  saved,
}: {
  data: ValuationResponse;
  saved: SavedResponse;
}) {
  const { ticker } = initial.company;
  const { bear, bull } = initial.scenarios;
  const [starting] = useState<SavedScenarios | null>(
    bear && bull ? { bear: bear.shifts, bull: bull.shifts } : null,
  );
  const [form, setForm] = useState<ScenarioForm | null>(starting);
  const scenarios = form && toScenarios(form);

  const calculate = useCallback(
    async (inputs: SavedScenarios, signal: AbortSignal) => {
      const answer = await getValuation(ticker, inputs, signal);
      if (answer === null) throw new ApiError("This company isn't in the directory anymore.", 404);
      return answer;
    },
    [ticker],
  );
  const { result, error, isPending } = useCalculation(calculate, scenarios, {
    inputs: starting,
    result: initial,
  });
  const data = result ?? initial;
  const { currency, price } = data;
  const { base } = data.scenarios;
  const ownPath = companyHref(ticker);
  const isGeneral =
    initial.scenarios_are_general && JSON.stringify(form) === JSON.stringify(starting);
  const problems = (["bear", "base", "bull"] as const).flatMap((name) => {
    const problem = data.scenarios[name]?.problem;
    return problem ? [`${name[0].toUpperCase()}${name.slice(1)}: ${problem}`] : [];
  });

  return (
    <div className="space-y-4">
      <Panel
        title="Summary"
        actions={
          <button
            type="button"
            onClick={() => window.print()}
            className={`${buttonClass} print:hidden`}
          >
            <Printer aria-hidden className="size-3.5" /> Print or save as PDF
          </button>
        }
      >
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 lg:grid-cols-4 print:grid-cols-4">
          <Stat
            label="Share price"
            value={formatPrice(price.value, currency)}
            note={
              price.origin === "market"
                ? formatUtcTimestamp(price.as_of)
                : price.origin === "user"
                  ? `Entered by you${data.saved_at.comps ? `, ${formatDay(data.saved_at.comps)}` : ""}`
                  : "Enter it on the Comps page"
            }
          />
          <Stat
            label="DCF value per share"
            value={formatPrice(base?.value_per_share, currency)}
            note={data.valuation_date ? `As of ${formatDay(data.valuation_date)}` : "No DCF"}
          />
          <Stat
            label="DCF compared with the price"
            value={distanceText(base?.to_price ?? null)}
            note={
              data.saved_at.dcf ? "With your saved assumptions" : "With the starting assumptions"
            }
          />
          <Stat
            label="Peers used"
            value={data.peers.length}
            note={
              data.peers_origin === "suggested"
                ? "Suggested, not chosen by you"
                : data.peers.join(", ") || "Choose them on the Comps page"
            }
          />
        </dl>
      </Panel>

      <Panel title={`Value per share by method${currency ? `, in ${currency}` : ""}`}>
        <RangeChart data={data} />
        {positionSummary(data.methods) ? (
          <p className="mt-3 border-t border-line pt-3 text-[13px] text-ink-muted">
            {positionSummary(data.methods)} Ranges that disagree are normal: each method answers a
            different question.
          </p>
        ) : null}
      </Panel>

      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[3fr_2fr]">
        <Panel
          title="Scenarios"
          flush
          actions={
            scenarios && !isGeneral ? (
              <>
                {saved.scenarios ? <GeneralValuesButton ticker={ticker} /> : null}
                <SaveButton ticker={ticker} kind="scenarios" model={scenarios} initial={saved} />
              </>
            ) : null
          }
        >
          {form ? (
            <>
              <div aria-busy={isPending} className={isPending ? "opacity-60" : undefined}>
                <ScenarioTable
                  data={data}
                  form={form}
                  onChange={(scenario, name, value) =>
                    setForm((current) => current && setShift(current, scenario, name, value))
                  }
                />
              </div>
              <div className="space-y-2 border-t border-line p-3 text-[12px] leading-5 text-ink-muted empty:hidden">
                {isGeneral ? (
                  <p>
                    <span className="text-ink">General values:</span> 2 points of growth, a tenth of
                    the margin and 1 point of WACC. They aren&apos;t a view on {ticker}. Replace
                    them with what you think could go worse or better.
                  </p>
                ) : null}
                {scenarios === null ? (
                  <p className="text-down">Enter a number between -100 and 100 in every field.</p>
                ) : null}
                {problems.map((problem) => (
                  <p key={problem} className="text-down">
                    {problem}
                  </p>
                ))}
                {error ? <Notice tone="error">{error}</Notice> : null}
              </div>
            </>
          ) : (
            <p className="p-3 text-[13px] text-ink-muted">
              {data.methods.find(({ id }) => id === "scenarios")?.reason}
            </p>
          )}
        </Panel>

        <Panel title="Base assumptions">
          {base ? (
            <Assumptions data={data} />
          ) : (
            <p className="text-[13px] text-ink-muted">No DCF.</p>
          )}
          <p className="mt-3 text-[12px] print:hidden">
            <Link href={`${ownPath}/dcf`} className="text-accent hover:underline">
              Change them in the DCF
            </Link>{" "}
            ·{" "}
            <Link href={`${ownPath}/comps`} className="text-accent hover:underline">
              Change the peers
            </Link>
          </p>
        </Panel>
      </div>

      <Panel title="How to read this">
        <ul className="max-w-4xl list-disc space-y-1.5 pl-4 text-[12px] leading-5 text-ink-muted">
          <li>
            <span className="text-ink">{METHOD_LABELS.dcf}:</span> the base DCF with a WACC up to 1
            point and a terminal growth up to 0.5 points higher or lower. The gap in the bar is the
            base result.
          </li>
          <li>
            <span className="text-ink">{METHOD_LABELS.scenarios}:</span> from the lowest to the
            highest of the three scenarios. They aren&apos;t the worst and best possible outcome.
          </li>
          <li>
            <span className="text-ink">Multiples:</span> {ticker}&apos;s own figures at the
            multiples of its peers
            {data.peers.length > 0 ? ` (${data.peers.join(", ")})` : ""}. The gap is the median.
          </li>
          <li>
            There is deliberately no average of all methods. It would look precise and hide how much
            they differ.
          </li>
          <li>Not investment advice. Reported figures: {data.source.provider_name}.</li>
        </ul>
        {data.notes.length > 0 ? (
          <div className="mt-3 border-t border-line pt-3">
            <NoteList notes={data.notes} />
          </div>
        ) : null}
      </Panel>
    </div>
  );
}

/** Removes the saved scenarios. The page then loads again with general values. */
function GeneralValuesButton({ ticker }: { ticker: string }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();

  const remove = () =>
    startTransition(async () => {
      setError(null);
      try {
        await saveModel(ticker, "scenarios", null);
        router.refresh();
      } catch (reason) {
        setError(errorMessage(reason));
      }
    });

  return (
    <>
      {error ? (
        <span role="alert" className="text-[12px] text-down">
          {error}
        </span>
      ) : null}
      <button
        type="button"
        disabled={isPending}
        onClick={remove}
        className={`${buttonClass} print:hidden`}
      >
        Use general values
      </button>
    </>
  );
}

function Assumptions({ data }: { data: ValuationResponse }) {
  const { base } = data.scenarios;
  const rows = (Object.keys(LABELS) as Array<keyof typeof LABELS>).flatMap((name) => {
    const assumption = data.assumptions[name];
    if (!assumption || !base) return [];
    const value =
      name === "revenue_growth"
        ? firstAndLast(base.revenue_growth, formatPercent)
        : name === "ebit_margin"
          ? firstAndLast(base.ebit_margin, formatPercent)
          : formatPercent(assumption.value);
    return [{ name, value, origin: ORIGINS[assumption.origin] }];
  });
  return (
    <dl className="space-y-1.5 text-[12px]">
      {rows.map(({ name, value, origin }) => (
        <div key={name} className="flex items-baseline justify-between gap-3">
          <dt className="text-ink-muted">
            {LABELS[name]} <span className="text-[11px] text-ink-subtle">· {origin}</span>
          </dt>
          <dd className="whitespace-nowrap font-mono tabular-nums text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
