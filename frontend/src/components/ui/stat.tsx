import type { ReactNode } from "react";

/**
 * A headline figure: label, value and an optional note. Place inside a <dl>.
 * Values use proportional digits; tabular digits are only for numbers aligned in columns.
 * Long text wraps rather than being cut off, so narrow windows still show all of it.
 */
export function Stat({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-ink-subtle">{label}</dt>
      <dd className="mt-0.5 text-xl font-semibold tracking-tight text-ink">{value}</dd>
      {note ? <dd className="mt-0.5 text-[11px] text-ink-subtle">{note}</dd> : null}
    </div>
  );
}
