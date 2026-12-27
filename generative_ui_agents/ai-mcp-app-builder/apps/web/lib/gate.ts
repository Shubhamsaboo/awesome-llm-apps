import { timingSafeEqual } from "node:crypto";

// One trusted operator per deployment. Protect the page as well as every API.
export function authorize(req: Request, password = process.env.BUILDER_ACCESS_TOKEN) {
  if (!password) return new Response("Configure BUILDER_ACCESS_TOKEN", { status: 503 });
  const origin = req.headers.get("origin");
  if (origin && !["https://" + req.headers.get("host"), "http://" + req.headers.get("host")].includes(origin)) {
    return new Response("Origin rejected", { status: 403 });
  }
  if (req.headers.get("sec-fetch-site") === "cross-site" && req.method !== "GET") {
    return new Response("Cross-site request rejected", { status: 403 });
  }
  const expected = Buffer.from("Basic " + Buffer.from("builder:" + password).toString("base64"));
  const supplied = Buffer.from(req.headers.get("authorization") ?? "");
  if (supplied.length !== expected.length || !timingSafeEqual(supplied, expected)) {
    return new Response("Authentication required", {
      status: 401,
      headers: { "WWW-Authenticate": 'Basic realm="MCP builder"' },
    });
  }
}
