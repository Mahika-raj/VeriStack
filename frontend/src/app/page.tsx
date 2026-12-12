"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { JobsTable } from "@/components/JobsTable";
import { Badge, Button, Card, ErrorText, Input, Label, fmt } from "@/components/ui";
import { post } from "@/lib/api";
import type { FeatureSet } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function Home() {
  const health = useApi<{ status: string; database: string }>("/health");
  const sets = useApi<FeatureSet[]>("/api/feature-sets");
  const [seedMsg, setSeedMsg] = useState<string>();
  const [seedErr, setSeedErr] = useState<string>();
  const [seeding, setSeeding] = useState(false);

  async function seed() {
    setSeeding(true);
    setSeedErr(undefined);
    try {
      const r = await post<{ customers: number; events: number; labels: number }>("/api/demo/seed");
      setSeedMsg(`Loaded ${r.customers} customers, ${r.events.toLocaleString()} events, ${r.labels} labels.`);
      sets.reload();
    } catch (e) {
      setSeedErr((e as Error).message);
    } finally {
      setSeeding(false);
    }
  }

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Feature Registry</h1>
          <p className="text-sm text-zinc-500">Define features once as SQL, publish frozen versions, then backfill and serve them.</p>
        </div>
        <div className="flex items-center gap-2 text-sm">
          API:{" "}
          {health.error ? (
            <Badge tone="red">unreachable</Badge>
          ) : health.data ? (
            <Badge tone={health.data.status === "ok" ? "green" : "amber"}>{health.data.status}</Badge>
          ) : (
            <Badge>checking…</Badge>
          )}
        </div>
      </div>

      <ErrorText>{health.error}</ErrorText>

      <div className="grid gap-6 md:grid-cols-3">
        <div className="md:col-span-2">
          <Card title="Feature sets">
            <ErrorText>{sets.error}</ErrorText>
            {sets.data?.length === 0 && (
              <p className="text-sm text-zinc-500">No feature sets yet. Create one, or load the demo data.</p>
            )}
            <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {sets.data?.map((fs) => (
                <li key={fs.id}>
                  <Link href={`/feature-sets/${fs.id}`} className="flex items-center justify-between py-3 hover:text-indigo-600">
                    <div>
                      <div className="font-medium">{fs.name}</div>
                      <div className="text-xs text-zinc-500">{fs.description || "No description"}</div>
                    </div>
                    <div className="text-right text-xs text-zinc-500">
                      <Badge tone="indigo">{fs.entity_type}</Badge>
                      <div className="mt-1">{fmt.date(fs.created_at)}</div>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
        </div>
        <div className="space-y-6">
          <CreateFeatureSet onCreated={sets.reload} />
          <Card title="Demo data">
            <p className="mb-3 text-sm text-zinc-500">
              Generates synthetic customer activity and churn labels, plus a <code>customer</code> feature set. Replaces existing source events.
            </p>
            <Button variant="secondary" onClick={seed} disabled={seeding}>
              {seeding ? "Loading…" : "Load demo data"}
            </Button>
            {seedMsg && <p className="mt-2 text-sm text-emerald-700 dark:text-emerald-400">{seedMsg}</p>}
            <ErrorText>{seedErr}</ErrorText>
          </Card>
        </div>
      </div>

      <JobsTable />
    </>
  );
}

function CreateFeatureSet({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("");
  const [entityType, setEntityType] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string>();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      await post("/api/feature-sets", { name, entity_type: entityType, description });
      setName("");
      setEntityType("");
      setDescription("");
      onCreated();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <Card title="New feature set">
      <form onSubmit={submit} className="space-y-3">
        <Label text="Name (lowercase, snake_case)">
          <Input required pattern="[a-z][a-z0-9_]{0,62}" value={name} onChange={(e) => setName(e.target.value)} placeholder="customer" />
        </Label>
        <Label text="Entity type">
          <Input required pattern="[a-z][a-z0-9_]{0,62}" value={entityType} onChange={(e) => setEntityType(e.target.value)} placeholder="customer" />
        </Label>
        <Label text="Description">
          <Input maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Label>
        <ErrorText>{error}</ErrorText>
        <Button type="submit">Create</Button>
      </form>
    </Card>
  );
}
