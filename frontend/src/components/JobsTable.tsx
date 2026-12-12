"use client";

import { Button, Card, ErrorText, JobStatus, fmt } from "./ui";
import type { Job } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export function JobsTable({ refreshKey }: { refreshKey?: number }) {
  const jobs = useApi<Job[]>(`/api/jobs?limit=15${refreshKey ? `&_=${refreshKey}` : ""}`);
  return (
    <Card title="Recent jobs" actions={<Button variant="secondary" onClick={jobs.reload}>Refresh</Button>}>
      <ErrorText>{jobs.error}</ErrorText>
      {jobs.data?.length === 0 && <p className="text-sm text-zinc-500">No jobs yet.</p>}
      {!!jobs.data?.length && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-zinc-500">
              <tr>
                <th className="py-2 pr-4">#</th>
                <th className="pr-4">Kind</th>
                <th className="pr-4">Status</th>
                <th className="pr-4">Result</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {jobs.data.map((j) => (
                <tr key={j.id} className="align-top">
                  <td className="py-2 pr-4 tabular-nums">{j.id}</td>
                  <td className="pr-4">{j.kind}</td>
                  <td className="pr-4"><JobStatus status={j.status} /></td>
                  <td className="max-w-md pr-4 font-mono text-xs break-words text-zinc-600 dark:text-zinc-400">
                    {j.error ? <span className="text-red-600">{j.error}</span> : j.result ? summarize(j.result) : "—"}
                  </td>
                  <td className="text-xs whitespace-nowrap text-zinc-500">{fmt.date(j.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function summarize(result: Record<string, unknown>): string {
  return Object.entries(result)
    .filter(([, v]) => typeof v !== "object")
    .map(([k, v]) => `${k}=${typeof v === "number" && !Number.isInteger(v) ? v.toFixed(3) : v}`)
    .join("  ");
}
