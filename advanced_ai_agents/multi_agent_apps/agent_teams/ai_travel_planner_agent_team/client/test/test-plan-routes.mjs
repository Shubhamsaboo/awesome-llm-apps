// Offline checks for the plan API routes: every route needs a session, a plan
// belongs to the user who created it, and only the server calls the backend.
// Run from the client folder:
//   node --experimental-strip-types --test test/test-plan-routes.mjs
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";

// In-memory stand-ins for the database and the sign-in. The route handlers are real.
const matches = (row, where) =>
  Object.entries(where).every(([key, value]) => row[key] === value);
const state = { plans: [], statusWrites: [], fail: null };
const find = async ({ where }) => {
  if (state.fail === "owner lookup") throw new Error("Database is down");
  return state.plans.find((plan) => matches(plan, where)) ?? null;
};
const writeStatus = (op) => async (args) => {
  state.statusWrites.push([op, args.where.tripPlanId, (args.data ?? args.update).status]);
  return {};
};
globalThis.__planRoutesTest = {
  prisma: {
    tripPlan: {
      findMany: async ({ where = {} } = {}) => state.plans.filter((plan) => matches(plan, where)),
      findUnique: find,
      findFirst: find,
      create: async ({ data }) => {
        const plan = { id: `plan-${state.plans.length + 1}`, ...data };
        state.plans.push(plan);
        return plan;
      },
      delete: async ({ where }) => {
        state.plans = state.plans.filter((plan) => !matches(plan, where));
      },
    },
    tripPlanStatus: { deleteMany: async () => ({}), upsert: writeStatus("upsert"), update: writeStatus("update") },
    tripPlanOutput: { deleteMany: async () => ({}) },
  },
  auth: {
    api: {
      // The session comes from the request headers, as with better-auth.
      getSession: async ({ headers }) => {
        if (state.fail === "session") throw new Error("Session store is down");
        const user = /session=(\w+)/.exec(headers.get("cookie") ?? "")?.[1];
        return user ? { user: { id: user } } : null;
      },
    },
  },
};
const stubs = {
  "next/server":
    "export class NextRequest extends Request {}\n" +
    "export const NextResponse = { json: (body, init) => Response.json(body, init) };",
  "@/lib/prisma": "export const prisma = globalThis.__planRoutesTest.prisma;",
  "@/lib/auth": "export const auth = globalThis.__planRoutesTest.auth;",
};
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier in stubs) {
      return {
        url: `data:text/javascript,${encodeURIComponent(stubs[specifier])}`,
        shortCircuit: true,
      };
    }
    return nextResolve(specifier, context);
  },
});
const plans = await import("../app/api/plans/route.ts");
const plan = await import("../app/api/plans/[id]/route.ts");
const retry = await import("../app/api/plans/[id]/retry/route.ts");
const submit = await import("../app/api/plan/submit/route.ts");
hooks.deregister();

const tripForm = {
  name: "Mallory",
  destination: "Lisbon",
  startingLocation: "Zurich",
  travelDates: { start: "2027-05-01", end: "2027-05-05" },
  travelingWith: "solo",
  budget: 1000,
  travelStyle: "comfort",
  userId: "bob",
};
const request = (method, user, body) =>
  new Request("http://localhost:3000/api", {
    method,
    headers: user ? { cookie: `session=${user}` } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
const context = (id) => ({ params: Promise.resolve({ id }) });

// Each call names the plan it touches; "POST /api/plan/submit" creates one.
const calls = {
  "GET /api/plans": (user) => plans.GET(request("GET", user)),
  "GET /api/plans/[id]": (user, id) => plan.GET(request("GET", user), context(id)),
  "DELETE /api/plans/[id]": (user, id) => plan.DELETE(request("DELETE", user), context(id)),
  "POST /api/plans/[id]/retry": (user, id) => retry.POST(request("POST", user), context(id)),
  "POST /api/plan/submit": (user) => submit.POST(request("POST", user, tripForm)),
};

function seed(t, backend = () => Response.json({ success: true })) {
  state.statusWrites = [];
  state.fail = null;
  state.plans = [
    { id: "alices", userId: "alice", name: "Alice", travelDatesEnd: null },
    { id: "bobs", userId: "bob", name: "Bob", travelDatesEnd: null },
    { id: "nobodys", userId: null, name: "Before sign-in existed", travelDatesEnd: null },
  ];
  const backendCalls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    backendCalls.push({ url, headers: new Headers(init.headers) });
    return backend();
  });
  t.mock.method(console, "log", () => {});
  t.mock.method(console, "error", () => {});
  process.env.BACKEND_API_URL = "http://backend.invalid";
  process.env.BACKEND_API_SECRET = "offline-test-secret";
  return backendCalls;
}

