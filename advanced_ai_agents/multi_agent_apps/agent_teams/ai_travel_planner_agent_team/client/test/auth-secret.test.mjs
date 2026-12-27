import { test } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { readFileSync } from "node:fs";
import { resolveAuthSecret } from "../lib/auth-secret.ts";

const strong = "k3J9vQ2mX7pL0aZ8wE5rT1yU6iO4sD3fG7hB2nM9cV0=";
const other = "Zx8Nq1Lw6Ty3Ub0Pe5Rk9Sm2Vd7Hf4Jg1Ca8Wo3Xi6Y=";
const production = (env) => ({ NODE_ENV: "production", ...env });

test("production rejects a missing signing secret", () => {
  for (const env of [
    {},
    { BETTER_AUTH_SECRET: "" },
    { BETTER_AUTH_SECRET: "   \n" },
    { BETTER_AUTH_SECRET: "", AUTH_SECRET: " " },
    { BETTER_AUTH_SECRET: undefined, AUTH_SECRET: undefined },
  ]) {
    assert.throws(() => resolveAuthSecret(production(env)), /BETTER_AUTH_SECRET is not set/);
  }
});

test("production rejects the published default, short and reused secrets", () => {
  for (const secret of ["better-auth-secret-123456789", " better-auth-secret-123456789 ", "short", "a".repeat(31)]) {
    for (const name of ["BETTER_AUTH_SECRET", "AUTH_SECRET"]) {
      assert.throws(() => resolveAuthSecret(production({ [name]: secret })), /at least 32 characters/);
    }
  }
  assert.throws(
    () => resolveAuthSecret(production({ BETTER_AUTH_SECRET: strong, BACKEND_API_SECRET: ` ${strong}\n` })),
    /separately from BACKEND_API_SECRET/,
  );
});

test("production accepts a private secret from either variable", () => {
  assert.equal(resolveAuthSecret(production({ BETTER_AUTH_SECRET: ` ${strong}\n` })), strong);
  assert.equal(resolveAuthSecret(production({ AUTH_SECRET: strong })), strong);
  assert.equal(resolveAuthSecret(production({ BETTER_AUTH_SECRET: "  ", AUTH_SECRET: strong })), strong);
  assert.equal(resolveAuthSecret(production({ BETTER_AUTH_SECRET: strong, AUTH_SECRET: other })), strong);
  assert.equal(resolveAuthSecret(production({ BETTER_AUTH_SECRET: strong, BACKEND_API_SECRET: other })), strong);
  assert.equal(resolveAuthSecret(production({ BETTER_AUTH_SECRET: "a".repeat(32) })), "a".repeat(32));
});

test("development and the build step do not need a secret", () => {
  for (const env of [{}, { NODE_ENV: "development" }, { NODE_ENV: "test" },
    { NODE_ENV: "production", NEXT_PHASE: "phase-production-build" }]) {
    assert.equal(resolveAuthSecret(env), undefined);
    assert.equal(resolveAuthSecret({ ...env, BETTER_AUTH_SECRET: "local" }), "local");
  }
  // Only the build phase is exempt; the production server is not.
  assert.throws(() => resolveAuthSecret(production({ NEXT_PHASE: "phase-production-server" })), /is not set/);
});

// Load the real lib/auth.ts with only the packages that need a database replaced.
let loads = 0;
async function loadAuth(env) {
  const keys = ["NODE_ENV", "NEXT_PHASE", "BETTER_AUTH_SECRET", "AUTH_SECRET", "BACKEND_API_SECRET"];
  const saved = Object.fromEntries(keys.map((key) => [key, process.env[key]]));
  for (const key of keys) delete process.env[key];
  Object.assign(process.env, env);
  const sources = new Map([
    ["better-auth", "export const betterAuth=(options)=>({options})"],
    ["better-auth/adapters/prisma", "export const prismaAdapter=()=>({})"],
    ["@/lib/generated/prisma", "export class PrismaClient{}"],
  ]);
  const hooks = registerHooks({ resolve(id, ctx, next) {
    if (sources.has(id)) return { url: "data:text/javascript," + encodeURIComponent(sources.get(id)), shortCircuit: true };
    if (id === "@/lib/auth-secret") return next("./auth-secret.ts", ctx);
    return next(id, ctx);
  } });
  try {
    return await import(`../lib/auth.ts?load=${++loads}`);
  } finally {
    hooks.deregister();
    for (const key of keys) {
      if (saved[key] === undefined) delete process.env[key];
      else process.env[key] = saved[key];
    }
  }
}

test("the auth server refuses to start in production without a secret", async () => {
  await assert.rejects(loadAuth({ NODE_ENV: "production" }), /BETTER_AUTH_SECRET is not set/);
  await assert.rejects(
    loadAuth({ NODE_ENV: "production", BETTER_AUTH_SECRET: "better-auth-secret-123456789" }),
    /at least 32 characters/,
  );
});

test("the auth server signs with the configured secret", async () => {
  const { auth } = await loadAuth({ NODE_ENV: "production", BETTER_AUTH_SECRET: strong });
  assert.equal(auth.options.secret, strong);
  const fallback = await loadAuth({ NODE_ENV: "production", AUTH_SECRET: other });
  assert.equal(fallback.auth.options.secret, other);
  const local = await loadAuth({ NODE_ENV: "development" });
  assert.equal(local.auth.options.secret, undefined);
});

test("setup files tell operators to set a separate signing secret", () => {
  const example = readFileSync(new URL("../.env.example", import.meta.url), "utf8");
  assert.match(example, /^BETTER_AUTH_SECRET=$/m);
  assert.match(example, /^BACKEND_API_SECRET=$/m);
  for (const file of ["../README.md", "../../README.md"]) {
    assert.match(readFileSync(new URL(file, import.meta.url), "utf8"), /BETTER_AUTH_SECRET/);
  }
});
