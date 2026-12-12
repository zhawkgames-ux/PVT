"use client";

import { useState } from "react";

import { cx } from "@/lib/cx";
import { type Entry, entryText, type FieldUnit, parseEntry } from "@/lib/dcf";

/**
 * A number the user can change. Blue text marks inputs, as in most financial models; calculated
 * numbers are white. While typing, the text stays as typed. Afterwards it's formatted.
 */
export function NumberField({
  label,
  value,
  unit,
  onChange,
  onFocus,
  className,
}: {
  label: string;
  value: Entry;
  unit: FieldUnit;
  onChange: (value: Entry) => void;
  onFocus?: () => void;
  className?: string;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const isInvalid = value === null;
  // The value can also change from outside, for example back to the starting value.
  const isDraftCurrent = draft !== null && parseEntry(draft, unit) === value;
  return (
    <span
      className={cx(
        "inline-flex h-7 items-center rounded border bg-panel-raised px-1.5 font-mono text-[13px] tabular-nums focus-within:border-accent",
        isInvalid ? "border-down" : "border-line-strong",
        className,
      )}
    >
      <input
        type="text"
        inputMode="text" // the numeric keyboards of phones have no minus sign
        autoComplete="off"
        spellCheck={false}
        aria-label={label}
        aria-invalid={isInvalid}
        placeholder="Enter"
        value={isDraftCurrent ? draft : entryText(value, unit)}
        onFocus={(event) => {
          event.currentTarget.select();
          onFocus?.();
        }}
        onChange={(event) => {
          setDraft(event.target.value);
          onChange(parseEntry(event.target.value, unit));
        }}
        onBlur={() => {
          if (!isInvalid) setDraft(null);
        }}
        className="w-full min-w-0 bg-transparent text-right text-accent outline-none placeholder:text-down"
      />
      {unit.suffix ? (
        <span aria-hidden className="pl-0.5 text-ink-subtle">
          {unit.suffix}
        </span>
      ) : null}
    </span>
  );
}
