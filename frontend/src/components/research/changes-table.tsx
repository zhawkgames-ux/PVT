import type { NotableChange } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { changeValue, differenceText } from "@/lib/research";

const CELL = "whitespace-nowrap px-3 py-1.5 text-right font-mono tabular-nums";
const HEAD = "border-b border-line px-3 py-2 text-[11px] font-medium text-ink-muted";

/** Figures that moved more than fixed limits (backend app/research/changes.py). No AI involved. */
export function ChangesTable({
  changes,
  currency,
}: {
  changes: NotableChange[];
  currency: string | null;
}) {
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full border-separate border-spacing-0 text-[13px]">
        <thead>
          <tr>
            <th scope="col" className={cx(HEAD, "text-left")}>
              Figure
            </th>
            <th scope="col" className={cx(HEAD, "text-left")}>
              Period
            </th>
            <th scope="col" className={cx(HEAD, "text-right")}>
              Year before
            </th>
            <th scope="col" className={cx(HEAD, "text-right")}>
              Now
            </th>
            <th scope="col" className={cx(HEAD, "text-right")}>
              Change
            </th>
          </tr>
        </thead>
        <tbody>
          {changes.map((change) => (
            <tr key={`${change.metric_id} ${change.period}`}>
              <th scope="row" className="px-3 py-1.5 text-left font-normal text-ink">
                {change.label}
                {change.is_doubtful ? (
                  <span className="ml-1.5 text-[11px] text-caution">doubtful</span>
                ) : null}
              </th>
              <td className="whitespace-nowrap px-3 py-1.5 text-[12px] text-ink-muted">
                {change.period}
              </td>
              <td className={cx(CELL, "text-ink-muted")}>
                {changeValue(change.before, change.unit, currency)}
              </td>
              <td className={cx(CELL, "text-ink")}>
                {changeValue(change.after, change.unit, currency)}
              </td>
              <td className={cx(CELL, "text-ink-muted")}>{differenceText(change)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
