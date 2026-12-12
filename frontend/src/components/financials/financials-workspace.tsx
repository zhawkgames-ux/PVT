"use client";

import { useRef, useState } from "react";

import { FigureDetails } from "@/components/financials/figure-details";
import { FinancialsTable } from "@/components/financials/financials-table";
import { Panel } from "@/components/ui/panel";
import type { FinancialsResponse } from "@/lib/api/types";
import { buildRowGroups, type CellPosition, tableScales } from "@/lib/financials";

/** The table of figures, and next to it the source of the one that is selected. */
export function FinancialsWorkspace({ data }: { data: FinancialsResponse }) {
  const groups = buildRowGroups(data);
  const rows = groups.flatMap((group) => group.rows);
  const [selected, setSelected] = useState<CellPosition>({
    rowId: rows[0].id,
    column: data.periods.length - 1,
  });
  const details = useRef<HTMLDivElement>(null);
  const row = rows.find((candidate) => candidate.id === selected.rowId) ?? rows[0];

  function open(position: CellPosition) {
    setSelected(position);
    // On a narrow screen the details are below the table, out of sight.
    if (window.matchMedia("(width < 80rem)").matches) {
      details.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  const scales = tableScales(data);
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_21rem]">
      <Panel title={data.frequency === "annual" ? "Fiscal years" : "Quarters"} flush>
        <FinancialsTable
          data={data}
          groups={groups}
          scales={scales}
          selected={selected}
          onMove={setSelected}
          onOpen={open}
        />
      </Panel>
      <div ref={details} className="scroll-my-4 xl:sticky xl:top-4">
        <FigureDetails
          data={data}
          row={row}
          column={selected.column}
          onSelectRow={(rowId) => setSelected({ ...selected, rowId })}
        />
      </div>
    </div>
  );
}
