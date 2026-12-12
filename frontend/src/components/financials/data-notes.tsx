import { NoteList } from "@/components/financials/figure-details";
import { Panel } from "@/components/ui/panel";
import type { FinancialsResponse } from "@/lib/api/types";
import { formatUtcTimestamp } from "@/lib/format";

/** What a reader should know about the table as a whole. Cautions are at the top of the page. */
export function DataNotes({ data }: { data: FinancialsResponse }) {
  const { source } = data;
  const notes = data.notes.filter((note) => note.level === "info");
  return (
    <Panel title="About this data" className="mt-4" bodyClassName="space-y-3">
      {notes.length > 0 ? <NoteList notes={notes} /> : null}
      <ul className="list-disc space-y-1 pl-4 text-[12px] leading-5 text-ink-muted marker:text-ink-subtle">
        <li>
          Companies label their figures with different tags. Each one here is mapped to a standard
          line, and its source shows which tags were used.
        </li>
        {data.frequency === "annual" ? (
          <li>
            A year&apos;s figures come from the report about that year, or from a later report if
            that one restated them.
          </li>
        ) : (
          <li>
            Companies don&apos;t report the fourth quarter on its own. It&apos;s the full year minus
            the first nine months.
          </li>
        )}
        <li>Amounts are in the company&apos;s reporting currency. Nothing is converted.</li>
      </ul>
      <p className="border-t border-line pt-2 text-[11px] text-ink-subtle">
        Source: {source.provider_name}
        {source.retrieved_at ? `, retrieved ${formatUtcTimestamp(source.retrieved_at)}` : ""}
        {source.dataset_url ? (
          <>
            {" · "}
            <a
              href={source.dataset_url}
              target="_blank"
              rel="noreferrer"
              className="text-accent hover:underline"
            >
              raw data (JSON)
            </a>
          </>
        ) : null}
      </p>
    </Panel>
  );
}
