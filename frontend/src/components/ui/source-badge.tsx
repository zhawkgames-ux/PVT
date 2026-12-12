import { Badge } from "@/components/ui/badge";
import type { DataSource } from "@/lib/api/types";
import { formatUtcTimestamp } from "@/lib/format";

/**
 * Where a piece of data came from. Mock and stale data are deliberately loud (amber) so they
 * can never pass for fresh, real data (docs/ARCHITECTURE.md, section 4).
 */
export function SourceBadge({ source }: { source: DataSource }) {
  if (source.is_mock) {
    return (
      <Badge tone="caution" title={source.notice ?? "Fictional demo data"}>
        Mock data
      </Badge>
    );
  }
  if (source.is_stale) {
    return (
      <Badge tone="caution" title={source.notice ?? undefined}>
        Stale · {source.provider_name}
      </Badge>
    );
  }
  return (
    <Badge tone="positive" title={`Retrieved ${formatUtcTimestamp(source.retrieved_at)}`}>
      {source.provider_name}
    </Badge>
  );
}
