import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";
import builtAgent from "../dist/index.js";
import probeModule from "../dist/src/tools/probe-endpoint.js";
import commitsModule from "../dist/src/tools/recent-commits.js";
import rollbackModule from "../dist/src/tools/rollback-service.js";

const originalFetch = globalThis.fetch;

function parseToolJson(result) {
  assert.ok(Array.isArray(result?.output) && result.output.length > 0, "Expected FastAgent tool output");
  return JSON.parse(result.output[0].text);
}

afterEach(() => {
  globalThis.fetch = originalFetch;
});

describe("ai-sre-incident-triage-agent build", () => {
  it("compiles a valid FastAgent build with codingTools disabled, codemode enabled, and 3 registered tools", () => {
    assert.equal(builtAgent.name, "ai-sre-incident-triage-agent");
    assert.equal(builtAgent.config.codingTools, false);
    assert.equal(builtAgent.config.codemode, true);
    assert.equal(builtAgent.registry.tools.length, 3);
  });
});

describe("probe_endpoint tool", () => {
  it("blocks non-HTTPS, localhost, and private IP targets against SSRF", async () => {
    const tool = probeModule.build({});

    const httpResult = parseToolJson(await tool.execute({ url: "http://example.com/health" }));
    assert.equal(httpResult.ok, false);
    assert.match(httpResult.error, /https/i);

    for (const blocked of [
      "https://localhost/health",
      "https://127.0.0.1/health",
      "https://169.254.169.254/latest/meta-data",
      "https://10.0.0.5/status",
      "https://192.168.1.10/status",
      "https://service.internal/health",
    ]) {
      const res = parseToolJson(await tool.execute({ url: blocked }));
      assert.equal(res.ok, false, `Expected ${blocked} to be blocked`);
      assert.match(res.error, /not permitted/i);
    }
  });

  it("enforces PROBE_ALLOWED_HOSTS when configured and summarizes mocked responses", async () => {
    const tool = probeModule.build({ PROBE_ALLOWED_HOSTS: "api.example.com" });

    const denied = parseToolJson(await tool.execute({ url: "https://other.example.com/health" }));
    assert.equal(denied.ok, false);
    assert.match(denied.error, /not permitted/i);

    globalThis.fetch = async () =>
      new Response('{"status":"degraded"}', {
        status: 503,
        headers: { "content-type": "application/json" },
      });

    const okRes = parseToolJson(await tool.execute({ url: "https://api.example.com/health" }));
    assert.equal(okRes.ok, false);
    assert.equal(okRes.status, 503);
    assert.equal(okRes.contentType, "application/json");
    assert.match(okRes.bodyPreview, /degraded/);
  });
});

describe("recent_commits tool", () => {
  it("formats mocked GitHub commit rows cleanly", async () => {
    const tool = commitsModule.build({});
    globalThis.fetch = async (url) => {
      assert.match(String(url), /\/repos\/fastagent-sh\/fastagent\/commits\?per_page=2/);
      return new Response(
        JSON.stringify([
          {
            sha: "abcdef1234567890",
            commit: {
              message: "fix: tighten retry backoff\n\nDetailed body",
              author: { name: "Alex", date: "2026-12-08T10:00:00Z" },
            },
          },
        ]),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    };

    const rows = parseToolJson(await tool.execute({ owner: "fastagent-sh", repo: "fastagent", limit: 2 }));
    assert.equal(rows.length, 1);
    assert.equal(rows[0].sha, "abcdef12");
    assert.equal(rows[0].author, "Alex");
    assert.equal(rows[0].subject, "fix: tighten retry backoff");
  });
});

describe("rollback_service HITL tool", () => {
  it("requires oncall-sre approval policy before execution", () => {
    const tool = rollbackModule.build({});
    const policy = tool.requiresApproval({
      service: "checkout-api",
      targetRelease: "v1.4.2",
      reason: "503 spike after v1.4.3",
    });

    assert.equal(policy.summary, "Approve rollback of checkout-api to v1.4.2");
    assert.equal(policy.includeArgs, true);
    assert.equal(policy.policy.requiredRole, "oncall-sre");
  });

  it("records a dry run when DEPLOY_WEBHOOK_URL is unset and posts when configured", async () => {
    const dryTool = rollbackModule.build({});
    const dryRes = parseToolJson(
      await dryTool.execute({
        service: "checkout-api",
        targetRelease: "v1.4.2",
        reason: "503 spike",
      }),
    );
    assert.equal(dryRes.status, "dry_run_recorded");

    let postedBody = null;
    globalThis.fetch = async (_url, init) => {
      postedBody = JSON.parse(String(init.body));
      return new Response("ok", { status: 200 });
    };

    const liveTool = rollbackModule.build({ DEPLOY_WEBHOOK_URL: "https://deploy.example.com/rollback" });
    const liveRes = parseToolJson(
      await liveTool.execute({
        service: "checkout-api",
        targetRelease: "v1.4.2",
        reason: "503 spike",
      }),
    );
    assert.equal(liveRes.status, "rollback_triggered");
    assert.deepEqual(postedBody, {
      service: "checkout-api",
      targetRelease: "v1.4.2",
      reason: "503 spike",
    });
  });
});
