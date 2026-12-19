"use client";

import { useCallback, useState } from "react";

import { CompsTable } from "@/components/comps/comps-table";
import { ImpliedValues } from "@/components/comps/implied-values";
import { MultipleChart } from "@/components/comps/multiple-chart";
import { PriceKeyHelp } from "@/components/dashboard/data-sources-panel";
import { NumberField } from "@/components/dcf/number-field";
import { NoteList } from "@/components/financials/figure-details";
import { useSystemStatus } from "@/components/providers/system-status";
import { CompanyPicker } from "@/components/search/company-search";
import { Notice } from "@/components/ui/notice";
import { Panel } from "@/components/ui/panel";
import { SaveButton } from "@/components/ui/save-button";
import { useCalculation } from "@/hooks/use-calculation";
import { ApiError, compareCompanies } from "@/lib/api/client";
import type { CompsRequest, CompsResponse, CompsRow, SavedResponse } from "@/lib/api/types";
import {
  addPeer,
  type CompsForm,
  leftOut,
  MILLIONS,
  MOST_PEERS,
  needsDebt,
  peersHref,
  removePeer,
  setEntry,
  toRequest,
} from "@/lib/comps";
import { cx } from "@/lib/cx";
import { formatDay, formatUtcTimestamp } from "@/lib/format";
import { companyHref } from "@/lib/modules";

