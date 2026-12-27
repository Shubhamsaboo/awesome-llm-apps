import { DEFAULT_SERVERS } from "../app/constants/mcpServers.ts";

/**
 * Server-side default MCP servers when no x-mcp-servers header is present.
 * Unset = no defaults. Set DEFAULT_MCP_SERVERS (JSON array) to pre-fill.
 */

export type McpServerConfig = {
  type: "http" | "sse";
  url: string;
  serverId?: string;
};

/** Built-in default: Excalidraw MCP server (public, no auth). Override with DEFAULT_MCP_SERVERS env. */
const BUILTIN_DEFAULTS: McpServerConfig[] = [
  { type: "http", url: "https://mcp.excalidraw.com/mcp", serverId: "excalidraw" },
];

/** HTTPS anywhere, or plain HTTP to this machine. Credentials in the URL are refused. */
export function allowedUrl(value: unknown): value is string {
  if (typeof value !== "string" || !URL.canParse(value)) return false;
  const url = new URL(value);
  if (url.username || url.password) return false;
  return url.protocol === "https:" ||
    (url.protocol === "http:" && /^(localhost|127(\.\d{1,3}){3}|\[::1\])$/.test(url.hostname));
}

function parseDefaultMcpServers(): McpServerConfig[] {
  const raw = process.env.DEFAULT_MCP_SERVERS;
  if (raw == null || raw === "") return BUILTIN_DEFAULTS;
  try {
    const parsed = JSON.parse(raw) as McpServerConfig[];
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((s, index) => {
      if (allowedUrl(s?.url) && (s.type === "http" || s.type === "sse")) return true;
      // Do not print the URL: it may carry credentials.
      console.warn(`[mcp-defaults] Skipped DEFAULT_MCP_SERVERS entry ${index + 1}: it needs type http or sse, and an https URL (or http on localhost) without credentials`);
      return false;
    });
  } catch {
    return [];
  }
}

let cached: McpServerConfig[] | null = null;

/** Default MCP server configs for API routes when header is absent. */
export function getDefaultMcpServers(): McpServerConfig[] {
  if (cached === null) cached = parseDefaultMcpServers();
  return cached;
}

// Trusted URLs and when their trust ends. Starts with the servers the sidebar lists.
// The rest is lost on restart: refresh workspace info, or add the server again.
const registry = globalThis as typeof globalThis & { builderHosts?: Map<string, number> };
const hosts = registry.builderHosts ??= new Map<string, number>(
  DEFAULT_SERVERS.filter((s) => allowedUrl(s.endpoint)).map((s) => [s.endpoint, Infinity]),
);

/** For a server the signed-in operator typed into the sidebar form. */
export function registerServer(url: unknown): boolean {
  if (!allowedUrl(url)) return false;
  hosts.set(url, Infinity);
  return true;
}

export function registerWorkspace(url: string) {
  for (const [key, expiry] of hosts) if (expiry <= Date.now()) hosts.delete(key);
  hosts.set(url, Math.max(hosts.get(url) ?? 0, Date.now() + 3600000));
}

export function trustedServer(url: string): McpServerConfig | undefined {
  const configured = getDefaultMcpServers().find((server) => server.url === url);
  if (configured) return configured;
  if ((hosts.get(url) ?? 0) > Date.now()) return { url, type: "http" };
}

export function selectedServers(headers: Headers): McpServerConfig[] {
  const raw = headers.get("x-mcp-servers");
  if (raw === null) return getDefaultMcpServers();
  try {
    const items = JSON.parse(raw);
    if (!Array.isArray(items) || items.length > 16) return [];
    return items.flatMap((item) => {
      const server = trustedServer(item?.url);
      if (!server) return [];
      const id = item?.serverId;
      return [{ ...server, serverId: server.serverId ??
        (typeof id === "string" && /^[a-zA-Z0-9_-]{1,64}$/.test(id) ? id : undefined) }];
    });
  } catch {
    return [];
  }
}

export const directFetch: typeof fetch = (input, init) =>
  fetch(input, { ...init, redirect: "error" });
