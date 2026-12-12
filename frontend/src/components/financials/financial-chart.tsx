"use client";

import { TriangleAlert } from "lucide-react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  type DotItemDotProps,
  Line,
  ReferenceLine,
  Tooltip,
  type TooltipContentProps,
  XAxis,
  YAxis,
} from "recharts";

import { type ChartPoint, type FinancialChart, isIsolated, shortPeriod } from "@/lib/charts";
import { formatCompactAmount, formatPercent } from "@/lib/format";

const TICK = { fill: "var(--color-ink-muted)", fontSize: 11 };

/**
 * One chart, with the values of a period on hover. It can also be reached with the Tab key, and
 * the arrow keys then move between periods.
 */
export function FinancialChartView({
  chart,
  currency,
  companyName,
}: {
  chart: FinancialChart;
  currency: string | null;
  companyName: string;
}) {
  const { points, series, kind, ticks } = chart;
  const labels = new Map(points.map((point) => [point.key, shortPeriod(point.label)]));
  const format = (value: number | null) =>
    chart.unit === "percent" ? formatPercent(value) : formatCompactAmount(value, currency);
  const hasHalfSteps = ticks.some((tick) => Math.round(tick * 1000) % 10 !== 0); // 2.5%
  const formatTick = (value: number) =>
    chart.unit === "percent" ? formatPercent(value, hasHalfSteps ? 1 : 0) : format(value);

  return (
    <ComposedChart
      responsive
      data={points}
      className="h-52 w-full text-[11px]"
      margin={{ top: 8, right: 4, bottom: 0, left: 0 }}
      barGap={2}
      barCategoryGap="20%"
      title={`${chart.title} of ${companyName}`}
    >
      <CartesianGrid vertical={false} stroke="var(--color-line)" />
      <XAxis
        dataKey="key"
        tickFormatter={(key: string) => labels.get(key) ?? ""}
        tick={TICK}
        tickLine={false}
        axisLine={false}
        minTickGap={10}
        padding={kind === "lines" ? { left: 12, right: 12 } : undefined}
      />
      <YAxis
        ticks={ticks}
        domain={[ticks[0], ticks[ticks.length - 1]]}
        tickFormatter={formatTick}
        tick={TICK}
        tickLine={false}
        axisLine={false}
        width="auto"
      />
      <ReferenceLine y={0} stroke="var(--color-line-strong)" />
      <Tooltip
        isAnimationActive={false}
        cursor={{ stroke: "var(--color-ink-subtle)", strokeWidth: 1 }}
        content={(props) => <Readout {...props} chart={chart} format={format} />}
      />
      {series.map(({ id, label, color }) => {
        const shared = {
          name: label,
          dataKey: (point: ChartPoint) => point.values[id],
          isAnimationActive: false,
        };
        const paint = `var(--color-series-${color})`;
        return kind === "lines" ? (
          <Line
            key={id}
            {...shared}
            stroke={paint}
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            connectNulls={false}
            dot={(dot: DotItemDotProps) =>
              isIsolated(points, dot.index, id) ? (
                <circle key={dot.index} cx={dot.cx} cy={dot.cy} r={4} fill={paint} />
              ) : (
                <g key={dot.index} />
              )
            }
            activeDot={{ r: 4, fill: paint, stroke: "var(--color-panel)", strokeWidth: 2 }}
          />
        ) : (
          <Bar key={id} {...shared} fill={paint} radius={[4, 4, 0, 0]} maxBarSize={24} />
        );
      })}
    </ComposedChart>
  );
}

function Readout({
  active,
  label,
  chart,
  format,
}: Pick<TooltipContentProps, "active" | "label"> & {
  chart: FinancialChart;
  format: (value: number | null) => string;
}) {
  const point = chart.points.find(({ key }) => key === label);
  if (!active || !point) return null;
  return (
    <div className="rounded-md border border-line-strong bg-panel-raised px-3 py-2 shadow-lg">
      <p className="mb-1 text-[11px] text-ink-muted">{point.label}</p>
      <ul className="space-y-0.5">
        {chart.series.map((series) => (
          <li key={series.id} className="flex items-center gap-2 whitespace-nowrap text-[12px]">
            <span
              aria-hidden
              className="h-0.5 w-3"
              style={{ background: `var(--color-series-${series.color})` }}
            />
            <span className="font-mono font-semibold tabular-nums text-ink">
              {format(point.values[series.id])}
            </span>
            <span className="text-ink-muted">{series.label}</span>
            {point.cautions.includes(series.id) ? (
              <TriangleAlert aria-label="Read with caution" className="size-3 text-caution" />
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
