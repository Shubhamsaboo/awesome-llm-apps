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
  { type: "http", url: "https://mcp.excalidraw.com", serverId: "excalidraw" },
];

function parseDefaultMcpServers(): McpServerConfig[] {
  const raw = process.env.DEFAULT_MCP_SERVERS;
  if (raw == null || raw === "") return BUILTIN_DEFAULTS;
  try {
    const parsed = JSON.parse(raw) as McpServerConfig[];
    if (!Array.isArray(parsed)) return [];
    const filtered = parsed.filter(
      (s): s is McpServerConfig =>
        s != null &&
        typeof s.url === "string" &&
        (s.type === "http" || s.type === "sse"),
    );
    return filtered.filter((s) => {
      const url = new URL(s.url);
      return url.protocol === "https:" && !url.username && !url.password;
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

// Only the provider can register a dynamic endpoint. Refresh workspace info
// after a server restart to restore its registration.
const registry = globalThis as typeof globalThis & { builderHosts?: Map<string, number> };
const hosts = registry.builderHosts ??= new Map<string, number>();

export function registerWorkspace(url: string) {
  for (const [key, expiry] of hosts) if (expiry <= Date.now()) hosts.delete(key);
  hosts.set(url, Date.now() + 3600000);
}

export function trustedServer(url: string): McpServerConfig | undefined {
  if ((hosts.get(url) ?? 0) > Date.now()) return { url, type: "http" };
  return getDefaultMcpServers().find((server) => server.url === url);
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
