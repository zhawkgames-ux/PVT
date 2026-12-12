import type { DataSource } from "@/lib/api/types";
import { formatUtcTimestamp } from "@/lib/format";

/** The small print under a panel: where its data came from, and any caveat about it. */
export function SourceLine({ source }: { source: DataSource }) {
  return (
    <p className="mt-4 border-t border-line pt-2 text-[11px] text-ink-subtle">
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
            dataset
          </a>
        </>
      ) : null}
    </p>
  );
}
