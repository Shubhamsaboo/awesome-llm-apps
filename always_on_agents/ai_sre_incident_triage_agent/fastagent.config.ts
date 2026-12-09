import { defineAgent } from "@fastagent-sh/fastagent";

const configuredModel = process.env.FASTAGENT_MODEL?.trim();

export default defineAgent({
  ...(configuredModel ? { model: configuredModel } : {}),
  // Tool-only posture: disable built-in shell/file tools for untrusted alert payloads,
  // while enabling QuickJS-WASM `codemode` so read-only diagnostic probes batch in one turn.
  codingTools: false,
  codemode: true,
  starters: [
    "Triage a 503 spike on https://api.example.com/health and check recent commits in fastagent-sh/fastagent",
    "Summarize the active incident and draft a customer status update",
  ],
  // Optionally connect external observability or issue-tracker MCP servers:
  // mcpServers: {
  //   sentry: {
  //     type: "http",
  //     url: "https://mcp.sentry.example.com/mcp",
  //     headers: { Authorization: "Bearer ${SENTRY_MCP_TOKEN}" },
  //   },
  // },
});
