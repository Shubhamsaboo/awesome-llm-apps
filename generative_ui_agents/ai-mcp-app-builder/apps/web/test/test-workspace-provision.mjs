import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";

// Mock the hosted SDK boundary while importing the complete TypeScript provider.
const sdk = { create: async () => { throw new Error("No sandbox fixture"); } };
globalThis.__provisionTestSdk = sdk;
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === "e2b") {
      return { url: "data:text/javascript,export const Sandbox = globalThis.__provisionTestSdk;", shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
});
const previousTemplate = process.env.E2B_TEMPLATE;
delete process.env.E2B_TEMPLATE;
const { E2BWorkspaceProvider } = await import("../lib/workspace/e2b.ts");
if (previousTemplate !== undefined) process.env.E2B_TEMPLATE = previousTemplate;
hooks.deregister();
delete globalThis.__provisionTestSdk;

function fixture(t, { failAt, nonzero = false, failCleanup = false } = {}) {
  let step = 0;
  let kills = 0;
  const failure = new Error("Provisioning step failed");
  const sandbox = {
    sandboxId: "fixture-sandbox",
    commands: {
      async run() {
        step += 1;
        if (step === failAt) {
          if (nonzero) return { exitCode: 1, stderr: "Command failed" };
          throw failure;
        }
        return { exitCode: 0, stderr: "" };
      },
    },
    getHost() {
      if (failAt === "endpoint") throw failure;
      return "fixture.example.invalid";
    },
    async kill() {
      kills += 1;
      if (failCleanup) throw new Error("Cleanup unavailable");
    },
  };
  t.mock.method(sdk, "create", async () => sandbox);
  t.mock.method(globalThis, "setTimeout", (callback) => { callback(); return 0; });
  return { failure, kills: () => kills };
}

for (const [name, failAt] of [["clone", 1], ["install", 2], ["server start", 3], ["endpoint discovery", "endpoint"]]) {
  test(`cleans up when ${name} throws`, async (t) => {
    const state = fixture(t, { failAt });
    await assert.rejects(new E2BWorkspaceProvider().provision("test"), (error) => error === state.failure);
    assert.equal(state.kills(), 1);
  });
}

test("cleans up nonzero command exits exactly once", async (t) => {
  for (const failAt of [1, 2]) {
    const state = fixture(t, { failAt, nonzero: true });
    await assert.rejects(new E2BWorkspaceProvider().provision("test"), /Command failed/);
    assert.equal(state.kills(), 1);
  }
});

test("cleanup failure does not replace the original provisioning error", async (t) => {
  const state = fixture(t, { failAt: 1, failCleanup: true });
  await assert.rejects(new E2BWorkspaceProvider().provision("test"), (error) => error === state.failure);
  assert.equal(state.kills(), 1);
});

test("successful provisioning keeps the sandbox running", async (t) => {
  const state = fixture(t);
  assert.deepEqual(await new E2BWorkspaceProvider().provision("test"), {
    workspaceId: "fixture-sandbox",
    endpoint: "https://fixture.example.invalid/mcp",
    status: "running",
    path: "/home/user/workspace",
  });
  assert.equal(state.kills(), 0);
});
