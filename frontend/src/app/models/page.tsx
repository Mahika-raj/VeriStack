"use client";

import { type FormEvent, useState } from "react";
import { Badge, Button, Card, ErrorText, Input, JobStatus, Label, Stat, fmt } from "@/components/ui";
import { post } from "@/lib/api";
import type { Job, Model, Prediction, VersionSummary } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function ModelsPage() {
  const models = useApi<Model[]>("/api/models");
  const versions = useApi<VersionSummary[]>("/api/versions");

  return (
    <>
      <div>
        <h1 className="text-2xl font-semibold">Models & Serving</h1>
        <p className="text-sm text-zinc-500">
          Train on point-in-time-correct offline features, then serve predictions from the online store.
        </p>
      </div>
      <div className="grid gap-6 md:grid-cols-2">
        <TrainModel versions={versions.data ?? []} error={versions.error} onTrained={models.reload} />
        <Predict models={models.data ?? []} />
      </div>
      <Card title="Models">
        <ErrorText>{models.error}</ErrorText>
        {models.data?.length === 0 && <p className="text-sm text-zinc-500">No models yet.</p>}
        <div className="space-y-4">
          {models.data?.map((m) => <ModelRow key={m.id} model={m} versions={versions.data ?? []} onChange={models.reload} />)}
        </div>
      </Card>
    </>
  );
}

function ModelRow({ model, versions, onChange }: { model: Model; versions: VersionSummary[]; onChange: () => void }) {
  const [error, setError] = useState<string>();
  const v = versions.find((x) => x.id === model.version_id);
  const coefs = Object.entries(model.metrics.coefficients ?? {});
  const maxAbs = Math.max(...coefs.map(([, c]) => Math.abs(c)), 1e-9);

  async function activate() {
    try {
      await post(`/api/models/${model.id}/activate`);
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="font-medium">{model.name}</span> <span className="text-xs text-zinc-500">#{model.id}</span>{" "}
          {model.is_active && <Badge tone="green">active</Badge>}
          <div className="text-xs text-zinc-500">
            {v ? `${v.feature_set_name} ${v.version}` : `version #${model.version_id}`} · {fmt.date(model.created_at)} ·{" "}
            <span className="font-mono" title={model.sha256}>sha256 {model.sha256.slice(0, 12)}…</span>
          </div>
        </div>
        {!model.is_active && <Button variant="secondary" onClick={activate}>Make active</Button>}
      </div>
      <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="AUC (test)" value={fmt.num(model.metrics.auc)} />
        <Stat label="Accuracy (test)" value={fmt.pct(model.metrics.accuracy)} />
        <Stat label="Train / test rows" value={`${model.metrics.n_train} / ${model.metrics.n_test}`} />
        <Stat label="Positive rate" value={fmt.pct(model.metrics.positive_rate)} />
      </div>
      {coefs.length > 0 && (
        <div className="mt-3">
          <div className="mb-1 text-xs text-zinc-500">Standardized coefficients</div>
          <table className="w-full text-sm">
            <tbody>
              {coefs.map(([name, c]) => (
                <tr key={name}>
                  <td className="w-48 py-0.5 font-mono text-xs">{name}</td>
                  <td>
                    <div className="h-2 rounded-full" style={{ width: `${(Math.abs(c) / maxAbs) * 100}%`, background: "var(--series-1)" }} />
                  </td>
                  <td className="w-20 text-right font-mono text-xs tabular-nums">{c.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

function TrainModel({ versions, error, onTrained }: { versions: VersionSummary[]; error?: string; onTrained: () => void }) {
  const [name, setName] = useState("churn_lr");
  const [versionId, setVersionId] = useState<number>();
  const [job, setJob] = useState<Job>();
  const [err, setErr] = useState<string>();
  const [busy, setBusy] = useState(false);
  const selected = versionId ?? versions[0]?.id;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setBusy(true);
    setErr(undefined);
    try {
      const j = await post<Job>("/api/models/train", { name, version_id: selected });
      setJob(j);
      onTrained();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Train a model">
      <ErrorText>{error}</ErrorText>
      <form onSubmit={submit} className="space-y-3">
        <Label text="Model name">
          <Input required pattern="[a-z][a-z0-9_]{0,62}" value={name} onChange={(e) => setName(e.target.value)} />
        </Label>
        <Label text="Feature set version">
          <select
            className="w-full rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-950"
            value={selected ?? ""}
            onChange={(e) => setVersionId(Number(e.target.value))}
          >
            {versions.length === 0 && <option value="">No published versions</option>}
            {versions.map((v) => (
              <option key={v.id} value={v.id}>
                {v.feature_set_name} {v.version} ({v.feature_names.length} features)
              </option>
            ))}
          </select>
        </Label>
        <p className="text-xs text-zinc-500">Logistic regression on standardized features. Run an offline backfill for the version first.</p>
        <Button type="submit" disabled={!selected || busy}>{busy ? "Training…" : "Train"}</Button>
        {job && (
          <p className="text-sm">
            Job #{job.id} <JobStatus status={job.status} /> {job.error}
          </p>
        )}
        <ErrorText>{err}</ErrorText>
      </form>
    </Card>
  );
}

function Predict({ models }: { models: Model[] }) {
  const [entity, setEntity] = useState("cust_0001");
  const [modelId, setModelId] = useState<string>("");
  const [result, setResult] = useState<Prediction>();
  const [error, setError] = useState<string>();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    setResult(undefined);
    try {
      setResult(await post<Prediction>("/api/predict", { entity_id: entity, model_id: modelId ? Number(modelId) : null }));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <Card title="Predict">
      <form onSubmit={submit} className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <Label text="Entity ID">
            <Input required pattern="[A-Za-z0-9_\-:.]{1,64}" value={entity} onChange={(e) => setEntity(e.target.value)} />
          </Label>
          <Label text="Model">
            <select
              className="w-full rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              value={modelId}
              onChange={(e) => setModelId(e.target.value)}
            >
              <option value="">Active model</option>
              {models.map((m) => (
                <option key={m.id} value={m.id}>{m.name} #{m.id}</option>
              ))}
            </select>
          </Label>
        </div>
        <Button type="submit">Predict</Button>
      </form>
      <ErrorText>{error}</ErrorText>
      {result && (
        <div className="mt-4 space-y-2">
          <div className="flex items-baseline gap-3">
            <span className="text-3xl font-semibold tabular-nums">{fmt.pct(result.score)}</span>
            <span className="text-sm text-zinc-500">churn probability · {result.latency_ms.toFixed(1)} ms</span>
          </div>
          <table className="w-full text-sm">
            <tbody>
              {Object.entries(result.features).map(([k, v]) => (
                <tr key={k} className="border-t border-zinc-100 dark:border-zinc-800">
                  <td className="py-1 font-mono text-xs">{k}</td>
                  <td className="text-right font-mono text-xs tabular-nums">
                    {v.toFixed(2)} {result.missing_features.includes(k) && <Badge tone="amber">default</Badge>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {result.missing_features.length > 0 && (
            <p className="text-xs text-amber-700 dark:text-amber-400">
              {result.missing_features.length} feature(s) were missing from the online store and used defaults.
            </p>
          )}
        </div>
      )}
    </Card>
  );
}
