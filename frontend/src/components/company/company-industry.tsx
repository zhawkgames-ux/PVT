import { Field } from "@/components/company/field";
import { SourceLine } from "@/components/company/source-line";
import { Notice } from "@/components/ui/notice";
import { Panel } from "@/components/ui/panel";
import { getProfile } from "@/lib/api/client";
import { load } from "@/lib/api/load";
import { industryHint, sectorHint } from "@/lib/profile";

/**
 * Sector and industry. They come from a separate download, so this loads on its own: a problem
 * here shows up in this panel and leaves the rest of the page alone.
 */
export async function CompanyIndustry({ ticker }: { ticker: string }) {
  const result = await load(getProfile(ticker));
  if (result.kind !== "found") {
    return (
      <Panel title="Sector and industry">
        <p className="text-[13px] text-ink-muted">
          {result.kind === "error" ? result.message : "Not available for this company."}
        </p>
      </Panel>
    );
  }
  const { profile, source } = result.data;
  return (
    <Panel title="Sector and industry">
      {source.is_stale && source.notice ? (
        <Notice tone="caution" className="mb-3">
          {source.notice}
        </Notice>
      ) : null}
      <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
        <Field label="Sector" value={profile.sector} hint={sectorHint(profile, source.is_mock)} />
        <Field
          label="Industry"
          value={profile.industry}
          hint={industryHint(profile, source.is_mock)}
        />
      </dl>
      <SourceLine source={source} />
    </Panel>
  );
}
