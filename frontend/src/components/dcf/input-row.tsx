"use client";

import { NumberField } from "@/components/dcf/number-field";
import { CautionMark, hasCaution, kindTag, ValueSource } from "@/components/dcf/value-source";
import type { CompanyDcfResponse, StartingValue } from "@/lib/api/types";
import { type Entry, type FieldUnit, LABELS, type SingleName } from "@/lib/dcf";

/** A labelled input. While it's selected, the source of its starting value is shown below. */
export function InputRow({
  data,
  name,
  start,
  value,
  unit,
  sign,
  isOpen,
  onOpen,
  onChange,
}: {
  data: CompanyDcfResponse;
  name: SingleName;
  start: StartingValue;
  value: Entry;
  unit: FieldUnit;
  /** In a sum: whether the amount is added, subtracted, or divides the result. */
  sign?: "+" | "−" | "÷";
  isOpen: boolean;
  onOpen: () => void;
  onChange: (value: Entry) => void;
}) {
  const tag = kindTag(start, value !== start.value);
  return (
    <div className="py-1">
      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          aria-expanded={isOpen}
          onClick={onOpen}
          className="min-w-0 cursor-pointer text-left text-[13px] leading-5 text-ink-muted hover:text-ink"
        >
          {sign ? <span className="inline-block w-4 font-mono text-ink-subtle">{sign}</span> : null}
          {LABELS[name]}
          {tag ? <span className="text-[11px] text-ink-subtle"> · {tag}</span> : null}
          {hasCaution(start) ? (
            <span className="ml-1 inline-block align-[-1px]">
              <CautionMark />
            </span>
          ) : null}
        </button>
        <NumberField
          label={LABELS[name]}
          value={value}
          unit={unit}
          onChange={onChange}
          onFocus={onOpen}
          className={unit.suffix === "%" ? "w-20 shrink-0" : "w-28 shrink-0"}
        />
      </div>
      {isOpen ? (
        <div className="mt-1.5">
          <ValueSource
            data={data}
            start={start}
            current={value}
            unit={unit}
            onReset={() => onChange(start.value)}
          />
        </div>
      ) : null}
    </div>
  );
}
