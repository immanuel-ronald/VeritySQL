export const dynamic = "force-dynamic";

type Checks = { postgres: boolean; vector: boolean | null; reader: boolean | null };

async function probe(): Promise<Checks | null> {
  try {
    const response = await fetch("http://127.0.0.1:8000/ready", {
      cache: "no-store", signal: AbortSignal.timeout(7000),
    });
    if (![200, 503].includes(response.status)) return null;
    const data = await response.json();
    return typeof data.postgres === "boolean" ? data : null;
  } catch {
    return null;
  }
}

export default async function Home() {
  const checks = await probe();
  const services = [
    ["FastAPI", !!checks], ["PostgreSQL", checks?.postgres],
    ["Read-only session", checks?.reader], ["pgvector", checks?.vector],
  ] as const;
  const ready = services.every(([, ok]) => ok);
  return <main className="mx-auto max-w-2xl px-6 py-16">
    <header className="flex items-center gap-3 text-xl font-bold">
      <span className="rounded-lg bg-teal-900 px-3 py-2 font-mono text-lime-200">V✓</span> VeritySQL
    </header>
    <h1 className="mt-16 text-4xl font-semibold tracking-tight">System status</h1>
    <p className="mt-3 text-slate-600">{ready ? "Database checks passed." :
      !checks ? "Start the FastAPI server on port 8000." : !checks.postgres ?
      "Check the database container and reader credentials." :
      "Check the database extension and reader settings."}</p>
    <ul className="my-8 divide-y divide-stone-200 rounded-2xl border border-stone-200 bg-white px-6 shadow-sm">
      {services.map(([name, ok]) => <li key={name} className="flex justify-between py-5">
        {name}<span className={ok == null ? "text-stone-500" : ok ? "text-teal-700" : "text-amber-800"}>
          {ok == null ? "Unchecked" : ok ? "Passed" : "Failed"}
        </span>
      </li>)}
    </ul>
    <a href="/" className="inline-block rounded-lg bg-teal-900 px-5 py-3 text-white hover:bg-teal-800">Run checks again</a>
  </main>;
}
