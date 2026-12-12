"use client";

import { useState } from "react";
import { HourlyLine, MismatchChart, ScoreHistogram } from "@/components/charts";
import { Badge, Button, Card, ErrorText, Stat, fmt } from "@/components/ui";
import type { ConsistencyReport, Model, Monitoring, VersionSummary } from "@/lib/types";
import { useApi } from "@/lib/useApi";

const select =
  "rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-950";

const WINDOWS = [
  { hours: 1, label: "1h" },
  { hours: 24, label: "24h" },
  { hours: 24 * 7, label: "7d" },
  { hours: 24 * 30, label: "30d" },
];

export default function MonitoringPage() {
  const models = useApi<Model[]>("/api/models");
  const versions = useApi<VersionSummary[]>("/api/versions");
  const [modelId, setModelId] = useState<number>();
  const [versionId, setVersionId] = useState<number>();
  const [hours, setHours] = useState(24);

  const activeModel = models.data?.find((m) => m.is_active) ?? models.data?.[0];
  const mid = modelId ?? activeModel?.id;
  const vid = versionId ?? versions.data?.[0]?.id;

  return (
    <>
      <div>
        <h1 className="text-2xl font-semibold">Verification & Monitoring</h1>
        <p className="text-sm text-zinc-500">Offline/online consistency, serving latency, missing features and score drift.</p>
      </div>

      {/* Filters live in one row above the charts. */}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          Model
          <select className={select} value={mid ?? ""} onChange={(e) => setModelId(Number(e.target.value))}>
            {!models.data?.length && <option value="">No models</option>}
            {models.data?.map((m) => (
              <option key={m.id} value={m.id}>{m.name} #{m.id}{m.is_active ? " (active)" : ""}</option>
            ))}
          </select>
        </label>
        <div className="flex gap-1" role="group" aria-label="Time window">
          {WINDOWS.map((w) => (
            <Button key={w.hours} variant={w.hours === hours ? "primary" : "secondary"} onClick={() => setHours(w.hours)}>
              {w.label}
            </Button>
          ))}
        </div>
        <label className="ml-auto flex items-center gap-2">
          Feature set version
          <select className={select} value={vid ?? ""} onChange={(e) => setVersionId(Number(e.target.value))}>
            {!versions.data?.length && <option value="">No versions</option>}
            {versions.data?.map((v) => (
              <option key={v.id} value={v.id}>{v.feature_set_name} {v.version}</option>
            ))}
          </select>
        </label>
      </div>
      <ErrorText>{models.error ?? versions.error}</ErrorText>

      {mid !== undefined && <ModelMonitoring modelId={mid} hours={hours} />}
      {vid !== undefined && <Consistency versionId={vid} />}
    </>
  );
}

function driftTone(drift: string) {
  return drift === "significant" ? "red" : drift === "moderate" ? "amber" : drift === "stable" ? "green" : "zinc";
}

function ModelMonitoring({ modelId, hours }: { modelId: number; hours: number }) {
  const mon = useApi<Monitoring>(`/api/models/${modelId}/monitoring?hours=${hours}`);
  const d = mon.data;
  return (
    <Card title="Serving" actions={<Button variant="secondary" onClick={mon.reload}>Refresh</Button>}>
      <ErrorText>{mon.error}</ErrorText>
      {d && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Predictions" value={d.predictions.toLocaleString()} />
            <Stat label="Latency p50" value={d.latency_ms.p50 == null ? "—" : `${d.latency_ms.p50.toFixed(1)} ms`} />
            <Stat label="Latency p95" value={d.latency_ms.p95 == null ? "—" : `${d.latency_ms.p95.toFixed(1)} ms`} />
            <Stat label="Missing feature rate" value={fmt.pct(d.missing_feature_rate)} />
            <Stat
              label="Score drift (PSI)"
              value={
                <span className="flex items-center gap-2">
                  {fmt.num(d.psi)} <Badge tone={driftTone(d.drift)}>{d.drift}</Badge>
                </span>
              }
            />
          </div>
          {d.predictions === 0 ? (
            <p className="text-sm text-zinc-500">No predictions in this window. Call /predict to generate traffic.</p>
          ) : (
            <div className="grid gap-6 lg:grid-cols-2">
              <div>
                <h3 className="mb-2 text-sm font-medium">Score distribution: training vs live</h3>
                <ScoreHistogram live={d.score_histogram} training={d.training_score_histogram} />
              </div>
              <div className="space-y-4">
                <div>
                  <h3 className="mb-1 text-sm font-medium">Predictions per hour</h3>
                  <HourlyLine data={d.timeseries} dataKey="count" label="Predictions" format={(v) => v.toFixed(0)} />
                </div>
                <div>
                  <h3 className="mb-1 text-sm font-medium">Average latency per hour</h3>
                  <HourlyLine data={d.timeseries} dataKey="avg_latency_ms" label="Avg latency" format={(v) => `${v.toFixed(1)}ms`} />
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function Consistency({ versionId }: { versionId: number }) {
  const reports = useApi<ConsistencyReport[]>(`/api/versions/${versionId}/consistency`);
  const latest = reports.data?.[0];
  return (
    <Card title="Offline / online consistency" actions={<Button variant="secondary" onClick={reports.reload}>Refresh</Button>}>
      <ErrorText>{reports.error}</ErrorText>
      {reports.data?.length === 0 && (
        <p className="text-sm text-zinc-500">No reports yet. Run a consistency check from the feature set page.</p>
      )}
      {latest && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
            <Stat label="Overall mismatch rate" value={fmt.pct(latest.overall_mismatch_rate)} />
            <Stat label="Entities checked" value={latest.entities_checked.toLocaleString()} />
            <Stat label="Online snapshot as of" value={<span className="text-sm">{fmt.date(latest.as_of)}</span>} />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <h3 className="mb-2 text-sm font-medium">Mismatch rate by feature (latest)</h3>
              <MismatchChart rows={latest.results} />
            </div>
            <table className="w-full self-start text-sm">
              <thead className="text-left text-xs text-zinc-500">
                <tr>
                  <th className="py-1">Feature</th>
                  <th className="text-right">Mismatches</th>
                  <th className="text-right">Rate</th>
                  <th className="text-right">Missing online</th>
                  <th className="text-right">Missing offline</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100 tabular-nums dark:divide-zinc-800">
                {latest.results.map((r) => (
                  <tr key={r.feature}>
                    <td className="py-1 font-mono text-xs">{r.feature}</td>
                    <td className="text-right">{r.mismatches} / {r.compared}</td>
                    <td className="text-right">{fmt.pct(r.mismatch_rate)}</td>
                    <td className="text-right">{r.missing_online}</td>
                    <td className="text-right">{r.missing_offline}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {reports.data && reports.data.length > 1 && (
            <div>
              <h3 className="mb-1 text-sm font-medium">History</h3>
              <ul className="text-xs text-zinc-600 dark:text-zinc-400">
                {reports.data.map((r) => (
                  <li key={r.id}>
                    {fmt.date(r.created_at)}: {fmt.pct(r.overall_mismatch_rate)} mismatched across {r.entities_checked} entities
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
