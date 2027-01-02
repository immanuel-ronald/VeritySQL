import { useState, useEffect } from "react";
import { ReactFlow, Controls, Background, Position } from "@xyflow/react";
import { api } from "./data";

function useLoad<T>(path: string) {
  const [data, set] = useState<T>(),
    [error, fail] = useState(""),
    [attempt, retry] = useState(0);
  useEffect(() => {
    let ok = true;
    api<T>(path)
      .then((v) => {
        if (ok) set(v);
      })
      .catch((e) => {
        if (ok) fail(e.message);
      });
    return () => {
      ok = false;
    };
  }, [path, attempt]);
  return {
    data,
    wait: error ? (
      <div className="notice">
        {error}{" "}
        <button
          className="button"
          onClick={() => {
            fail("");
            retry(attempt + 1);
          }}
        >
          Retry
        </button>
      </div>
    ) : (
      <p>Loading…</p>
    ),
  };
}
type Schema = {
  tables: Record<
    string,
    {
      columns: { name: string; type: string; nullable: boolean }[];
      primary_key: string[];
    }
  >;
  relationships: {
    child: string;
    parent: string;
    constraint: string;
    child_columns: string[];
    parent_columns: string[];
  }[];
};
export function Explorer() {
  const { data, wait } = useLoad<Schema>("schema");
  const [name, select] = useState("orders");
  if (!data) return wait;
  const tables = Object.keys(data.tables),
    current = tables.includes(name) ? name : tables[0];
  const layout = [
    ["regions", "customers", "suppliers", "categories"],
    ["employees", "addresses", "coupons", "products", "inventory"],
    ["orders", "order_items", "reviews"],
    ["shipments", "payments", "refunds"],
  ];
  const nodes = tables.map((id, i) => {
    const x = layout.findIndex((col) => col.includes(id));
    return {
      id,
      data: { label: id },
      position: {
        x: x < 0 ? (i % 4) * 220 : x * 220,
        y: x < 0 ? 680 + Math.floor(i / 4) * 130 : layout[x].indexOf(id) * 130,
      },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      style: {
        background: id === current ? "#057d70" : "white",
        color: id === current ? "white" : "#1f3547",
        border: "1px solid #83b9b4",
        borderRadius: 8,
        padding: 14,
      },
    };
  });
  const edges = data.relationships.map((f) => ({
    source: f.parent,
    target: f.child,
    id: f.constraint,
    animated: [f.parent, f.child].includes(current),
    style: {
      stroke: [f.parent, f.child].includes(current) ? "#059e87" : "#bac4d0",
      strokeWidth: 2,
    },
  }));
  return (
    <>
      <div className="title">
        <div>
          <h1>Schema explorer</h1>
          <p>
            {tables.length} tables · {edges.length} relationships · Select a
            table to inspect its columns.
          </p>
        </div>
      </div>
      {current ? (
        <div className="schema">
          <div className="card diagram">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodeClick={(_, n) => select(n.id)}
              fitView
              nodesDraggable={false}
              nodesConnectable={false}
            >
              <Background />
              <Controls showInteractive={false} />
            </ReactFlow>
          </div>
          <section className="card">
            <select
              className="text"
              aria-label="Table"
              value={current}
              onChange={(e) => select(e.target.value)}
            >
              {tables.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
            {data.tables[current].columns.map((c) => (
              <div key={c.name} className="line spread">
                {c.name}
                {data.tables[current].primary_key.includes(c.name)
                  ? " · PK"
                  : ""}
                <small>
                  {c.type}
                  {c.nullable ? "?" : ""}
                </small>
              </div>
            ))}
            <h2>Relationships</h2>
            {data.relationships
              .filter((r) => [r.child, r.parent].includes(current))
              .map((r) => (
                <button
                  className="line"
                  key={r.constraint}
                  onClick={() =>
                    select(r.child === current ? r.parent : r.child)
                  }
                >
                  {r.child} ({r.child_columns.join(", ")}) → {r.parent} (
                  {r.parent_columns.join(", ")})
                </button>
              ))}
          </section>
        </div>
      ) : (
        <p>No readable tables found.</p>
      )}
    </>
  );
}

export function Knowledge() {
  const { data, wait } = useLoad<{
    rules: string[];
    metrics: Record<
      string,
      {
        aliases: string[];
        definition: string;
        tables: string[];
        status?: string;
      }
    >;
    cities: Record<string, string[]>;
  }>("business");
  const [q, search] = useState("");
  if (!data) return wait;
  const matches = Object.entries(data.metrics).filter(([k, m]) =>
    (k + " " + m.aliases.join(" ") + " " + m.definition)
      .toLowerCase()
      .includes(q.toLowerCase()),
  );
  return (
    <div className="stack">
      <div className="title">
        <h1>Knowledge base</h1>
        <input
          className="text search"
          value={q}
          placeholder="Find a metric or alias"
          onChange={(e) => search(e.target.value)}
        />
      </div>
      <div className="pairs">
        {matches.map(([key, m]) => (
          <section className="card stack" key={key}>
            <h2 className="capitalize">{key.replaceAll("_", " ")}</h2>
            <p>{m.definition}</p>
            <div className="actions">
              {m.aliases.map((a) => (
                <span className="chip" key={a}>
                  {a}
                </span>
              ))}
            </div>
            <small>
              {m.tables.join(" · ")} {m.status && " · " + m.status}
            </small>
          </section>
        ))}
      </div>
      {!matches.length && <p>No matching metrics</p>}
      <section className="card stack">
        <h2>Store rules</h2>
        {data.rules.map((r) => (
          <p key={r}>{r}</p>
        ))}
        <h2>Shipping locations</h2>
        {Object.entries(data.cities)
          .map(([city, a]) => [city, ...a].join(" / "))
          .join(" · ")}
      </section>
    </div>
  );
}

type Checks = {
  pairs: number;
  detected: number;
  false_positives: number;
  reference_count: number;
  reference_flags: string[];
  missed: string[];
};
type Measurement = {
  workers?: number;
  paired?: Record<"both" | "hybrid_only" | "full_only" | "neither", string[]>;
  runs: {
    model: string | null;
    mode: string | null;
    cases: number;
    decisions_correct: number | null;
    sql_cases: number;
    matched: number;
    p50_ms: number;
    p95_ms: number;
    tokens?: { input_tokens: number; output_tokens: number };
    usage_count?: number;
    counts: Record<string, number>;
  }[];
};
export function Lab() {
  const { data, wait } = useLoad<{
    reference?: Measurement;
    live?: Measurement;
    fresh?: Measurement["runs"];
    retrieval: Record<
      string,
      {
        complete: number;
        questions: number;
        mean_schema_tokens: number;
        table_recall: number;
      }
    >;
    semantic: Checks;
    business: Checks;
  }>("evaluation");
  if (!data) return wait;
  return (
    <div className="stack">
      <div>
        <h1>Evaluation lab</h1>
        <p>Saved development benchmarks · Synthetic store</p>
      </div>
      {!!data.fresh?.length && (
        <section className="card stack">
          <h2>Phase 12 planning comparison</h2>
          <p>Fresh store questions. Exact results require matching ordered values. Wrong results passed validation.</p>
          <div style={{ overflowX: "auto" }}>
            <table>
              <thead><tr><th>Model</th><th>Mode</th><th>Exact results</th><th>Wrong results</th><th>Median</th></tr></thead>
              <tbody>{data.fresh.map((r) => (
                <tr key={r.model + "-" + r.mode}>
                  <td>{r.model?.replace("Qwen2.5-Coder-", "").split("-")[0]}</td>
                  <td>{r.mode}</td><td>{r.matched}/{r.sql_cases}</td>
                  <td>{r.counts.mismatch || 0}</td><td>{(r.p50_ms / 1000).toFixed(2)} s</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </section>
      )}
      {data.live?.paired && (
        <section className="card stack">
          <h2>Paired model comparison</h2>
          <p>Phase 11 development set</p>
          <p>
            {data.live.runs[0].model} · {data.live.runs[0].sql_cases} SQL
            questions · {data.live.workers} concurrent requests
          </p>
          <div className="pairs">
            {data.live.runs.map((r) => (
              <div key={r.mode} className="stack">
                <b>
                  {r.mode === "full" ? "Full schema" : "Graph-aware hybrid"}
                </b>
                <strong>
                  {((100 * r.matched) / r.sql_cases).toFixed(1)}% exact results
                </strong>
                <progress max={r.sql_cases} value={r.matched} />
                <p>
                  {r.matched} matched · {r.counts.held || 0} held ·{" "}
                  {r.counts.rejected || 0} rejected · {r.counts.mismatch || 0}{" "}
                  incorrect results
                </p>
                <p>
                  {r.usage_count === r.cases && r.tokens
                    ? (r.tokens.input_tokens / r.cases).toFixed(0) +
                      " mean input tokens · " +
                      (r.tokens.output_tokens / r.cases).toFixed(0) +
                      " mean output tokens"
                    : "Incomplete token reporting"}
                </p>
              </div>
            ))}
          </div>
          {Object.entries(data.live.paired).map(([k, v]) => (
            <details key={k}>
              <summary className="capitalize">
                {k.replaceAll("_", " ")} · {v.length}
              </summary>
              <p>{v.join(", ") || "No cases"}</p>
            </details>
          ))}
          <p>
            These groups show which approach returned the expected rows. Actions
            include clarification and refusal cases. Model errors and blocked
            queries count against accuracy.
          </p>
        </section>
      )}
      {data.reference && (
        <section className="card stack">
          <h2>Execution benchmarks</h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Results matched</th>
                  <th>Correct actions</th>
                  <th>Median</th>
                  <th>95th percentile</th>
                </tr>
              </thead>
              <tbody>
                {[...data.reference.runs, ...(data.live?.runs ?? [])].map(
                  (r, i) => (
                    <tr key={i}>
                      <td>
                        {r.model ? r.model + " · " + r.mode : "Reference SQL"}
                      </td>
                      <td>
                        {r.matched} / {r.sql_cases}
                      </td>
                      <td>
                        {r.decisions_correct === null
                          ? "—"
                          : r.decisions_correct + " / " + r.cases}
                      </td>
                      <td>{r.p50_ms} ms</td>
                      <td>{r.p95_ms} ms</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
          <p>
            Reference runs check saved SQL without a model. Live runs include
            model generation.
          </p>
        </section>
      )}
      <div className="pairs">
        {[data.semantic, data.business].map((r, i) => (
          <section className="card stack" key={i}>
            <h2>{i ? "With business context" : "SQL only"}</h2>
            <strong>
              {r.detected} / {r.pairs} flaws detected
            </strong>
            <progress value={r.detected} max={r.pairs} />
            <p>
              {r.false_positives} false alarms on paired controls ·{" "}
              {r.reference_flags.length} flags on {r.reference_count} reference
              queries
            </p>
            {!!r.missed.length && <small>Missed: {r.missed.join(", ")}</small>}
          </section>
        ))}
      </div>
      <section className="card stack">
        <h2>Retrieval comparison</h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Method</th>
                <th>Complete questions</th>
                <th>Table recall</th>
                <th>Mean schema tokens</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.retrieval).map(([k, r]) => (
                <tr key={k}>
                  <td>{k}</td>
                  <td>
                    {r.complete} / {r.questions}
                  </td>
                  <td>{(r.table_recall * 100).toFixed(2)}%</td>
                  <td>{r.mean_schema_tokens}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Table coverage measures whether retrieval included every reference
          table. {!data.live && "Live model accuracy has not been measured."}
        </p>
      </section>
    </div>
  );
}
