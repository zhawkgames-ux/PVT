"use client";

import { Fragment, useState } from "react";

import { InputRow } from "@/components/dcf/input-row";
import { ProjectionTable } from "@/components/dcf/projection-table";
import { SensitivityTable } from "@/components/dcf/sensitivity-table";
import { NoteList } from "@/components/financials/figure-details";
import { buttonClass } from "@/components/ui/button";
import { SaveButton } from "@/components/ui/save-button";
import { Notice } from "@/components/ui/notice";
import { Panel } from "@/components/ui/panel";
import { Stat } from "@/components/ui/stat";
import { useCalculation } from "@/hooks/use-calculation";
import { calculateDcf } from "@/lib/api/client";
import type { CompanyDcfResponse, DcfStart, DcfValueName, SavedResponse } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import {
  type DcfForm,
  type FieldUnit,
  fromSaved,
  horizons,
  isChanged,
  listNames,
  missingInBridge,
  PERCENT,
  setSingle,
  setYearly,
  type SingleName,
  startingForm,
  toInputs,
  toSaved,
} from "@/lib/dcf";
import {
  amountScale,
  formatCompactAmount,
  formatDay,
  formatPercent,
  formatPrice,
  formatScaled,
} from "@/lib/format";

const RATES: SingleName[] = [
  "wacc",
  "terminal_growth",
  "tax_rate",
  "depreciation_rate",
  "capex_rate",
  "working_capital_rate",
  "terminal_depreciation_share",
];
const BRIDGE_ITEMS: Array<[SingleName, "+" | "−"]> = [
  ["cash", "+"],
  ["investments", "+"],
  ["debt", "−"],
  ["preferred_stock", "−"],
  ["outside_owners", "−"],
];
const MILLIONS_OF_SHARES: FieldUnit = { perUnit: 1e-6, digits: 3, suffix: "" };

/** The editable model. Every change is sent to the backend, which calculates the result. */
export function DcfWorkspace({
  data,
  start,
  saved,
}: {
  data: CompanyDcfResponse;
  start: DcfStart;
  saved: SavedResponse | null;
}) {
  const [form, setForm] = useState(() => fromSaved(saved?.dcf ?? null, start));
  const [open, setOpen] = useState<DcfValueName | "">("");
  const [resets, setResets] = useState(0); // a new key clears half-typed text in the fields
  const [initialInputs] = useState(() => toInputs(startingForm(start), start).inputs);

  const { inputs, missing } = toInputs(form, start);
  const { result, error, isPending } = useCalculation(calculateDcf, inputs, {
    inputs: initialInputs,
    result: data.result,
  });
  const unknown = missingInBridge(form);
  const { currency } = data;
  const scale = amountScale([start.values.base_revenue.value]);
  const money: FieldUnit = { perUnit: 1 / scale.divisor, digits: 3, suffix: "" };

  const row = (name: SingleName, unit: FieldUnit, sign?: "+" | "−" | "÷") => (
    <InputRow
      key={name}
      data={data}
      name={name}
      start={start.values[name]}
      value={form.single[name]}
      unit={unit}
      sign={sign}
      isOpen={open === name}
      onOpen={() => setOpen(name)}
      onChange={(value) => setForm((current) => setSingle(current, name, value))}
    />
  );

  return (
    <div className="space-y-4">
      <Panel
        title="Result"
        actions={
          <>
            {isChanged(form, start) ? (
              <button
                type="button"
                className={buttonClass}
                onClick={() => {
                  setForm(startingForm(start));
                  setOpen("");
                  setResets((count) => count + 1);
                }}
              >
                Reset all
              </button>
            ) : null}
            <SaveButton
              ticker={data.company.ticker}
              kind="dcf"
              model={toSaved(form, start)}
              initial={saved}
            />
          </>
        }
      >
        <dl
          aria-live="polite"
          aria-busy={isPending}
          className={cx(
            "grid grid-cols-2 gap-x-6 gap-y-4 lg:grid-cols-4",
            isPending && "opacity-60",
          )}
        >
          <Stat
            label="Value per share"
            value={formatPrice(result?.value_per_share, currency)}
            note={
              result && unknown.length > 0
                ? `Enter: ${listNames(unknown)}`
                : `As of ${formatDay(start.valuation_date)}`
            }
          />
          <Stat
            label="Equity value"
            value={formatCompactAmount(result?.equity_value, currency)}
            note="What belongs to the shareholders"
          />
          <Stat
            label="Enterprise value"
            value={formatCompactAmount(result?.enterprise_value, currency)}
            note="The business, before cash and debt"
          />
          <Stat
            label="Part from later years"
            value={formatPercent(result?.terminal_share, 0)}
            note={
              result?.terminal_ebitda_multiple && result.terminal_ebitda_multiple > 0
                ? `Terminal value is ${result.terminal_ebitda_multiple.toFixed(1)}x EBITDA`
                : null
            }
          />
        </dl>
        {missing.length > 0 ? (
          <Notice className="mt-4">To calculate the value, enter: {listNames(missing)}.</Notice>
        ) : null}
        {error ? (
          <Notice tone="error" className="mt-4">
            {error}
          </Notice>
        ) : null}
        {result && result.notes.length > 0 ? (
          <div className="mt-4 border-t border-line pt-3">
            <NoteList notes={result.notes} />
          </div>
        ) : null}
      </Panel>

      <Fragment key={resets}>
        <Panel
          title="Projection"
          flush
          actions={
            <HorizonChoice
              choices={horizons(start)}
              selected={form.horizon}
              onSelect={(horizon) => setForm((current) => ({ ...current, horizon }))}
            />
          }
        >
          <ProjectionTable
            data={data}
            start={start}
            form={form}
            result={result}
            scale={scale}
            open={open}
            onOpen={setOpen}
            onChange={(name, year, value) =>
              setForm((current) => setYearly(current, name, year, value, name === "ebit_margin"))
            }
          />
        </Panel>

        <div className="grid items-start gap-4 lg:grid-cols-2">
          <Panel title="Other assumptions">
            {RATES.map((name) => row(name, PERCENT))}
            <MidYearChoice form={form} onChange={setForm} />
          </Panel>

          <div className="min-w-0 space-y-4">
            <Panel title={`From business to share, ${currency ?? "amounts"} in ${scale.label}`}>
              <Line
                label="Projected years, value today"
                amount={formatScaled(result?.present_value_of_years, scale)}
              />
              <Line
                label="Later years, value today"
                amount={formatScaled(result?.present_value_of_terminal, scale)}
                sign="+"
              />
              <Line
                label="Enterprise value"
                amount={formatScaled(result?.enterprise_value, scale)}
                isTotal
              />
              {BRIDGE_ITEMS.map(([name, sign]) => row(name, money, sign))}
              <Line
                label="Equity value"
                amount={formatScaled(result?.equity_value, scale)}
                isTotal
              />
              {row("diluted_shares", MILLIONS_OF_SHARES, "÷")}
              <p className="-mt-1 pl-4 text-[11px] text-ink-subtle">in millions</p>
              <Line
                label="Value per share"
                amount={formatPrice(result?.value_per_share, currency)}
                isTotal
              />
            </Panel>
            {result ? (
              <Panel title="Sensitivity" flush>
                <SensitivityTable table={result.sensitivity} currency={currency} />
              </Panel>
            ) : null}
          </div>
        </div>
      </Fragment>
    </div>
  );
}

