import { useState, useEffect } from "react";
import {
  AreaChart,
  Area,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  CartesianGrid,
  PieChart,
  Pie,
} from "recharts";
import {
  IndianRupee,
  ShoppingBag,
  Users,
  Wallet,
  ArrowUpRight,
  ArrowDownRight,
  CalendarDays,
  Download,
  ChevronDown,
  Sparkles,
  ArrowRight,
  ChartColumn,
  MapPin,
  Layers3,
} from "lucide-react";
import store from "./store.json";
import { api, csv, examples } from "./data";
type Period = keyof typeof store;
const colors = [
  "#089d88",
  "#7973ee",
  "#f6a755",
  "#489bf0",
  "#df799e",
  "#56c8bc",
];
const metrics = [
  "Gross revenue",
  "Completed orders",
  "Customers",
  "Avg. order value",
];
const icons = [IndianRupee, ShoppingBag, Users, Wallet];
const months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const fmt = (n: number, i: number) =>
  i === 0
    ? "₹" + (n / 1000000).toFixed(2) + "M"
    : (i === 3 ? "₹" : "") + Math.round(n).toLocaleString("en-US");
export default function Overview({ open }: { open: (i: number) => void }) {
  const [period, setPeriod] = useState<Period>("2025"),
    [active, pick] = useState(0);
  const [live, setLive] = useState<{
    key: Period;
    data: (typeof store)["2025"] | null;
  }>();
  useEffect(() => {
    let ok = true;
    api<(typeof store)["2025"]>(
      "dashboard?period=" + encodeURIComponent(period),
    )
      .then((data) => {
        if (ok) setLive({ key: period, data });
      })
      .catch(() => {
        if (ok) setLive({ key: period, data: null });
      });
    return () => {
      ok = false;
    };
  }, [period]);
  const fresh = live?.key === period ? live.data : undefined;
  const { monthly, totals, categories } = fresh || store[period];
  const current = monthly.slice(monthly.length / 2);
  const series = (i: number) =>
    current.map((r, j) => ({
      month: months[Number(r[1]) - 1],
      current: +r[i + 2],
      previous: +monthly[j][i + 2],
    }));
  const units = categories.reduce((a, b) => a + Number(b[1]), 0);
  const pie = categories.map(([name, n], i) => ({
    name: String(name),
    value: +n,
    fill: colors[i],
  }));
  return (
    <>
      <div className="title">
        <div>
          <h1>Analytics overview</h1>
          <p>
            Store performance ·{" "}
            {fresh
              ? "Live database"
              : fresh === null
                ? "Saved store snapshot"
                : "Loading live data…"}
          </p>
        </div>
        <div className="actions">
          <label className="button">
            <CalendarDays />
            {period === "2025"
              ? "Jan – Dec 2025"
              : period === "H1 2025"
                ? "Jan – Jun 2025"
                : "Jul – Dec 2025"}
            <ChevronDown />
            <select
              aria-label="Reporting period"
              value={period}
              onChange={(e) => setPeriod(e.target.value as Period)}
            >
              <option value="2025">Jan – Dec 2025</option>
              <option value="H1 2025">Jan – Jun 2025</option>
              <option value="H2 2025">Jul – Dec 2025</option>
            </select>
          </label>
          <button
            className="button"
            onClick={() =>
              csv("store-" + period, [
                ["Year", "Month", ...metrics],
                ...monthly,
                [],
                ["Category", "Units sold"],
                ...categories,
              ])
            }
          >
            <Download />
            Export
          </button>
        </div>
      </div>
      <div className="metrics">
        {metrics.map((label, i) => {
          const Icon = icons[i],
            v = +totals[1][i + 1],
            delta = 100 * (v / +totals[0][i + 1] - 1),
            color = colors[[0, 1, 3, 2][i]];
          return (
            <button
              className="card metric"
              key={label}
              aria-pressed={active === i}
              onClick={() => pick(i)}
            >
              <div className="row">
                <span
                  className="square"
                  style={{ background: color + "16", color }}
                >
                  <Icon />
                </span>
                {label}
              </div>
              <strong>{fmt(v, i)}</strong>
              <div className="mini">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={series(i)}>
                    <defs>
                      <linearGradient
                        id={"spark" + i}
                        x1="0"
                        y1="0"
                        x2="0"
                        y2="1"
                      >
                        <stop stopColor={color} stopOpacity=".25" />
                        <stop offset="1" stopColor={color} stopOpacity="0" />
                      </linearGradient>
                    </defs>
                    <YAxis hide domain={["dataMin", "dataMax"]} />
                    <Area
                      type="monotone"
                      dataKey="current"
                      stroke={color}
                      strokeWidth={2}
                      fill={"url(#spark" + i + ")"}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
              <div className="row tiny">
                <span className={delta < 0 ? "bad" : "good"}>
                  {delta < 0 ? <ArrowDownRight /> : <ArrowUpRight />}
                  {Math.abs(delta).toFixed(2)}%
                </span>{" "}
                vs. prior year
              </div>
            </button>
          );
        })}
      </div>
      <div className="graphs">
        <section className="card">
          <div className="spread">
            <h2>{active === 0 ? "Revenue" : metrics[active]} trend</h2>
            <div className="row tiny">
              <i style={{ background: colors[0] }} />
              2025
              <i style={{ background: "#a5afc8" }} />
              2024
            </div>
          </div>
          <div className="trend">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={series(active)}
                margin={{ left: 0, right: 14, top: 12, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="trend" x1="0" y1="0" x2="0" y2="1">
                    <stop stopColor="#19baa2" stopOpacity=".27" />
                    <stop offset="1" stopColor="#19baa2" stopOpacity=".01" />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  vertical={false}
                  strokeDasharray="4 4"
                  stroke="#e3e8ee"
                />
                <XAxis
                  tickMargin={10}
                  height={35}
                  dataKey="month"
                  axisLine={false}
                  tickLine={false}
                  minTickGap={8}
                />
                <YAxis
                  width={56}
                  axisLine={false}
                  tickLine={false}
                  domain={[
                    (v: number) => Math.floor(v * 0.96),
                    (v: number) => Math.ceil(v * 1.03),
                  ]}
                  tickFormatter={(v) =>
                    active === 0
                      ? "₹" + (+v / 1e6).toFixed(1) + "M"
                      : fmt(v, active)
                  }
                />
                <Tooltip formatter={(v) => fmt(Number(v), active)} />
                <Area
                  name="2024"
                  dataKey="previous"
                  type="monotone"
                  fill="none"
                  stroke="#a5afc8"
                  strokeWidth={2}
                  strokeDasharray="5 5"
                  isAnimationActive={false}
                />
                <Area
                  name="2025"
                  dataKey="current"
                  type="monotone"
                  stroke={colors[0]}
                  strokeWidth={3}
                  fill="url(#trend)"
                  activeDot={{ r: 5 }}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>
        <section className="card categories">
          <h2>Units by category</h2>
          <div className="donut">
            <div>
              <strong>{units.toLocaleString("en-US")}</strong>
              <small>Units sold</small>
            </div>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={pie}
                  dataKey="value"
                  innerRadius="72%"
                  outerRadius="97%"
                  paddingAngle={2}
                  cornerRadius={3}
                  stroke="none"
                  isAnimationActive={false}
                />
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="legend">
            {pie.map((p) => (
              <span className="row" key={p.name}>
                <i style={{ background: p.fill }} />
                {p.name}
                <b>{((100 * p.value) / units).toFixed(1)}%</b>
              </span>
            ))}
          </div>
        </section>
      </div>
      <div className="spread suggest">
        <h2 className="row">
          <Sparkles />
          Explore with Verity
        </h2>
        <button className="link" onClick={() => open(-1)}>
          Open workspace <ArrowRight />
        </button>
      </div>
      <div className="ideas">
        {[ChartColumn, Layers3, MapPin].map((Icon, i) => (
          <button key={i} className="card row" onClick={() => open(i)}>
            <Icon />
            {examples[i].question}
            <ArrowUpRight />
          </button>
        ))}
      </div>
    </>
  );
}
