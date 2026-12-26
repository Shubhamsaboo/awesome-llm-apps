import assert from "node:assert/strict";
import { promises as dns } from "node:dns";
import { existsSync } from "node:fs";
import { registerHooks } from "node:module";
import test from "node:test";

// Offline check of the API routes that run commands, spend sandbox time or
// connect to other servers. The hosted SDKs are replaced by recording fakes.
const state = { sandbox: [], connects: [], servers: [], fetches: [], runs: [], sseOnly: false, middleware: null, file: "", connectError: null };
// As in the e2b SDK: connecting to a sandbox that is gone throws a subclass of NotFoundError
class NotFoundError extends Error {}
class SandboxNotFoundError extends NotFoundError {}
const sandbox = {
  sandboxId: "fixture-sandbox",
  files: {
    async read() { state.sandbox.push("read"); return state.file; },
    async write(_path, content) { state.sandbox.push("write"); state.file = content; },
  },
  commands: { async run() { state.sandbox.push("run"); return { exitCode: 0, stdout: "", stderr: "" }; } },
  async downloadUrl() { return "https://storage.invalid/workspace.tar.gz"; },
  getHost() { return "fixture.example.invalid"; },
};
globalThis.__routeAccessTest = {
  Sandbox: {
    async create() { state.sandbox.push("create"); throw new Error("No sandbox fixture"); },
    async connect() {
      state.sandbox.push("connect");
      if (state.connectError) throw state.connectError;
      return sandbox;
    },
  },
  NotFoundError,
  Client: class {
    async connect(transport) {
      if (state.sseOnly && !transport.sse) throw new Error("No Streamable HTTP fixture");
      state.connects.push(transport.url.href);
      state.fetches.push(transport.fetch);
    }
    async listTools() { return { tools: [] }; }
    async listResources() { return { resources: [] }; }
    async callTool() { return { content: [] }; }
    async ping() { return {}; }
    async close() {}
  },
  MCPClient: class {
    constructor({ servers }) {
      state.servers.push(...Object.values(servers).map((server) => server.url.href));
      state.fetches.push(...Object.values(servers).map((server) => server.fetch));
    }
    async listTools() { return {}; }
    async disconnect() {}
  },
  MCPAppsMiddleware: class {
    constructor({ mcpServers }) { state.servers.push(...mcpServers.map((server) => server.url)); }
  },
  MastraAgent: class {
    use(middleware) { state.middleware = middleware; }
    clone() { return this; }
  },
  // Stands in for the model run, which spends the owner's OpenAI credit
  runtimeEndpoint: () => ({ handleRequest: async () => { state.runs.push("run"); return Response.json({}); } }),
};
const transport = (name) =>
  `export class ${name} { constructor(url, opts) { this.url = url; this.fetch = opts?.fetch; this.sse = ${name === "SSEClientTransport"}; } }`;