/** A calculated amount between the inputs of the bridge. */
function Line({
  label,
  amount,
  sign,
  isTotal = false,
}: {
  label: string;
  amount: string;
  sign?: "+";
  isTotal?: boolean;
}) {
  return (
    <div
      className={cx(
        "flex items-center justify-between gap-3 text-[13px]",
        isTotal
          ? "my-1 border-t border-line py-1.5 font-semibold text-ink"
          : "py-1.5 text-ink-muted",
      )}
    >
      <span>
        {isTotal ? null : (
          <span className="inline-block w-4 font-mono text-ink-subtle">{sign}</span>
        )}
        {label}
      </span>
      <span className="pr-2 font-mono tabular-nums text-ink">{amount}</span>
    </div>
  );
}

function HorizonChoice({
  choices,
  selected,
  onSelect,
}: {
  choices: number[];
  selected: number;
  onSelect: (years: number) => void;
}) {
  return (
    <div
      role="group"
      aria-label="Length of the projection"
      className="inline-flex rounded-md border border-line-strong bg-panel-raised p-0.5"
    >
      {choices.map((years) => (
        <button
          key={years}
          type="button"
          aria-pressed={years === selected}
          onClick={() => onSelect(years)}
          className={cx(
            "cursor-pointer rounded px-2.5 py-0.5 text-[12px] font-medium",
            years === selected ? "bg-line-strong text-ink" : "text-ink-muted hover:text-ink",
          )}
        >
          {years} years
        </button>
      ))}
    </div>
  );
}

function MidYearChoice({ form, onChange }: { form: DcfForm; onChange: (form: DcfForm) => void }) {
  return (
    <label className="mt-2 flex cursor-pointer items-start gap-2 border-t border-line pt-3 text-[13px] text-ink-muted">
      <input
        type="checkbox"
        checked={form.midYear}
        onChange={(event) => onChange({ ...form, midYear: event.target.checked })}
        className="mt-0.5 size-4 accent-accent"
      />
      <span>
        Cash arrives evenly over the year
        <span className="block text-[12px] text-ink-subtle">
          Discounts each year from its middle. Otherwise all cash counts as arriving at year-end.
        </span>
      </span>
    </label>
  );
}
