"use client";

import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const axis = { stroke: "var(--chart-text)", fontSize: 11, tickLine: false };
const grid = <CartesianGrid stroke="var(--chart-grid)" vertical={false} />;
const tooltipStyle = {
  contentStyle: { fontSize: 12, borderRadius: 8, border: "1px solid var(--chart-grid)" },
  cursor: { fill: "var(--chart-grid)", opacity: 0.4 },
};

/** Live vs training score distribution, as shares so the two are comparable. */
export function ScoreHistogram({ live, training }: { live: number[]; training: number[] | null }) {
  const share = (h: number[]) => {
    const total = h.reduce((a, b) => a + b, 0) || 1;
    return h.map((c) => c / total);
  };
  const l = share(live);
  const t = training ? share(training) : null;
  const data = l.map((v, i) => ({
    bin: `${(i / 10).toFixed(1)}–${((i + 1) / 10).toFixed(1)}`,
    Live: v,
    ...(t ? { Training: t[i] } : {}),
  }));
  return (
    <ResponsiveContainer width="100%" height={240}>
      <BarChart data={data} barGap={2} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        {grid}
        <XAxis dataKey="bin" {...axis} />
        <YAxis {...axis} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} width={40} />
        <Tooltip {...tooltipStyle} formatter={(v) => `${(Number(v) * 100).toFixed(1)}%`} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {t && <Bar dataKey="Training" fill="var(--series-1)" radius={[4, 4, 0, 0]} isAnimationActive={false} />}
        <Bar dataKey="Live" fill="var(--series-2)" radius={[4, 4, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function MismatchChart({ rows }: { rows: { feature: string; mismatch_rate: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={Math.max(120, rows.length * 44)}>
      <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" horizontal={false} />
        <XAxis type="number" domain={[0, 1]} {...axis} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
        <YAxis type="category" dataKey="feature" {...axis} width={150} />
        <Tooltip {...tooltipStyle} formatter={(v) => [`${(Number(v) * 100).toFixed(2)}%`, "Mismatch rate"]} />
        <Bar dataKey="mismatch_rate" fill="var(--series-1)" radius={[0, 4, 4, 0]} barSize={18} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Single-measure time series (one y-axis per chart; never dual-axis). */
export function HourlyLine({
  data,
  dataKey,
  label,
  format,
}: {
  data: Record<string, number | string>[];
  dataKey: string;
  label: string;
  format: (v: number) => string;
}) {
  return (
    <ResponsiveContainer width="100%" height={180}>
      <LineChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        {grid}
        <XAxis dataKey="hour" {...axis} tickFormatter={(h: string) => h.slice(11, 16)} />
        <YAxis {...axis} tickFormatter={(v: number) => format(v)} width={48} />
        <Tooltip {...tooltipStyle} cursor={{ stroke: "var(--chart-text)" }} formatter={(v) => [format(Number(v)), label]} />
        <Line type="monotone" dataKey={dataKey} stroke="var(--series-1)" strokeWidth={2} dot={{ r: 4 }} activeDot={{ r: 5 }} />
      </LineChart>
    </ResponsiveContainer>
  );
}
