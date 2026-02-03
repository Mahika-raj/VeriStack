export default async function Home() {
  const base = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  const res = await fetch(`${base}/health`, { cache: "no-store" });
  const data = await res.json();

  return (
    <main className="p-8">
      <h1 className="text-2xl font-semibold">VeriStack</h1>
      <p className="mt-4">
        Backend status: <span className="font-mono">{data.status}</span>
      </p>
    </main>
  );
}
