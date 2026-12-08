"use client";
// Grouped bars (or lines) of numbers reported in the paper. Validated categorical
// palette (CSS --series-N), legend + direct value labels, hover tooltip, table view.
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ChartData } from "@/lib/api";

const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)"];

export function ResultsChart({ chart }: { chart: ChartData }) {
  const [table, setTable] = useState(false);
  const series = chart.series.slice(0, 4); // never cycle hues; more series would need folding
  const rows = useMemo(() => {
    const labels: string[] = [];
    for (const s of series) for (const p of s.points) if (!labels.includes(p.label)) labels.push(p.label);
    return labels.map((label) => {
      const row: Record<string, string | number | null> = { label };
      for (const s of series) row[s.name] = s.points.find((p) => p.label === label)?.value ?? null;
      return row;
    });
  }, [series]);
  const line = chart.kind === "line";
  const fmt = (v: unknown) => (typeof v === "number" ? (Number.isInteger(v) ? String(v) : v.toFixed(1)) : "");

  const axis = { stroke: "var(--line-strong)", tick: { fill: "var(--pp-muted)", fontSize: 12 }, tickLine: false };
  const tooltip = (
    <Tooltip
      cursor={line ? { stroke: "var(--line-strong)" } : { fill: "var(--bg-sunk)" }}
      contentStyle={{ background: "var(--bg-elev)", border: "1px solid var(--line)", borderRadius: 8, color: "var(--ink)", fontSize: 12.5 }}
      labelStyle={{ color: "var(--ink)", fontWeight: 600 }}
      itemStyle={{ color: "var(--ink-2)" }}
    />
  );
  const legend = <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12.5, color: "var(--ink-2)" }} />;

  return (
    <figure className="chart">
      <figcaption>
        <span>{chart.title}</span>
        <button className="link" onClick={() => setTable((t) => !t)}>{table ? "Chart" : "Table"}</button>
      </figcaption>
      {table ? (
        <div className="md-table">
          <table>
            <thead>
              <tr><th>{chart.x_label || ""}</th>{series.map((s) => <th key={s.name}>{s.name}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={String(r.label)}><td>{r.label}</td>{series.map((s) => <td key={s.name}>{fmt(r[s.name])}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={240}>
            {line ? (
              <LineChart data={rows} margin={{ top: 18, right: 12, bottom: 4, left: -8 }}>
                <CartesianGrid vertical={false} stroke="var(--line)" />
                <XAxis dataKey="label" {...axis} />
                <YAxis {...axis} axisLine={false} width={44} />
                {tooltip}
                {legend}
                {series.map((s, i) => (
                  <Line key={s.name} type="monotone" dataKey={s.name} stroke={SERIES[i]} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: "var(--bg-elev)", fill: SERIES[i] }} activeDot={{ r: 5 }} isAnimationActive />
                ))}
              </LineChart>
            ) : (
              <BarChart data={rows} margin={{ top: 18, right: 12, bottom: 4, left: -8 }} barGap={2} barCategoryGap="22%">
                <CartesianGrid vertical={false} stroke="var(--line)" />
                <XAxis dataKey="label" {...axis} />
                <YAxis {...axis} axisLine={false} width={44} />
                {tooltip}
                {legend}
                {series.map((s, i) => (
                  <Bar key={s.name} dataKey={s.name} fill={SERIES[i]} radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive>
                    <LabelList dataKey={s.name} position="top" formatter={fmt as never} style={{ fill: "var(--ink-2)", fontSize: 11 }} />
                  </Bar>
                ))}
              </BarChart>
            )}
          </ResponsiveContainer>
        </div>
      )}
      {chart.y_label && <div className="chart-note muted">{chart.y_label}{chart.x_label ? ` by ${chart.x_label.toLowerCase()}` : ""} · values as reported in the paper</div>}
    </figure>
  );
}

export default ResultsChart;
