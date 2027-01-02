"use client";
import { useEffect, useState } from "react";
import {
  LayoutDashboard,
  Sparkles,
  Network,
  ShieldCheck,
  BookOpen,
  History,
  FlaskConical,
  Database,
  ChevronRight,
  Menu,
  X,
  RefreshCw,
  PanelLeft,
  ArrowUpRight,
  Trash2,
  LockKeyhole,
  Search,
} from "lucide-react";
import * as Dialog from "@radix-ui/react-dialog";
import Overview from "./overview";
import { api, Entry, examples } from "./data";
import { Workspace } from "./workspace";
import { Explorer, Knowledge, Lab } from "./sections";
const views = [
  "Overview",
  "AI workspace",
  "Schema explorer",
  "Verification",
  "Query history",
  "Knowledge base",
  "Evaluation lab",
];
const icons = [
  LayoutDashboard,
  Sparkles,
  Network,
  ShieldCheck,
  History,
  BookOpen,
  FlaskConical,
];
type Status = {
  postgres: boolean;
  vector: boolean | null;
  reader: boolean | null;
};
export default function Dashboard() {
  const [view, show] = useState(0),
    [mobile, toggle] = useState(false),
    [collapsed, collapse] = useState(false),
    [entries, save] = useState<Entry[]>([]),
    [filter, setFilter] = useState("");
  const [status, setStatus] = useState<Status | null>(),
    [seed, setSeed] = useState({ question: "", sql: "", id: 0 });
  function probe() {
    setStatus(undefined);
    api<Status>("ready")
      .then(setStatus)
      .catch(() => setStatus(null));
  }
  useEffect(() => {
    probe();
    try {
      save(JSON.parse(sessionStorage.getItem("verity.history") || "[]"));
    } catch {}
  }, []);
  function record(items: Entry[]) {
    save(items);
    try {
      sessionStorage.setItem("verity.history", JSON.stringify(items));
    } catch {}
  }
  function go(n: number) {
    show(n);
    toggle(false);
    window.scrollTo(0, 0);
  }
  function open(item?: { question: string; sql: string }) {
    setSeed({
      question: item?.question || "",
      sql: item?.sql || "",
      id: Date.now(),
    });
    go(1);
  }
  const online = status?.postgres && status.reader;
  return (
    <div
      className={[
        "shell",
        collapsed ? "collapsed" : "",
        mobile ? "mobile" : "",
      ].join(" ")}
    >
      {mobile && (
        <button
          className="scrim"
          aria-label="Dismiss menu"
          onClick={() => toggle(false)}
        />
      )}
      <aside>
        <button className="brand row" onClick={() => go(0)}>
          <svg viewBox="0 0 36 36" width="34" height="34" fill="none">
            <path d="M2 7h8l9 17-4 7z" fill="#52e3c3" />
            <path d="M14 7h7l2 4-4 7z" fill="#fff" />
            <path d="M26 7h8L21 31h-7z" fill="#23c9aa" />
          </svg>
          <span>
            Verity<span>SQL</span>
          </span>
        </button>
        <button
          className="close"
          onClick={() => toggle(false)}
          aria-label="Close navigation"
        >
          <X />
        </button>
        <nav>
          {views.map((label, i) => {
            const Icon = icons[i];
            return (
              <div key={i}>
                {(i === 0 || i === 5) && (
                  <small>{i === 0 ? "Workspace" : "Resources"}</small>
                )}
                <button
                  title={label}
                  className={"row nav " + (i === view ? "chosen" : "")}
                  onClick={() => go(i)}
                >
                  <Icon />
                  <span>{label}</span>
                </button>
              </div>
            );
          })}
        </nav>
        <div className="asideBottom">
          <div className="db">
            <Database />
            <div>
              <b>veritysql</b>
              <small>PostgreSQL · Local</small>
            </div>
            <i className={online ? "on" : ""} />
          </div>
          <span className="row secure">
            <LockKeyhole />
            Read-only access
          </span>
        </div>
      </aside>
      <div className="body">
        <header>
          <div className="row trail">
            <button
              className="desktop"
              aria-label="Toggle navigation"
              onClick={() => collapse(!collapsed)}
            >
              <PanelLeft />
            </button>
            <button
              aria-label="Menu"
              className="hamburger"
              onClick={() => toggle(true)}
            >
              <Menu />
            </button>
            <span>Workspace</span>
            <ChevronRight />
            {views[view]}
          </div>
          <div className="row">
            <Dialog.Root>
              <Dialog.Trigger className="row status">
                <i className={online ? "on" : ""} />
                {online
                  ? "Connected"
                  : status === undefined
                    ? "Connecting"
                    : "Offline"}
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Overlay className="overlay" />
                <Dialog.Content className="card modal">
                  <Dialog.Title>System status</Dialog.Title>
                  <Dialog.Description>
                    Local services for the analytics store
                  </Dialog.Description>
                  {Object.entries({
                    FastAPI: !!status,
                    PostgreSQL: status?.postgres,
                    "Read-only session": status?.reader,
                    pgvector: status?.vector,
                  }).map(([k, v]) => (
                    <div className="spread line" key={k}>
                      {k}
                      <b>
                        {v == null ? "Unchecked" : v ? "Ready" : "Unavailable"}
                      </b>
                    </div>
                  ))}
                  <button className="button" onClick={probe}>
                    <RefreshCw />
                    Refresh
                  </button>
                  <Dialog.Close className="close" aria-label="Close status">
                    <X />
                  </Dialog.Close>
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
            <button className="button primary" onClick={() => open()}>
              <Sparkles />
              New query
            </button>
          </div>
        </header>
        <main>
          {view === 0 && <Overview open={(i) => open(examples[i])} />}
          <div hidden={view !== 1 && view !== 3}>
            <Workspace
              key={seed.id}
              seed={seed}
              inspect={view === 3}
              onRecord={(entry) => record([entry, ...entries].slice(0, 50))}
              go={go}
            />
          </div>
          {view === 2 && <Explorer />}
          {view === 4 && (
            <>
              <div className="title">
                <div>
                  <h1>Query history</h1>
                  <p>Last 50 checks and runs in this browser tab.</p>
                </div>
                <button
                  className="button"
                  disabled={!entries.length}
                  onClick={() => record([])}
                >
                  <Trash2 />
                  Clear history
                </button>
              </div>
              <section className="card">
                <label className="row">
                  <Search />
                  <input
                    placeholder="Search history"
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                  />
                </label>
                {!entries.length && (
                  <p>Check or run a query in the workspace to see it here.</p>
                )}
                {entries
                  .filter((e) =>
                    (e.question + e.sql)
                      .toLowerCase()
                      .includes(filter.toLowerCase()),
                  )
                  .map((e, i) => (
                    <button
                      className="line spread"
                      key={i}
                      onClick={() => open(e)}
                    >
                      <div>
                        <b>{e.question || e.sql.slice(0, 100)}</b>
                        <p>
                          {new Date(e.time).toLocaleString()} · {e.status}
                        </p>
                      </div>
                      <ArrowUpRight />
                    </button>
                  ))}
              </section>
            </>
          )}
          {view === 5 && <Knowledge />}
          {view === 6 && <Lab />}
        </main>
      </div>
    </div>
  );
}
