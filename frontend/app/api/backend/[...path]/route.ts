// Same-origin proxy to the FastAPI REST API (upload, PDF, audio, notes export).
// BACKEND_URL is read at request time, so one Docker image works in every environment.
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

async function proxy(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const backend = (process.env.BACKEND_URL || "http://localhost:8000").replace(/\/$/, "");
  const url = new URL(req.url);
  const target = `${backend}/api/${path.map(encodeURIComponent).join("/")}${url.search}`;
  const headers = new Headers(req.headers);
  headers.delete("host");
  const res = await fetch(target, {
    method: req.method,
    headers,
    body: req.method === "GET" || req.method === "HEAD" ? undefined : await req.arrayBuffer(),
    cache: "no-store",
  });
  const out = new Headers(res.headers);
  out.delete("content-encoding");
  out.delete("content-length");
  return new Response(res.body, { status: res.status, headers: out });
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as DELETE };
