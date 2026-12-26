import { createHash, timingSafeEqual } from "node:crypto";
import { E2BWorkspaceProvider } from "./e2b";
import type { WorkspaceProvider } from "./types";

let _provider: WorkspaceProvider | null = null;

/** Returns a singleton WorkspaceProvider for the current process. */
export function getProvider(): WorkspaceProvider {
  if (!_provider) {
    _provider = new E2BWorkspaceProvider();
  }
  return _provider;
}

const LOOPBACK_HOSTS = ["localhost", "127.0.0.1", "[::1]"];

function sha256(value: string): Buffer {
  return createHash("sha256").update(value).digest();
}

/**
 * Access check for the API routes that run commands, use sandboxes or connect
 * to other servers. Returns the refusal to send back, or null to go on.
 *
 * - BUILDER_ACCESS_TOKEN set: the caller must send it as the HTTP Basic
 *   password. The browser asks for it itself, so no secret is in client code.
 * - No token in a production build: refused. A deployed copy must set one.
 * - No token in `pnpm dev`: only requests addressed to localhost that do not
 *   come from another site. This stops pages the developer visits and DNS
 *   rebinding; it does not prove the caller is local, so set the token when
 *   the dev server is reachable from other machines.
 */
export function checkAccess(req: Request): Response | null {
  const token = process.env.BUILDER_ACCESS_TOKEN;
  if (token) {
    const [scheme, value = ""] = (
      req.headers.get("authorization") ?? ""
    ).split(" ");
    const credentials = Buffer.from(value, "base64").toString();
    const password = credentials.slice(credentials.indexOf(":") + 1);
    if (
      scheme.toLowerCase() === "basic" &&
      timingSafeEqual(sha256(password), sha256(token))
    ) {
      return null;
    }
    return Response.json(
      { error: "Enter the access token of this app as the password" },
      {
        status: 401,
        headers: { "WWW-Authenticate": 'Basic realm="AI MCP App Builder"' },
      },
    );
  }

  if (process.env.NODE_ENV === "production") {
    return Response.json(
      {
        error:
          "Access is not configured. Set BUILDER_ACCESS_TOKEN on the server to use this deployment.",
      },
      { status: 403 },
    );
  }

  const host = (req.headers.get("host") ?? "").toLowerCase();
  const origin = req.headers.get("origin");
  if (
    LOOPBACK_HOSTS.includes(host.replace(/:\d+$/, "")) &&
    (origin === null ||
      (URL.canParse(origin) && new URL(origin).host === host))
  ) {
    return null;
  }
  return Response.json(
    {
      error:
        "Without BUILDER_ACCESS_TOKEN this app only answers its own pages on localhost.",
    },
    { status: 403 },
  );
}

export type {
  WorkspaceProvider,
  WorkspaceInfo,
  ExecOpts,
  ExecResult,
} from "./types";