/** The comparison. Every change goes to the backend, which calculates all multiples and values. */
export function CompsWorkspace({
  data: initial,
  entries,
  saved,
  isMock,
}: {
  data: CompsResponse;
  entries: CompsRequest; // what `data` was calculated with
  saved: SavedResponse;
  isMock: boolean;
}) {
  const target = initial.target.ticker;
  const [form, setForm] = useState<CompsForm>(entries);
  const request = toRequest(form, target);
  const [initialRequest] = useState(request);
  const isEmpty = [request.peers, Object.keys(request.prices), Object.keys(request.debts)].every(
    (entries) => entries.length === 0,
  );
  const { status } = useSystemStatus();

  const calculate = useCallback(
    async (request: CompsRequest, signal: AbortSignal) => {
      const answer = await compareCompanies(target, request, signal);
      if (answer === null) throw new ApiError("This company isn't in the directory anymore.", 404);
      return answer;
    },
    [target],
  );
  const { result, error, isPending } = useCalculation(calculate, request, {
    inputs: initialRequest,
    result: initial,
  });

  function changePeers(next: CompsForm) {
    setForm(next);
    // Keeps the peers after a reload or in a bookmark, without loading the page again.
    window.history.replaceState(null, "", peersHref(`${companyHref(target)}/comps`, next.peers));
  }

  // After an error the last good table stays, so that the entry behind it can be corrected.
  const [lastGood, setLastGood] = useState(initial);
  if (result !== null && result !== lastGood) setLastGood(result);
  const data = result ?? lastGood;
  const rows = [data.target, ...data.peers];
  const withoutDebt = rows.filter(needsDebt);
  const missingClasses = isPending ? [] : leftOut(form.peers, data);
  const needsKey =
    !isMock && status !== null && !status.public_mode && !status.market_data.is_configured;

  return (
    <div className="space-y-4">
      {needsKey ? (
        <Notice>
          <p className="text-ink">Share prices aren&apos;t connected yet.</p>
          <PriceKeyHelp />
        </Notice>
      ) : null}
      <Panel
        title="Companies"
        flush
        actions={
          <>
            <SaveButton
              ticker={target}
              kind="comps"
              model={isEmpty ? null : request}
              initial={saved}
            />
            <div className="w-40 sm:w-72">
              <CompanyPicker
                label="Add a peer by ticker or name"
                placeholder={
                  form.peers.length < MOST_PEERS ? "Add a peer" : `At most ${MOST_PEERS} peers`
                }
                onChoose={(company) => changePeers(addPeer(form, company.ticker, target))}
              />
            </div>
          </>
        }
      >
        <div aria-busy={isPending} className={cx(isPending && "opacity-60")}>
          <CompsTable
            data={data}
            form={form}
            onPrice={(ticker, value) =>
              setForm((current) => setEntry(current, "prices", ticker, value))
            }
            onRemove={(ticker) => changePeers(removePeer(form, ticker))}
          />
        </div>
        <div className="space-y-3 border-t border-line p-3">
          <p className="text-[11px] leading-4 text-ink-subtle">
            NM: not meaningful, for example because of a loss. These multiples aren&apos;t part of
            the statistics, and neither is {target} itself. Results cover the last twelve reported
            months.
          </p>
          {missingClasses.length > 0 ? (
            <p className="text-[12px] text-ink-muted">
              Left out, because another share class of the same company is already there:{" "}
              {missingClasses.join(", ")}.
            </p>
          ) : null}
          {error ? <Notice tone="error">{error}</Notice> : null}
          {data.notes.length > 0 ? <NoteList notes={data.notes} /> : null}
        </div>
      </Panel>

      {withoutDebt.length > 0 ? (
        <Panel title="Debt to enter, in millions">
          <p className="mb-2 max-w-3xl text-[12px] leading-5 text-ink-muted">
            These reports show no debt. That often means there is none, but the app doesn&apos;t
            assume it. Check the balance sheet and enter the amount, or 0. Without it there is no
            enterprise value.
          </p>
          <ul className="flex flex-wrap gap-x-6 gap-y-2">
            {withoutDebt.map(({ ticker, currency }) => (
              <li key={ticker} className="flex items-center gap-2 text-[13px]">
                <span className="font-mono text-ink">{ticker}</span>
                <NumberField
                  label={`Total debt of ${ticker} in millions`}
                  value={form.debts[ticker] ?? null}
                  unit={MILLIONS}
                  onChange={(value) =>
                    setForm((current) => setEntry(current, "debts", ticker, value))
                  }
                  className="w-28"
                />
                <span className="text-[11px] text-ink-subtle">{currency}</span>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}

      {data.peers.length > 0 ? (
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <Panel title={`Value per share of ${target} at peer multiples`} flush>
            <ImpliedValues data={data} />
            <p className="border-t border-line p-3 text-[11px] leading-4 text-ink-subtle">
              Low and high are the peers&apos; 25th and 75th percentile. This shows how the market
              values similar companies. If it&apos;s wrong about them, it&apos;s wrong here too.
            </p>
          </Panel>
          <Panel title="Multiples compared">
            <MultipleChart data={data} />
          </Panel>
        </div>
      ) : null}

      <Panel title="About these figures">
        <ul className="space-y-3">
          {rows.map((row) => (
            <RowNotes key={row.ticker} row={row} needsKey={needsKey} />
          ))}
        </ul>
      </Panel>
    </div>
  );
}

/** Period, age of the price, and everything to keep in mind about one company. */
function RowNotes({ row, needsKey }: { row: CompsRow; needsKey: boolean }) {
  const { price } = row;
  const facts = [
    row.period ? `Figures: ${row.period} (${formatDay(row.period_end)})` : row.problem,
    price.origin === "market" && `Price of ${formatUtcTimestamp(price.as_of)}`,
    price.origin === "user" && "Price entered by you",
    // The missing key is explained once, at the top of the page.
    price.origin === "none" && row.currency === "USD" && needsKey ? "No price yet" : price.problem,
    price.value !== null && row.problem,
  ].filter(Boolean);
  return (
    <li className="text-[12px] leading-5">
      <p className="text-ink-muted">
        <span className="font-mono font-medium text-ink">{row.ticker}</span> {facts.join(". ")}
      </p>
      {row.notes.length > 0 ? (
        <div className="mt-1">
          <NoteList notes={row.notes} />
        </div>
      ) : null}
    </li>
  );
}
