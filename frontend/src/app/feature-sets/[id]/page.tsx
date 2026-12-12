"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { JobsTable } from "@/components/JobsTable";
import { Badge, Button, Card, ErrorText, Input, JobStatus, Label, TextArea, fmt } from "@/components/ui";
import { del, post } from "@/lib/api";
import type { FeatureSetDetail, Job, Version } from "@/lib/types";
import { useApi } from "@/lib/useApi";

const SQL_PLACEHOLDER = `SELECT entity_id, COUNT(*) AS value
FROM events
WHERE event_type = 'login' AND ts > :window_start AND ts <= :as_of
GROUP BY entity_id`;

export default function FeatureSetPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const validId = /^\d+$/.test(id) ? id : null;
  const fs = useApi<FeatureSetDetail>(validId ? `/api/feature-sets/${validId}` : null);
  const [jobsKey, setJobsKey] = useState(0);
  const [error, setError] = useState<string>();

  if (!validId) return <ErrorText>Invalid feature set id.</ErrorText>;
  if (fs.error) return <ErrorText>{fs.error}</ErrorText>;
  if (!fs.data) return <p className="text-sm text-zinc-500">Loading…</p>;
  const data = fs.data;

  async function removeFeature(featureId: number) {
    if (!confirm("Delete this feature? Published versions keep their own frozen copy.")) return;
    try {
      await del(`/api/features/${featureId}`);
      fs.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function removeSet() {
    if (!confirm(`Delete feature set "${data.name}" and all its versions, stored values and models?`)) return;
    try {
      await del(`/api/feature-sets/${data.id}`);
      router.push("/");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <>
      <div className="flex items-start justify-between gap-4">
        <div>
          <Link href="/" className="text-xs text-zinc-500 hover:underline">← Registry</Link>
          <h1 className="text-2xl font-semibold">
            {data.name} <Badge tone="indigo">{data.entity_type}</Badge>
          </h1>
          <p className="text-sm text-zinc-500">{data.description}</p>
        </div>
        <Button variant="danger" onClick={removeSet}>Delete set</Button>
      </div>
      <ErrorText>{error}</ErrorText>

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="space-y-6 lg:col-span-3">
          <Card title={`Features (${data.features.length})`}>
            {data.features.length === 0 && <p className="text-sm text-zinc-500">No features yet.</p>}
            <ul className="space-y-3">
              {data.features.map((f) => (
                <li key={f.id} className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
                  <div className="flex items-center justify-between">
                    <div>
                      <span className="font-mono text-sm font-medium">{f.name}</span>
                      <span className="ml-2 text-xs text-zinc-500">
                        window {f.window_days}d · default {f.default_value}
                      </span>
                    </div>
                    <Button variant="secondary" onClick={() => removeFeature(f.id)}>Delete</Button>
                  </div>
                  {f.description && <p className="mt-1 text-xs text-zinc-500">{f.description}</p>}
                  <pre className="mt-2 overflow-x-auto rounded bg-zinc-50 p-2 text-xs dark:bg-zinc-950">{f.sql_template}</pre>
                </li>
              ))}
            </ul>
          </Card>
          <AddFeature featureSetId={data.id} onAdded={fs.reload} />
        </div>

        <div className="space-y-6 lg:col-span-2">
          <PublishVersion featureSetId={data.id} onPublished={fs.reload} />
          <Card title={`Versions (${data.versions.length})`}>
            {data.versions.length === 0 && <p className="text-sm text-zinc-500">Publish a version to materialize and train.</p>}
            <ul className="space-y-3">
              {[...data.versions].reverse().map((v) => (
                <VersionRow key={v.id} version={v} onJob={() => setJobsKey((k) => k + 1)} />
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <JobsTable refreshKey={jobsKey} />
    </>
  );
}

function VersionRow({ version, onJob }: { version: Version; onJob: () => void }) {
  const [busy, setBusy] = useState<string>();
  const [last, setLast] = useState<Job>();
  const [error, setError] = useState<string>();

  async function run(label: string, path: string) {
    setBusy(label);
    setError(undefined);
    try {
      setLast(await post<Job>(path));
      onJob();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(undefined);
    }
  }

  return (
    <li className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
      <div className="flex items-center justify-between">
        <span className="font-medium">{version.version}</span>
        <span className="font-mono text-xs text-zinc-500" title={version.spec_hash}>#{version.id} · {version.spec_hash.slice(0, 10)}</span>
      </div>
      <div className="mt-1 text-xs text-zinc-500">
        {version.spec.map((s) => s.name).join(", ")} · {fmt.date(version.created_at)}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="secondary" disabled={!!busy} onClick={() => run("offline", `/api/versions/${version.id}/materialize/offline`)}>
          {busy === "offline" ? "Backfilling…" : "Offline backfill"}
        </Button>
        <Button variant="secondary" disabled={!!busy} onClick={() => run("online", `/api/versions/${version.id}/materialize/online`)}>
          {busy === "online" ? "Materializing…" : "Online materialize"}
        </Button>
        <Button variant="secondary" disabled={!!busy} onClick={() => run("consistency", `/api/versions/${version.id}/consistency`)}>
          {busy === "consistency" ? "Checking…" : "Consistency check"}
        </Button>
      </div>
      {last && (
        <p className="mt-2 text-xs">
          Job #{last.id} <JobStatus status={last.status} /> {last.error}
        </p>
      )}
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

function PublishVersion({ featureSetId, onPublished }: { featureSetId: number; onPublished: () => void }) {
  const [version, setVersion] = useState("v0.1");
  const [error, setError] = useState<string>();
  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      await post(`/api/feature-sets/${featureSetId}/versions`, { version });
      onPublished();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  return (
    <Card title="Publish version">
      <form onSubmit={submit} className="flex items-end gap-2">
        <Label text="Version tag">
          <Input required value={version} onChange={(e) => setVersion(e.target.value)} />
        </Label>
        <Button type="submit">Publish</Button>
      </form>
      <p className="mt-2 text-xs text-zinc-500">Freezes the current feature definitions into an immutable snapshot.</p>
      <ErrorText>{error}</ErrorText>
    </Card>
  );
}

function AddFeature({ featureSetId, onAdded }: { featureSetId: number; onAdded: () => void }) {
  const [form, setForm] = useState({ name: "", description: "", sql_template: "", window_days: 7, default_value: 0 });
  const [error, setError] = useState<string>();
  const [preview, setPreview] = useState<{ row_count: number; sample: { entity_id: string; value: number }[] }>();

  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }));

  async function runPreview() {
    setError(undefined);
    setPreview(undefined);
    try {
      setPreview(await post("/api/features/preview", { sql_template: form.sql_template, window_days: form.window_days }));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      await post(`/api/feature-sets/${featureSetId}/features`, form);
      setForm({ name: "", description: "", sql_template: "", window_days: 7, default_value: 0 });
      setPreview(undefined);
      onAdded();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <Card title="Add feature">
      <form onSubmit={submit} className="space-y-3">
        <div className="grid grid-cols-3 gap-3">
          <Label text="Name">
            <Input required pattern="[a-z][a-z0-9_]{0,62}" value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="logins_7d" />
          </Label>
          <Label text="Window (days)">
            <Input type="number" min={1} max={3650} required value={form.window_days} onChange={(e) => set("window_days", Number(e.target.value))} />
          </Label>
          <Label text="Default value">
            <Input type="number" step="any" required value={form.default_value} onChange={(e) => set("default_value", Number(e.target.value))} />
          </Label>
        </div>
        <Label text="Description">
          <Input maxLength={2000} value={form.description} onChange={(e) => set("description", e.target.value)} />
        </Label>
        <Label text="SQL template">
          <TextArea rows={5} required maxLength={4000} value={form.sql_template} onChange={(e) => set("sql_template", e.target.value)} placeholder={SQL_PLACEHOLDER} spellCheck={false} />
        </Label>
        <p className="text-xs text-zinc-500">
          Must be a single read-only <code>SELECT</code> over <code>events</code> / <code>labels</code> returning <code>entity_id</code> and{" "}
          <code>value</code>, filtered by <code>:as_of</code> (and optionally <code>:window_start</code>). It runs in a read-only sandbox.
        </p>
        <ErrorText>{error}</ErrorText>
        {preview && (
          <div className="rounded-md bg-zinc-50 p-2 text-xs dark:bg-zinc-950">
            <div className="mb-1 font-medium">{preview.row_count} entities. Sample:</div>
            <div className="grid grid-cols-2 gap-x-4 font-mono sm:grid-cols-4">
              {preview.sample.map((r) => (
                <span key={r.entity_id}>{r.entity_id}: {fmt.num(r.value, 2)}</span>
              ))}
            </div>
          </div>
        )}
        <div className="flex gap-2">
          <Button type="button" variant="secondary" onClick={runPreview} disabled={!form.sql_template}>
            Validate & preview
          </Button>
          <Button type="submit">Add feature</Button>
        </div>
      </form>
    </Card>
  );
}
