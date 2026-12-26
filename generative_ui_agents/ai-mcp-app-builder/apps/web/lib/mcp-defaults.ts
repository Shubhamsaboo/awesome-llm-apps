/**
 * Server-side default MCP servers when no x-mcp-servers header is present.
 * Unset = no defaults. Set DEFAULT_MCP_SERVERS (JSON array) to pre-fill.
 */

import { promises as dns } from "node:dns";
import { BlockList } from "node:net";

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
    if (!Array.isArray(parsed)) return BUILTIN_DEFAULTS;
    const filtered = parsed.filter(
      (s): s is McpServerConfig =>
        s != null &&
        typeof s.url === "string" &&
        (s.type === "http" || s.type === "sse"),
    );
    return filtered.length > 0 ? filtered : BUILTIN_DEFAULTS;
  } catch {
    return BUILTIN_DEFAULTS;
  }
}

let cached: McpServerConfig[] | null = null;

/** Default MCP server configs for API routes when header is absent. */
export function getDefaultMcpServers(): McpServerConfig[] {
  if (cached === null) cached = parseDefaultMcpServers();
  return cached;
}

const LOOPBACK = new BlockList();
LOOPBACK.addSubnet("127.0.0.0", 8);
LOOPBACK.addAddress("::1", "ipv6");

/**
 * IPv4 ranges that are not public: private, shared, link-local (cloud
 * metadata), protocol, documentation, benchmark, multicast and reserved.
 * A BlockList applies IPv4 rules to IPv4-mapped IPv6 addresses as well.
 */
const NOT_PUBLIC_V4 = new BlockList();
for (const [network, prefix] of [
  ["0.0.0.0", 8],
  ["10.0.0.0", 8],
  ["100.64.0.0", 10],
  ["169.254.0.0", 16],
  ["172.16.0.0", 12],
  ["192.0.0.0", 24],
  ["192.0.2.0", 24],
  ["192.88.99.0", 24],
  ["192.168.0.0", 16],
  ["198.18.0.0", 15],
  ["198.51.100.0", 24],
  ["203.0.113.0", 24],
  ["224.0.0.0", 3],
] as const) {
  NOT_PUBLIC_V4.addSubnet(network, prefix);
}

/**
 * IPv6 is public only as an IPv4-mapped address (judged by the IPv4 rules) or
 * as global unicast outside Teredo, 6to4 and the documentation ranges, which
 * can carry a private IPv4 address. Everything else is refused.
 */
const MAPPED_V4 = new BlockList();
MAPPED_V4.addSubnet("::ffff:0:0", 96, "ipv6");
const GLOBAL_V6 = new BlockList();
GLOBAL_V6.addSubnet("2000::", 3, "ipv6");
const NOT_PUBLIC_V6 = new BlockList();
NOT_PUBLIC_V6.addSubnet("2001::", 32, "ipv6");
NOT_PUBLIC_V6.addSubnet("2001:db8::", 32, "ipv6");
NOT_PUBLIC_V6.addSubnet("2002::", 16, "ipv6");
NOT_PUBLIC_V6.addSubnet("3fff::", 20, "ipv6");

/**
 * Whether the server may connect to an MCP endpoint a caller named.
 * Servers from DEFAULT_MCP_SERVERS are always allowed. Other endpoints must be
 * http(s) and must not resolve to a private address. Loopback (the local MCP
 * servers of this repo) is allowed only in local dev without an access token.
 * The address is checked before the connection, not during it: keep the
 * deployment's own network closed as well. Redirects are checked by mcpFetch.
 */
export async function isAllowedMcpEndpoint(endpoint: string): Promise<boolean> {
  if (!URL.canParse(endpoint)) return false;
  const url = new URL(endpoint);
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  if (
    getDefaultMcpServers().some(
      (s) => URL.canParse(s.url) && new URL(s.url).origin === url.origin,
    )
  ) {
    return true;
  }

  const localDev =
    !process.env.BUILDER_ACCESS_TOKEN && process.env.NODE_ENV !== "production";
  try {
    const addresses = await dns.lookup(url.hostname.replace(/^\[|\]$/g, ""), {
      all: true,
    });
    return (
      addresses.length > 0 &&
      addresses.every(({ address, family }) => {
        const type = family === 6 ? "ipv6" : "ipv4";
        if (LOOPBACK.check(address, type)) return localDev;
        if (NOT_PUBLIC_V4.check(address, type)) return false;
        return (
          type === "ipv4" ||
          MAPPED_V4.check(address, type) ||
          (GLOBAL_V6.check(address, type) &&
            !NOT_PUBLIC_V6.check(address, type))
        );
      })
    );
  } catch {
    return false;
  }
}

/** The servers of a caller's list that isAllowedMcpEndpoint accepts. */
export async function allowedMcpServers(
  servers: McpServerConfig[],
): Promise<McpServerConfig[]> {
  const allowed: McpServerConfig[] = [];
  for (const server of servers) {
    if (await isAllowedMcpEndpoint(server.url)) {
      allowed.push(server);
    } else {
      console.warn("[mcp] Left out a server that is not allowed:", server.url);
    }
  }
  return allowed;
}

/**
 * fetch for MCP connections. It follows a redirect only to an endpoint that
 * isAllowedMcpEndpoint accepts, so an allowed server cannot send this app on
 * to a private address. Like fetch itself, it does not send credentials on to
 * another origin.
 */
export async function mcpFetch(
  input: string | URL,
  init?: RequestInit,
): Promise<Response> {
  let url = String(input);
  let request: RequestInit = { ...init, redirect: "manual" };
  for (let hop = 0; hop < 5; hop++) {
    const response = await fetch(url, request);
    const location = response.headers.get("location");
    if (![301, 302, 303, 307, 308].includes(response.status) || !location) {
      return response;
    }
    await response.body?.cancel();
    const next = new URL(location, url);
    if (!(await isAllowedMcpEndpoint(next.href))) {
      throw new Error("The MCP server redirected to an endpoint that is not allowed");
    }
    if (next.origin !== new URL(url).origin) {
      const headers = new Headers(request.headers);
      for (const name of ["authorization", "cookie", "proxy-authorization"]) {
        headers.delete(name);
      }
      request = { ...request, headers };
    }
    url = next.href;
    // Like fetch itself: 303, and 301 or 302 after a POST, continue as GET
    if (
      response.status === 303 ||
      (response.status < 303 && request.method === "POST")
    ) {
      request = { ...request, method: "GET", body: undefined };
    }
  }
  throw new Error("Too many redirects from the MCP server");
}
