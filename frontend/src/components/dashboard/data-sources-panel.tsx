"use client";

import type { ReactNode } from "react";

import { useSystemStatus } from "@/components/providers/system-status";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Notice } from "@/components/ui/notice";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { useNow } from "@/hooks/use-now";
import type { SystemStatus } from "@/lib/api/types";
import { formatRelativeTime, formatUtcTimestamp } from "@/lib/format";

/** Which providers feed the app, whether each one works, and how to fix it when it doesn't. */
export function DataSourcesPanel() {
  const { status, error } = useSystemStatus();

  return (
    <Panel id="data-sources" title="Data sources" className="scroll-mt-4">
      {status !== null ? (
        <SourceList status={status} />
      ) : error !== null ? (
        <Notice tone="error">{error}</Notice>
      ) : (
        <div className="space-y-4" aria-busy="true">
          <span className="sr-only">Loading data source status…</span>
          {[0, 1, 2].map((key) => (
            <div key={key} className="space-y-1.5">
              <Skeleton className="h-4 w-28" />
              <Skeleton className="h-3" />
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

function secState(status: SystemStatus): { label: string; tone: BadgeTone } {
  const directory = status.company_directory;
  if (status.data_provider === "mock") return { label: "Off", tone: "neutral" };
  if (!status.sec_user_agent_configured) return { label: "Not configured", tone: "caution" };
  if (directory.source.provider_id !== "sec_edgar") {
    // Configured, but no SEC data cached yet: either the first download is running or it failed.
    return directory.last_error
      ? { label: "Unavailable", tone: "negative" }
      : { label: "Downloading", tone: "neutral" };
  }
  if (directory.source.is_stale) return { label: "Stale", tone: "caution" };
  return { label: "Connected", tone: "positive" };
}

function SourceList({ status }: { status: SystemStatus }) {
  const now = useNow();
  const directory = status.company_directory;
  const { source } = directory;
  const market = status.market_data;
  const sec = secState(status);
  const secRetrievedAt = source.provider_id === "sec_edgar" ? source.retrieved_at : null;

  return (
    <ul className="divide-y divide-line">
      <SourceRow
        name="SEC EDGAR"
        badge={<Badge tone={sec.tone}>{sec.label}</Badge>}
        description="Official company directory and filings. Free; requires a contact email but no API key."
      >
        {secRetrievedAt ? (
          <p title={formatUtcTimestamp(secRetrievedAt)}>
            Directory updated{" "}
            {now === null
              ? formatUtcTimestamp(secRetrievedAt)
              : formatRelativeTime(secRetrievedAt, now)}
            {directory.auto_refresh_enabled
              ? `, refreshed every ${directory.max_age_hours} h.`
              : ". Automatic refresh is off."}
          </p>
        ) : null}
        {status.data_provider === "mock" ? (
          <p>
            Switched off by <code className="font-mono">DATA_PROVIDER=mock</code> in{" "}
            <code className="font-mono">backend/.env</code>.
          </p>
        ) : !status.sec_user_agent_configured ? (
          <UserAgentHelp />
        ) : directory.last_error ? (
          <Notice tone="error">{directory.last_error}</Notice>
        ) : null}
      </SourceRow>
      <SourceRow
        name={market.provider_name}
        badge={
          status.data_provider === "mock" || status.public_mode ? (
            <Badge>Off</Badge>
          ) : market.is_configured ? (
            <Badge tone="positive">Key set</Badge>
          ) : (
            <Badge>Optional</Badge>
          )
        }
        description="Share prices and suggested peers for the Comps page. Free for personal use, with an API key."
      >
        {status.public_mode ? (
          <p>
            Switched off in the public version: Finnhub&apos;s free plan doesn&apos;t allow showing
            prices to others.
          </p>
        ) : status.data_provider === "mock" || market.is_configured ? null : (
          <PriceKeyHelp />
        )}
      </SourceRow>
      <SourceRow
        name="Claude"
        badge={
          status.public_mode ? (
            <Badge>Off</Badge>
          ) : status.assistant.is_configured ? (
            <Badge tone="positive">Key set</Badge>
          ) : (
            <Badge>Optional</Badge>
          )
        }
        description="Writes the answers on the Research page. Each question costs money, and needs an API key."
      >
        {status.public_mode ? (
          <p>Switched off in the public version, because every question costs money.</p>
        ) : status.assistant.is_configured ? (
          <p>
            {status.assistant.used} of {status.assistant.limit} questions used in the last 24 hours.
          </p>
        ) : (
          <AssistantKeyHelp />
        )}
      </SourceRow>
      <SourceRow
        name="Mock data"
        badge={
          source.is_mock ? <Badge tone="caution">In use</Badge> : <Badge>Standby</Badge>
        }
        description="Six fictional companies (DEMO1 to DEMO6), used only when SEC data is unavailable and always labeled Mock."
      />
    </ul>
  );
}

function SourceRow({
  name,
  badge,
  description,
  children,
}: {
  name: string;
  badge: ReactNode;
  description: string;
  children?: ReactNode;
}) {
  return (
    <li className="space-y-1.5 py-3 first:pt-0 last:pb-0">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-[13px] font-medium text-ink">{name}</h3>
        {badge}
      </div>
      <p className="text-[12px] leading-5 text-ink-muted">{description}</p>
      {children ? <div className="space-y-2 text-[12px] leading-5 text-ink-muted">{children}</div> : null}
    </li>
  );
}

function UserAgentHelp() {
  return (
    <Notice tone="caution">
      <p>
        The SEC asks every program that downloads its data to identify itself with a name and a
        contact email. Add yours to <code className="font-mono">backend/.env</code>, then restart
        the backend:
      </p>
      <pre className="mt-1.5 overflow-x-auto rounded bg-canvas px-2 py-1.5 font-mono text-[12px] text-ink">
        SEC_USER_AGENT=&quot;Your Name your.email@example.com&quot;
      </pre>
      <p className="mt-1.5">It is sent only to sec.gov, in the User-Agent header of each request.</p>
    </Notice>
  );
}

/** How to connect share prices. */
export function PriceKeyHelp() {
  return (
    <p>
      Create a free key at{" "}
      <a
        href="https://finnhub.io/register"
        target="_blank"
        rel="noreferrer"
        className="text-accent hover:underline"
      >
        finnhub.io
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
      , add it to <code className="font-mono">backend/.env</code> as{" "}
      <code className="font-mono">FINNHUB_API_KEY=your_key</code>, and restart the backend. Until
      then you can enter prices by hand.
    </p>
  );
}

/** How to connect the assistant. */
export function AssistantKeyHelp() {
  return (
    <p>
      The assistant needs an API key from the{" "}
      <a
        href="https://platform.claude.com/settings/keys"
        target="_blank"
        rel="noreferrer"
        className="text-accent hover:underline"
      >
        Claude Console
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
      . Add it to <code className="font-mono">backend/.env</code> as{" "}
      <code className="font-mono">ANTHROPIC_API_KEY=your_key</code> and restart the backend. Each
      question costs money, roughly 10 to 50 US cents, and more for a very long report. Everything else works without it.
    </p>
  );
}
