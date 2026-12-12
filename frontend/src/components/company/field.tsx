import { cx } from "@/lib/cx";
import { MISSING } from "@/lib/format";

/** A label with its value and an optional explanation. Place inside a <dl>. */
export function Field({
  label,
  value,
  hint,
  mono = false,
}: {
  label: string;
  value: string | null;
  hint?: string;
  mono?: boolean;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-ink-subtle">{label}</dt>
      <dd className={cx("mt-0.5 text-[13px] break-words text-ink", mono && "font-mono")}>
        {value ?? MISSING}
      </dd>
      {hint ? <dd className="text-[11px] text-ink-subtle">{hint}</dd> : null}
    </div>
  );
}
