import { NextRequest } from "next/server";

async function relay(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
) {
  const path = (await ctx.params).path.join("/");
  const allowed =
    req.method === "GET"
      ? ["ready", "dashboard", "schema", "business", "evaluation"]
      : [
          "sql/validate",
          "sql/execute",
          "agent/chat",
          "agent/forget",
          "schema/retrieve",
        ];
  if (!allowed.includes(path))
    return Response.json({ detail: "Unknown route" }, { status: 404 });
  if (
    req.method === "POST" &&
    (!req.headers.get("content-type")?.startsWith("application/json") ||
      req.headers.get("sec-fetch-site") === "cross-site")
  )
    return new Response(null, { status: 403 });
  try {
    const res = await fetch(
      (process.env.VERITY_API_URL || "http://127.0.0.1:8000") +
        "/" +
        path +
        req.nextUrl.search,
      {
        method: req.method,
        cache: "no-store",
        signal: AbortSignal.timeout(75000),
        headers: { "content-type": "application/json" },
        body: req.method === "POST" ? await req.text() : undefined,
      },
    );
    return Response.json(await res.json(), {
      status: res.status,
      headers: { "cache-control": "no-store" },
    });
  } catch {
    return Response.json(
      { detail: "Start the VeritySQL API on port 8000 and reconnect." },
      { status: 503 },
    );
  }
}
export { relay as GET, relay as POST };