// Accepts any call, construction or property read: for SDK objects the routes only pass along
const fake = "const fake = new Proxy(function () {}, { get: (target, key) => (key === 'then' ? undefined : fake), apply: () => fake, construct: () => fake });";
const stubs = {
  "next/server": "export class NextRequest extends Request {} export class NextResponse extends Response {}",
  "e2b": "export const { Sandbox, NotFoundError } = globalThis.__routeAccessTest;",
  "@modelcontextprotocol/sdk/client/index.js": "export const Client = globalThis.__routeAccessTest.Client;",
  "@modelcontextprotocol/sdk/client/streamableHttp.js": transport("StreamableHTTPClientTransport"),
  "@modelcontextprotocol/sdk/client/sse.js": transport("SSEClientTransport"),
  "@copilotkit/runtime": `${fake} export const CopilotRuntime = fake; export const ExperimentalEmptyAdapter = fake; export const copilotRuntimeNextJSAppRouterEndpoint = globalThis.__routeAccessTest.runtimeEndpoint;`,
  "@copilotkit/runtime/v2": "export class BuiltInAgent { use() {} } export const defineTool = (tool) => tool;",
  "@ag-ui/mastra": "export const MastraAgent = globalThis.__routeAccessTest.MastraAgent;",
  "@ag-ui/mcp-apps-middleware": "export const MCPAppsMiddleware = globalThis.__routeAccessTest.MCPAppsMiddleware; export const getServerHash = () => '';",
  "@mastra/core/agent": `${fake} export const Agent = fake;`,
  "@mastra/mcp": "export const MCPClient = globalThis.__routeAccessTest.MCPClient;",
  "@ai-sdk/openai": `${fake} export const createOpenAI = fake;`,
  "rxjs": "export class Observable { constructor(subscribe) { this.subscribe = subscribe; } }",
  "rxjs/operators": "export const map = () => (source) => source;",
  "zod": `${fake} export const z = fake;`,
  "@/lib/workspace/merge-download-kit": "export const getBaseKitPath = () => null; export const mergeE2bWorkspaceIntoBaseKit = async () => { throw new Error('Not used'); };",
};
const webRoot = new URL("../", import.meta.url);
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier in stubs) {
      return { url: `data:text/javascript,${encodeURIComponent(stubs[specifier])}`, shortCircuit: true };
    }
    if (specifier.startsWith("@/")) {
      const base = new URL(specifier.slice(2), webRoot).href;
      const url = [`${base}.ts`, `${base}/index.ts`].find((candidate) => existsSync(new URL(candidate)));
      if (url) return { url, shortCircuit: true };
    }
    if (specifier.startsWith("./") && !/\.\w+$/.test(specifier) && context.parentURL?.startsWith(webRoot.href)) {
      return nextResolve(`${specifier}.ts`, context);
    }
    return nextResolve(specifier, context);
  },
});
const previous = {};
for (const name of ["NODE_ENV", "BUILDER_ACCESS_TOKEN", "DEFAULT_MCP_SERVERS", "E2B_TEMPLATE"]) {
  previous[name] = process.env[name];
  delete process.env[name];
}
// A server the operator configured, on a private address
process.env.DEFAULT_MCP_SERVERS = JSON.stringify([{ type: "http", url: "http://10.1.2.3:9000/mcp", serverId: "internal" }]);

const PUBLIC_MCP = "https://93.184.216.34/mcp";
const routes = {
  "workspace/exec": { workspaceId: "ws", cmd: "echo hi" },
  "workspace/provision": { name: "demo" },
  "workspace/read-file": { workspaceId: "ws", path: "a.txt" },
  "workspace/write-file": { workspaceId: "ws", path: "a.txt", content: "x" },
  "workspace/edit-file": { workspaceId: "ws", path: "a.txt", search: "", replace: "x" },
  "workspace/info": { workspaceId: "ws" },
  "workspace/download": { workspaceId: "ws" },
  "mcp-introspect": { endpoint: PUBLIC_MCP },
  "call-tool": { endpoint: PUBLIC_MCP, toolName: "tool" },
  "mastra-agent": {},
  "copilotkit": {},
};
const AGENT_ROUTES = ["mastra-agent", "copilotkit"];
const handlers = {};
for (const name of Object.keys(routes)) {
  handlers[name] = (await import(`../app/api/${name}/route.ts`)).POST;
}
const { mcpFetch } = await import("../lib/mcp-defaults.ts");
hooks.deregister();
delete globalThis.__routeAccessTest;
test.after(() => {
  for (const [name, value] of Object.entries(previous)) {
    if (value === undefined) delete process.env[name];
    else process.env[name] = value;
  }
});

const basic = (password) => `Basic ${Buffer.from(`builder:${password}`).toString("base64")}`;

/** Calls one route and reports its status and whether a sandbox, an MCP server or the model was reached. */
async function call(t, name, { env = {}, host = "localhost:3000", origin, authorization, servers, body = routes[name] } = {}) {
  t.mock.method(console, "log", () => {});
  t.mock.method(console, "warn", () => {});
  t.mock.method(console, "error", () => {});
  for (const list of [state.sandbox, state.connects, state.servers, state.fetches, state.runs]) list.length = 0;
  delete process.env.NODE_ENV;
  delete process.env.BUILDER_ACCESS_TOKEN;
  Object.assign(process.env, env);
  const headers = { host, "content-type": "application/json" };
  if (origin) headers.origin = origin;
  if (authorization) headers.authorization = authorization;
  if (servers) headers["x-mcp-servers"] = JSON.stringify(servers);
  const response = await handlers[name](
    new Request(`http://${host}/api/${name}`, { method: "POST", headers, body: JSON.stringify(body) }),
  );
  const reached = state.sandbox.length + state.connects.length + state.servers.length + state.runs.length;
  return { response, status: response.status, reached };
}

