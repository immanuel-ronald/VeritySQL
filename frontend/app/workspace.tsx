import { useState } from "react";
import {
  Play,
  ShieldCheck,
  Send,
  Download,
  RotateCcw,
  Copy,
  Check,
  TriangleAlert,
  ArrowRight,
  ChartColumn,
  Table2,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { api, examples, Report, Entry, csv } from "./data";

type Chat = {
  conversation_id: string | null;
  context: { resolved: string; clarification?: string };
  proposal?: { plan: string[]; message: string; sql: string | null };
  validation?: Report;
};
export function Workspace({
  seed,
  inspect,
  onRecord,
  go,
}: {
  seed: { question: string; sql: string };
  inspect: boolean;
  onRecord: (entry: Entry) => void;
  go: (n: number) => void;
}) {
  const [question, setQ] = useState(seed.question),
    [sql, setSQL] = useState(seed.sql),
    [token, remember] = useState<string | null>(null);
  const [report, result] = useState<Report>(),
    [error, fail] = useState(""),
    [pending, busy] = useState(""),
    [preview, mode] = useState(false),
    [chat, say] = useState<string[]>([]),
    [copied, copy] = useState(false),
    [chart, plot] = useState(false);
  const [intent, bind] = useState(seed.question);
  const [retrieval, setRetrieval] = useState("hybrid");
  function clear() {
    result(undefined);
    fail("");
    plot(false);
    copy(false);
  }
  function sample(i: number) {
    clear();
    const item = examples[i];
    setQ(item.question);
    bind(item.question);
    setSQL(item.sql);
    forget();
  }
  function forget() {
    if (token)
      void api("agent/forget", { conversation_id: token }).catch(() => {});
    remember(null);
    say([]);
  }
  function log(r: Report, text = sql, q = intent) {
    result(r);
    onRecord({
      time: Date.now(),
      question: q,
      sql: text,
      status: r.executed
        ? "Executed"
        : r.semantic.findings.length
          ? "Review"
          : "Checked",
    });
  }
  async function perform(name: string, work: () => Promise<void>) {
    busy(name);
    clear();
    try {
      await work();
    } catch (e) {
      fail(e instanceof Error ? e.message : "Request failed");
    } finally {
      busy("");
    }
  }
  function ask() {
    void perform("Drafting", async () => {
      const data = await api<Chat>("agent/chat?mode=" + retrieval, {
        question,
        conversation_id: token,
        preview_only: preview,
      });
      remember(data.conversation_id);
      say([
        ...chat,
        question,
        data.context.clarification ||
          (retrieval === "planned" && data.proposal?.sql ? data.proposal.plan.join(" | ") : data.proposal?.message) ||
          data.context.resolved,
      ]);
      setSQL(data.proposal?.sql || "");
      bind(data.context.resolved);
      setQ("");
      if (data.validation)
        log(data.validation, data.proposal?.sql || "", data.context.resolved);
    });
  }
  function check(run: boolean) {
    void perform(run ? "Running" : "Verifying", async () =>
      log(
        await api<Report>(run ? "sql/execute" : "sql/validate", {
          sql,
          question: intent || undefined,
          planned: retrieval === "planned",
        }),
      ),
    );
  }
  const rows = report?.rows,
    cols = report?.columns;
  const valueIndex =
    rows?.[0]?.findIndex(
      (_, i) =>
        i > 0 &&
        rows.every((r) => r[i] != null && Number.isFinite(Number(r[i]))),
    ) ?? -1;
  return (
    <>
      <div className="title">
        <div>
          <h1>{inspect ? "Verification inspector" : "AI workspace"}</h1>
          <p>
            {inspect
              ? "Check the SQL, joins and metric rules before execution."
              : "Ask a question or start with a ready-to-run example."}
          </p>
        </div>
        <button
          className="button"
          disabled={!!pending}
          onClick={() => {
            forget();
            setSQL("");
            setQ("");
            bind("");
            clear();
          }}
        >
          <RotateCcw />
          Reset
        </button>
      </div>
      <fieldset disabled={!!pending} className="stack">
        {!inspect && (
          <section className="card stack">
            {chat.length > 0 && (
              <div className="chat">
                {chat.map((t, i) => (
                  <p key={i}>
                    <b>{i % 2 ? "Verity" : "You"}</b> {t}
                  </p>
                ))}
              </div>
            )}
            <form
              className="row"
              onSubmit={(e) => {
                e.preventDefault();
                ask();
              }}
            >
              <input
                className="text"
                maxLength={1500}
                aria-label="Question"
                placeholder={
                  token ? "Ask a follow-up…" : "Ask about your store…"
                }
                value={question}
                onChange={(e) => setQ(e.target.value)}
              />
              <button className="button primary" disabled={!question.trim()}>
                <Send />
                {preview ? "Resolve" : "Draft SQL"}
              </button>
            </form>
            <div className="spread wrap">
              <label className="row tiny">
                Schema context
                <select
                  className="button"
                  disabled={preview}
                  value={retrieval}
                  onChange={(e) => setRetrieval(e.target.value)}
                >
                  <option value="planned">Adaptive SQL planner</option>
                  <option value="hybrid">Graph-aware hybrid</option>
                  <option value="full">Full schema</option>
                </select>
              </label>
              <label className="row tiny">
                <input
                  type="checkbox"
                  checked={preview}
                  onChange={(e) => mode(e.target.checked)}
                />
                Preview conversation without a model
              </label>
            </div>
            <div className="actions">
              {["Monthly revenue", "Category sales", "Revenue by city"].map(
                (t, i) => (
                  <button className="button" key={i} onClick={() => sample(i)}>
                    {t}
                  </button>
                ),
              )}
            </div>
          </section>
        )}
        <section className="card stack">
          <div className="spread">
            <h2>SQL editor</h2>
            <button
              className="link"
              disabled={!sql}
              onClick={() =>
                navigator.clipboard
                  .writeText(sql)
                  .then(() => copy(true))
                  .catch(() => fail("Clipboard unavailable"))
              }
            >
              {copied ? <Check /> : <Copy />}
              {copied ? "Copied" : "Copy SQL"}
            </button>
          </div>
          <input
            aria-label="Business question"
            className="text"
            value={intent}
            placeholder="Business question for metric checks (optional)"
            onChange={(e) => {
              bind(e.target.value);
              clear();
            }}
          />
          <textarea
            aria-label="SQL"
            spellCheck={false}
            rows={7}
            value={sql}
            placeholder="SELECT …"
            onChange={(e) => {
              setSQL(e.target.value);
              clear();
            }}
          />
          <div className="spread wrap">
            {inspect ? (
              <button className="link" onClick={() => sample(3)}>
                Load double-counting example
              </button>
            ) : (
              <button className="link" onClick={() => go(3)}>
                Open inspector <ArrowRight />
              </button>
            )}
            <div className="actions">
              <button
                className="button"
                disabled={!sql.trim()}
                onClick={() => check(false)}
              >
                <ShieldCheck />
                Verify
              </button>
              <button
                className="button primary"
                disabled={!sql.trim()}
                onClick={() => check(true)}
              >
                <Play />
                Run SQL
              </button>
            </div>
          </div>
        </section>
        {pending && <p role="status">{pending}…</p>}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        {report && (
          <section className="card stack">
            <h2 className="row">
              {report.semantic.findings.length ? (
                <>
                  <TriangleAlert />
                  Review required · Execution held
                </>
              ) : (
                <>
                  <ShieldCheck />
                  No issues detected
                </>
              )}
            </h2>
            <p>
              {report.tables.join(", ")} · Estimated cost{" "}
              {report.estimated_cost} ·{" "}
              {report.executed ? "Executed" : "Not executed"}
            </p>
            {report.semantic.findings.map((f, i) => (
              <div className="notice" key={i}>
                <b>{f.code}</b>
                <p>{f.detail}</p>
                {f.suggestion}
              </div>
            ))}
            {report.semantic.joins.map((j, i) => (
              <p key={i}>
                {j.left} → {j.right} · {j.match}
              </p>
            ))}
            {inspect && (
              <details>
                <summary>Checked SQL</summary>
                <pre>{report.sql}</pre>
              </details>
            )}
          </section>
        )}
        {rows && cols && (
          <section className="card stack">
            <div className="spread wrap">
              <h2>Results · {rows.length} rows</h2>
              <div className="actions">
                {valueIndex > 0 && (
                  <button className="button" onClick={() => plot(!chart)}>
                    {chart ? (
                      <>
                        <Table2 />
                        Table
                      </>
                    ) : (
                      <>
                        <ChartColumn />
                        Chart
                      </>
                    )}
                  </button>
                )}
                <button
                  className="button"
                  onClick={() => csv("results", [cols, ...rows])}
                >
                  <Download />
                  CSV
                </button>
              </div>
            </div>
            {report?.result_notes?.map((n) => (
              <p key={n}>{n}</p>
            ))}
            {chart && valueIndex > 0 ? (
              <ResponsiveContainer height={300} width="100%">
                <BarChart
                  data={rows.map((r) => ({
                    label: String(r[0]),
                    value: Number(r[valueIndex]),
                  }))}
                >
                  <XAxis dataKey="label" />
                  <YAxis width={86} />
                  <Tooltip />
                  <Bar
                    name={cols[valueIndex]}
                    dataKey="value"
                    fill="#099d88"
                    radius={[5, 5, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      {cols.map((c, i) => (
                        <th key={i}>{c}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i}>
                        {r.map((v, j) => (
                          <td key={j}>{v === null ? "NULL" : String(v)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}
      </fieldset>
    </>
  );
}