test("a caller without a session gets 401 and nothing is read, stored, deleted or started", async (t) => {
  for (const [name, call] of Object.entries(calls)) {
    const backendCalls = seed(t);
    const response = await call(null, "alices");
    assert.equal(response.status, 401, name);
    assert.equal(JSON.stringify(await response.json()).includes("Alice"), false, name);
    assert.deepEqual(state.plans.map((row) => row.id), ["alices", "bobs", "nobodys"], name);
    assert.equal(backendCalls.length, 0, name);
  }
});

test("the plan list holds only the caller's plans, never another user's or an ownerless one", async (t) => {
  seed(t);
  const response = await calls["GET /api/plans"]("alice");
  assert.equal(response.status, 200);
  assert.deepEqual((await response.json()).tripPlans.map((row) => row.id), ["alices"]);
});

test("another user's plan and an ownerless plan answer 404 on read, delete and retry", async (t) => {
  for (const name of ["GET /api/plans/[id]", "DELETE /api/plans/[id]", "POST /api/plans/[id]/retry"]) {
    for (const id of ["bobs", "nobodys"]) {
      const backendCalls = seed(t);
      const response = await calls[name]("alice", id);
      assert.equal(response.status, 404, `${name} ${id}`);
      assert.equal(state.plans.length, 3, `${name} ${id}`);
      assert.equal(backendCalls.length, 0, `${name} ${id}`);
    }
  }
});

test("the owner can read, retry and delete the plan", async (t) => {
  const backendCalls = seed(t);
  const read = await calls["GET /api/plans/[id]"]("alice", "alices");
  assert.equal((await read.json()).tripPlan.id, "alices");
  assert.equal((await calls["POST /api/plans/[id]/retry"]("alice", "alices")).status, 200);
  assert.equal(backendCalls.length, 1);
  assert.equal(backendCalls[0].headers.get("x-backend-secret"), "offline-test-secret");
  assert.equal((await calls["DELETE /api/plans/[id]"]("alice", "alices")).status, 200);
  assert.deepEqual(state.plans.map((row) => row.id), ["bobs", "nobodys"]);
});

test("a submitted plan is stored under the session user, not the user id in the body", async (t) => {
  const backendCalls = seed(t);
  const response = await calls["POST /api/plan/submit"]("alice");
  assert.equal(response.status, 200);
  assert.equal(state.plans.at(-1).userId, "alice");
  assert.equal(backendCalls.length, 1);
  assert.equal(backendCalls[0].url, "http://backend.invalid/api/plan/trigger");
  assert.equal(backendCalls[0].headers.get("x-backend-secret"), "offline-test-secret");
});

test("a retry that fails before the owner check writes nothing to the plan", async (t) => {
  for (const fail of ["session", "owner lookup"]) {
    const backendCalls = seed(t);
    state.fail = fail;
    // Mallory names Bob's plan
    const response = await calls["POST /api/plans/[id]/retry"]("mallory", "bobs");
    assert.equal(response.status, 500, fail);
    assert.deepEqual(state.statusWrites, [], fail);
    assert.equal(backendCalls.length, 0, fail);
  }
});

test("a retry of the caller's own plan that fails after the owner check is marked failed", async (t) => {
  seed(t, () => {
    throw new TypeError("fetch failed");
  });
  const response = await calls["POST /api/plans/[id]/retry"]("alice", "alices");
  assert.equal(response.status, 500);
  assert.deepEqual(state.statusWrites.at(-1), ["update", "alices", "failed"]);
});

test("submit without BACKEND_API_SECRET on the client server stores no plan and names the variable", async (t) => {
  for (const secret of [undefined, ""]) {
    const backendCalls = seed(t);
    if (secret === undefined) delete process.env.BACKEND_API_SECRET;
    else process.env.BACKEND_API_SECRET = secret;
    const response = await calls["POST /api/plan/submit"]("alice");
    assert.equal(response.status, 503, String(secret));
    assert.match((await response.json()).message, /BACKEND_API_SECRET/, String(secret));
    assert.equal(state.plans.length, 3, String(secret));
    assert.equal(backendCalls.length, 0, String(secret));
  }
});

test("a submitted plan the backend does not start is marked failed", async (t) => {
  const refusals = {
    "503, no secret on the backend": () => Response.json({ detail: "No secret" }, { status: 503 }),
    "401, another secret on the backend": () => Response.json({ detail: "Wrong secret" }, { status: 401 }),
    "backend not running": () => {
      throw new TypeError("fetch failed");
    },
  };
  for (const [name, backend] of Object.entries(refusals)) {
    seed(t, backend);
    const response = await calls["POST /api/plan/submit"]("alice");
    assert.equal(response.status, 500, name);
    assert.deepEqual(state.statusWrites, [["upsert", state.plans.at(-1).id, "failed"]], name);
  }
});