const DEV = { NODE_ENV: "development" };
const PROD = { NODE_ENV: "production" };
const TOKEN = "offline-test-token";

test("local dev without a token serves its own pages on localhost", async (t) => {
  for (const name of Object.keys(routes)) {
    for (const request of [
      {},
      { origin: "http://localhost:3000" },
      { host: "127.0.0.1:3000", origin: "http://127.0.0.1:3000" },
      { host: "[::1]:3000" },
    ]) {
      const result = await call(t, name, { env: DEV, ...request });
      assert.ok(![401, 403].includes(result.status), `${name} ${JSON.stringify(request)} answered ${result.status}`);
      assert.ok(result.reached > 0, `${name} ${JSON.stringify(request)} did not run`);
    }
  }
});

test("local dev without a token refuses other sites and other hosts", async (t) => {
  for (const name of Object.keys(routes)) {
    for (const request of [
      { origin: "https://evil.example" }, // a page the developer happens to visit
      { origin: "http://localhost:5173" }, // another local app
      { origin: "null" }, // sandboxed frame
      { host: "evil.example" }, // DNS rebinding
      { host: "192.168.1.20:3000" }, // opened from another machine
      { host: "localhost.evil.example:3000" },
    ]) {
      const result = await call(t, name, { env: DEV, ...request });
      assert.equal(result.status, 403, `${name} ${JSON.stringify(request)}`);
      assert.equal(result.reached, 0, `${name} ${JSON.stringify(request)} ran`);
    }
  }
});

test("a production build without BUILDER_ACCESS_TOKEN refuses every route", async (t) => {
  for (const name of Object.keys(routes)) {
    // A Host header naming localhost proves nothing about the caller
    for (const request of [{}, { origin: "http://localhost:3000" }, { host: "builder.example" }]) {
      const result = await call(t, name, { env: PROD, ...request });
      assert.equal(result.status, 403, `${name} ${JSON.stringify(request)}`);
      assert.equal(result.reached, 0, `${name} ${JSON.stringify(request)} ran`);
    }
  }
});

test("with BUILDER_ACCESS_TOKEN every route needs it as the Basic password", async (t) => {
  for (const name of Object.keys(routes)) {
    for (const mode of [DEV, PROD]) {
      const env = { ...mode, BUILDER_ACCESS_TOKEN: TOKEN };
      for (const authorization of [undefined, basic("wrong"), basic(""), `Bearer ${TOKEN}`, basic(TOKEN).replace("Basic", "Bearer"), "Basic", "Basic %%%"]) {
        const result = await call(t, name, { env, authorization });
        assert.equal(result.status, 401, `${name} ${authorization}`);
        assert.match(result.response.headers.get("www-authenticate") ?? "", /^Basic /, name);
        assert.equal(result.reached, 0, `${name} ${authorization} ran`);
      }
      const result = await call(t, name, { env, host: "builder.example", authorization: basic(TOKEN) });
      assert.ok(![401, 403].includes(result.status), `${name} answered ${result.status} to the right token`);
      assert.ok(result.reached > 0, `${name} did not run with the right token`);
    }
  }
});

test("MCP routes connect only to allowed endpoints", async (t) => {
  const deployed = { env: { ...PROD, BUILDER_ACCESS_TOKEN: TOKEN }, authorization: basic(TOKEN) };
  const local = { env: DEV };
  const cases = [
    // The app's own local MCP servers, only while running locally
    [local, "http://localhost:3108/mcp", true],
    [local, "http://127.0.0.1:3109/", true],
    [local, "http://[::1]:3109/mcp", true],
    [deployed, "http://localhost:3108/mcp", false],
    [deployed, "http://127.0.0.1:3109/", false],
    [deployed, "http://[::1]:3109/mcp", false],
    [deployed, "http://[::ffff:127.0.0.1]/", false],
    [deployed, "http://2130706433/", false], // 127.0.0.1 as a number
    [deployed, "http://0.0.0.0:3108/mcp", false],
    // Private networks and cloud metadata, in both modes
    ...[local, deployed].flatMap((mode) => [
      [mode, "http://169.254.169.254/latest/meta-data/", false],
      [mode, "http://10.0.0.5/mcp", false],
      [mode, "http://172.16.0.1/mcp", false],
      [mode, "http://192.168.1.10:8080/mcp", false],
      [mode, "http://100.64.0.1/mcp", false],
      [mode, "http://[fd00::1]/mcp", false],
      [mode, "http://[fe80::1]/mcp", false],
      [mode, "http://10.1.2.3:22/", false], // the configured host, another port
      [mode, "file:///etc/passwd", false],
      [mode, "ftp://93.184.216.34/mcp", false],
      [mode, "not a url", false],
      [mode, PUBLIC_MCP, true],
      [mode, "http://10.1.2.3:9000/mcp", true], // listed in DEFAULT_MCP_SERVERS
    ]),
  ];
  for (const name of ["mcp-introspect", "call-tool"]) {
    for (const [mode, endpoint, allowed] of cases) {
      const result = await call(t, name, { ...mode, body: { ...routes[name], endpoint } });
      const label = `${name} ${mode.env.NODE_ENV} ${endpoint}`;
      if (allowed) {
        assert.equal(result.status, 200, label);
        assert.deepEqual(state.connects, [new URL(endpoint).href], label);
      } else {
        assert.equal(result.status, 400, label);
        assert.deepEqual(state.connects, [], label);
      }
    }
  }
});

