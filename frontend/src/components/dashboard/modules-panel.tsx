import { Badge } from "@/components/ui/badge";
import { Panel } from "@/components/ui/panel";
import { COMPANY_MODULES } from "@/lib/modules";

/** What each company workspace offers now and what later phases add (docs/ROADMAP.md). */
export function ModulesPanel({ className }: { className?: string }) {
  return (
    <Panel title="Analysis modules" className={className}>
      <ul className="grid gap-px overflow-hidden rounded border border-line bg-line sm:grid-cols-2 xl:grid-cols-3">
        {COMPANY_MODULES.map((module) => (
          <li key={module.id} className="bg-panel p-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13px] font-medium text-ink">{module.label}</h3>
              {module.available ? (
                <Badge tone="accent">Available</Badge>
              ) : (
                <Badge>Phase {module.phase}</Badge>
              )}
            </div>
            <p className="mt-1 text-[12px] leading-5 text-ink-muted">{module.description}</p>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
