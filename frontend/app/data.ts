export async function api<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(
    "/api/" + path,
    body
      ? {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(body),
        }
      : { cache: "no-store" },
  );
  const data = await res.json();
  if (!res.ok && !(path === "ready" && "postgres" in data))
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : data.detail?.[0]?.msg || "Could not complete the request.",
    );
  return data;
}
export type RecordRow = (string | number | boolean | null)[];
export type Report = {
  executed: boolean;
  sql: string;
  estimated_cost: number;
  tables: string[];
  semantic: {
    status: string;
    findings: { code: string; detail: string; suggestion: string }[];
    joins: { left: string; right: string; match: string }[];
    metrics?: string[];
  };
  columns?: string[];
  rows?: RecordRow[];
  result_notes?: string[];
};
export type Entry = {
  question: string;
  sql: string;
  time: number;
  status: string;
};
export const examples = [
  {
    question: "Show monthly gross revenue in 2025",
    sql: `SELECT EXTRACT(MONTH FROM placed) AS month,
       SUM(total) AS revenue
FROM analytics.orders
WHERE status = 'completed'
  AND placed >= '2025-01-01' AND placed < '2026-01-01'
GROUP BY 1 ORDER BY 1`,
  },
  {
    question: "Which categories sold the most units?",
    sql: `SELECT c.name AS category, SUM(i.quantity) AS units
FROM analytics.order_items i
JOIN analytics.orders o ON o.id = i.order_id
JOIN analytics.products p ON p.id = i.product_id
JOIN analytics.categories c ON c.id = p.category_id
WHERE o.status = 'completed'
GROUP BY c.name ORDER BY units DESC`,
  },
  {
    question: "What is the completed order value by city?",
    sql: `SELECT r.city, SUM(o.total) AS revenue
FROM analytics.orders o
JOIN analytics.addresses a ON a.id = o.address_id
JOIN analytics.regions r ON r.id = a.region_id
WHERE o.status = 'completed'
GROUP BY r.city ORDER BY revenue DESC`,
  },
  {
    question: "Total order value across all orders",
    sql: "SELECT SUM(o.total) FROM analytics.orders o\nJOIN analytics.order_items i ON i.order_id = o.id",
  },
];
export function csv(name: string, rows: RecordRow[]) {
  const blob = new Blob(
    [
      rows
        .map((row) =>
          row
            .map((v) => {
              const s = String(v ?? "");
              return (
                '"' +
                (typeof v === "string" &&
                /^[=+@-]/.test(s) &&
                !Number.isFinite(Number(s))
                  ? "'"
                  : "") +
                s.replaceAll('"', '""') +
                '"'
              );
            })
            .join(","),
        )
        .join("\r\n"),
    ],
    { type: "text/csv;charset=utf-8" },
  );
  const a = document.createElement("a");
  a.download = name + ".csv";
  a.href = URL.createObjectURL(blob);
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