test("addresses outside public unicast space are refused and public addresses pass", async (t) => {
  const refused = [
    "[64:ff9b::a9fe:a9fe]", // NAT64 form of 169.254.169.254
    "[64:ff9b::a00:1]", // NAT64 form of 10.0.0.1
    "[64:ff9b:1::a00:1]", // local-use NAT64
    "[2002:a9fe:a9fe::1]", // 6to4 form of 169.254.169.254
    "[2002:5db8:d822::1]", // 6to4 form of a public address
    "[2001:0:4136:e378:8000:63bf:f5ff:fffe]", // Teredo
    "[2001:db8::1]", // documentation
    "[3fff::1]",
    "[::a9fe:a9fe]", // IPv4-compatible form of 169.254.169.254
    "[::ffff:169.254.169.254]", // IPv4-mapped
    "[::ffff:10.0.0.1]",
    "[fec0::1]", // old site-local
    "[::]",
    "198.18.0.1", // benchmarking
    "192.0.0.192", // protocol assignments
    "192.0.2.1", // documentation
    "198.51.100.1",
    "203.0.113.1",
    "192.88.99.1", // old 6to4 relays
    "240.0.0.1", // reserved
    "255.255.255.255",
  ];
  const allowed = [
    "93.184.216.34",
    "8.8.8.8",
    "1.1.1.1",
    "[2606:4700:4700::1111]",
    "[2001:4860:4860::8888]",
    "[::ffff:93.184.216.34]", // IPv4-mapped form of a public address
  ];
  const modes = [{ env: DEV }, { env: { ...PROD, BUILDER_ACCESS_TOKEN: TOKEN }, authorization: basic(TOKEN) }];
  for (const name of ["mcp-introspect", "call-tool"]) {
    for (const mode of modes) {
      for (const host of [...refused, ...allowed]) {
        const result = await call(t, name, { ...mode, body: { ...routes[name], endpoint: `http://${host}/mcp` } });
        const label = `${name} ${mode.env.NODE_ENV} ${host}`;
        assert.equal(result.status, allowed.includes(host) ? 200 : 400, label);
        assert.equal(state.connects.length, allowed.includes(host) ? 1 : 0, label);
      }
    }
  }
});

test("a host name is refused when any of its addresses is private or cannot be found", async (t) => {
  const answers = {
    "mixed.example": [{ address: "93.184.216.34", family: 4 }, { address: "10.0.0.7", family: 4 }],
    "mapped.example": [{ address: "::ffff:169.254.169.254", family: 6 }],
    "public.example": [{ address: "93.184.216.34", family: 4 }],
  };
  t.mock.method(dns, "lookup", async (host) => {
    if (!(host in answers)) throw new Error(`getaddrinfo ENOTFOUND ${host}`);
    return answers[host];
  });
  for (const name of ["mcp-introspect", "call-tool"]) {
    for (const [host, allowed] of [["mixed.example", false], ["mapped.example", false], ["missing.example", false], ["public.example", true]]) {
      const result = await call(t, name, { env: DEV, body: { ...routes[name], endpoint: `https://${host}/mcp` } });
      assert.equal(result.status, allowed ? 200 : 400, `${name} ${host}`);
      assert.equal(state.connects.length, allowed ? 1 : 0, `${name} ${host}`);
    }
  }
});

test("the agent routes leave out the servers of a caller's list that are not allowed", async (t) => {
  const local = "http://localhost:3108/mcp";
  const internal = "http://10.1.2.3:9000/mcp"; // listed in DEFAULT_MCP_SERVERS
  const servers = [
    { type: "http", url: PUBLIC_MCP, serverId: "public" },
    { type: "http", url: "http://169.254.169.254/latest/meta-data/", serverId: "metadata" },
    { type: "sse", url: "http://192.168.1.10:8080/mcp", serverId: "lan" },
    { type: "http", url: local, serverId: "local" },
    { type: "http", url: "file:///etc/passwd", serverId: "file" },
    { type: "http", serverId: "nothing" },
    "http://169.254.169.254/latest/meta-data/",
    { type: "sse", url: internal, serverId: "internal" },
  ];
  for (const name of AGENT_ROUTES) {
    for (const [mode, kept] of [
      [{ env: { ...PROD, BUILDER_ACCESS_TOKEN: TOKEN }, authorization: basic(TOKEN) }, [PUBLIC_MCP, internal]],
      [{ env: DEV }, [PUBLIC_MCP, local, internal]],
    ]) {
      const result = await call(t, name, { ...mode, servers });
      const label = `${name} ${mode.env.NODE_ENV}`;
      assert.equal(result.status, 200, label);
      assert.deepEqual([...state.servers], kept, label);
      // Only the Mastra route connects by itself, to read the tool list
      assert.deepEqual([...state.connects], name === "mastra-agent" ? kept : [], label);
      assert.equal(state.runs.length, 1, label);
    }
  }
});

test("a widget request through the Mastra agent reaches only a server that was kept", async (t) => {
  const kept = { http: PUBLIC_MCP, sse: "https://93.184.216.34/sse" };
  const servers = [
    { type: "http", url: kept.http, serverId: "http" },
    { type: "sse", url: kept.sse, serverId: "sse" },
    { type: "http", url: "http://169.254.169.254/latest/meta-data/", serverId: "metadata" },
  ];
  await call(t, "mastra-agent", { env: DEV, servers });
  const ask = (serverId) =>
    new Promise((resolve) => {
      const events = [];
      state.connects.length = 0;
      state.fetches.length = 0;
      state
        .middleware({ runId: "run", threadId: "thread", forwardedProps: { __proxiedMCPRequest: { serverId, method: "ping" } } })
        .subscribe({ next: (event) => events.push(event), complete: () => resolve(events.at(-1).result) });
    });
  assert.match((await ask("metadata")).error, /Unknown MCP server/);
  assert.deepEqual([...state.connects], []);
  for (const [serverId, url] of Object.entries(kept)) {
    assert.deepEqual(await ask(serverId), {}, serverId);
    assert.deepEqual([...state.connects], [url]);
    assert.deepEqual([...state.fetches], [mcpFetch], serverId);
  }
});

test("every MCP connection is made with the fetch that checks redirects", async (t) => {
  const servers = [
    { type: "http", url: PUBLIC_MCP, serverId: "http" },
    { type: "sse", url: "https://93.184.216.34/sse", serverId: "sse" },
  ];
  for (const [name, options, connections] of [
    ["mcp-introspect", {}, 1],
    ["call-tool", {}, 1],
    ["mastra-agent", { servers }, 4], // each server once for the tool list, once in the Mastra client
  ]) {
    for (const sseOnly of [false, true]) {
      state.sseOnly = sseOnly && name !== "mastra-agent";
      try {
        await call(t, name, { env: DEV, ...options });
      } finally {
        state.sseOnly = false;
      }
      assert.equal(state.fetches.length, connections, name);
      assert.ok(state.fetches.every((used) => used === mcpFetch), `${name} sseOnly=${sseOnly}`);
    }
  }
});

test("a redirect from an MCP server is followed only to an allowed endpoint", async (t) => {
  const redirect = (status, location) => () => new Response(null, { status, headers: { location } });
  const pages = {
    "https://93.184.216.34/metadata": redirect(307, "http://169.254.169.254/latest/meta-data/"),
    "https://93.184.216.34/lan": redirect(302, "//192.168.1.10/mcp"),
    "https://93.184.216.34/local": redirect(308, "http://localhost:3108/mcp"),
    "https://93.184.216.34/file": redirect(301, "file:///etc/passwd"),
    "https://93.184.216.34/moved": redirect(308, "/v2/mcp"),
    "https://93.184.216.34/see-other": redirect(303, "https://93.184.216.35/result"),
    "https://93.184.216.34/found": redirect(302, "https://93.184.216.35/result"),
    "https://93.184.216.34/loop": redirect(307, "/loop"),
    "https://93.184.216.34/v2/mcp": () => Response.json({ ok: true }),
    "https://93.184.216.35/result": () => Response.json({ ok: true }),
  };
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push([String(url), init.method, init.body, init.redirect]);
    return pages[url]();
  });
  const post = async (path) => {
    calls.length = 0;
    return mcpFetch(new URL(path, "https://93.184.216.34/"), { method: "POST", body: "{}" });
  };
  delete process.env.NODE_ENV;
  Object.assign(process.env, PROD, { BUILDER_ACCESS_TOKEN: TOKEN });

  for (const path of ["/metadata", "/lan", "/local", "/file"]) {
    await assert.rejects(post(path), /not allowed/, path);
    assert.deepEqual(calls, [[`https://93.184.216.34${path}`, "POST", "{}", "manual"]], path);
  }
  assert.equal((await post("/moved")).status, 200);
  assert.deepEqual(calls.at(-1), ["https://93.184.216.34/v2/mcp", "POST", "{}", "manual"]);
  for (const path of ["/see-other", "/found"]) {
    assert.equal((await post(path)).status, 200, path);
    assert.deepEqual(calls.at(-1), ["https://93.184.216.35/result", "GET", undefined, "manual"], path);
  }
  await assert.rejects(post("/loop"), /Too many redirects/);
  assert.ok(calls.length <= 6, `${calls.length} requests in a redirect loop`);

  // The local MCP servers of this repo stay reachable while the app runs locally
  delete process.env.BUILDER_ACCESS_TOKEN;
  Object.assign(process.env, DEV);
  pages["http://localhost:3108/mcp"] = () => Response.json({ ok: true });
  assert.equal((await post("/local")).status, 200);
});

test("a redirect to another origin does not carry the caller's credentials", async (t) => {
  const pages = {
    "https://93.184.216.34/moved": [308, "/v2/mcp"],
    "https://93.184.216.34/elsewhere": [307, "https://93.184.216.35/result"],
    "https://93.184.216.34/other-port": [307, "https://93.184.216.34:8443/result"],
  };
  const sent = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    sent.push(new Headers(init.headers));
    const [status, location] = pages[url] ?? [200];
    return new Response(null, { status, headers: location ? { location } : {} });
  });
  delete process.env.NODE_ENV;
  Object.assign(process.env, PROD, { BUILDER_ACCESS_TOKEN: TOKEN });
  const credentials = { authorization: "Bearer fixture", cookie: "session=fixture", "proxy-authorization": "Basic fixture" };
  for (const [path, kept] of [["/moved", true], ["/elsewhere", false], ["/other-port", false]]) {
    sent.length = 0;
    await mcpFetch(`https://93.184.216.34${path}`, {
      method: "POST",
      body: "{}",
      headers: { ...credentials, "content-type": "application/json" },
    });
    assert.equal(sent.length, 2, path);
    assert.equal(sent[1].get("content-type"), "application/json", path);
    for (const [name, value] of Object.entries(credentials)) {
      assert.equal(sent[0].get(name), value, `${path} ${name} on the first request`);
      assert.equal(sent[1].get(name), kept ? value : null, `${path} ${name} after the redirect`);
    }
  }
});

test("workspace/info answers 404 only when the sandbox is gone", async (t) => {
  t.after(() => {
    state.connectError = null;
  });
  for (const [error, status] of [
    [new SandboxNotFoundError("Paused sandbox ws not found"), 404],
    [new Error("fetch failed"), 500],
  ]) {
    state.connectError = error;
    const result = await call(t, "workspace/info", { env: DEV });
    assert.equal(result.status, status, error.message);
  }
});

test("edit-file writes the replacement text as it was sent", async (t) => {
  state.file = "const price = OLD;\n";
  const replace = "'$& costs $1, $$5 or $`'";
  const result = await call(t, "workspace/edit-file", {
    env: DEV,
    body: { workspaceId: "ws", path: "a.txt", search: "OLD", replace },
  });
  assert.equal(result.status, 200);
  assert.equal(state.file, `const price = ${replace};\n`);
});
