// A route may only record "could not start" while no newer generation attempt
// owns the trip. The routes and lib/plan-attempts.ts are real; the database is
// an in-memory stand-in that records every statement in order.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { newestAttempt, recordStartFailure } from "../lib/plan-attempts.ts";

const db = {
  log: [], tasks: [], status: null, trip: null, broken: false, inTransaction: false,
  reset() {
    Object.assign(this, { log: [], tasks: [], status: null, broken: false, inTransaction: false,
      trip: { id: "trip", name: "x", destination: "y", startingLocation: "z", status: null, output: null } });
  },
  /** What the backend does when it accepts a trigger: one task, status reset. */
  backendAccepts(tripPlanId = "trip") {
    const id = this.tasks.length + 1;
    this.tasks.push({ id, trip_plan_id: tripPlanId, status: "queued" });
    if (tripPlanId === "trip") this.status = { tripPlanId, status: "processing", currentStep: "Queued for planning", error: null, completedAt: null };
    return id;
  },
  /** The backend records how an attempt ended; a failed one also fails the trip. */
  backendFinishes(id, taskStatus = "error") {
    this.tasks.find((t) => t.id === id).status = taskStatus;
    if (taskStatus === "error") this.status = { ...this.status, status: "failed", error: "insufficient credits" };
  },
  plan_tasks: {
    async aggregate(q) {
      db.log.push(`newest attempt${db.inTransaction ? " (locked)" : ""}`);
      const ids = db.tasks.filter((t) => t.trip_plan_id === q.where.trip_plan_id).map((t) => t.id);
      assert.deepEqual(q._max, { id: true });
      return { _max: { id: ids.length ? Math.max(...ids) : null } };
    },
    async findFirst(q) {
      assert.ok(db.inTransaction, "the newest attempt must be read under the locks");
      db.log.push("newest attempt (locked)");
      assert.deepEqual(q.orderBy, { id: "desc" });
      assert.deepEqual(q.select, { id: true, status: true });
      const mine = db.tasks.filter((t) => t.trip_plan_id === q.where.trip_plan_id);
      const newest = mine.sort((a, b) => b.id - a.id)[0];
      return newest ? { id: newest.id, status: newest.status } : null;
    },
  },
  tripPlanStatus: {
    async findUnique(q) { db.log.push("read status"); return q.where.tripPlanId === "trip" ? db.status : null; },
    async upsert(q) {
      assert.ok(db.inTransaction, "status must only be written inside the locked transaction");
      db.log.push(`write ${q.update.status}`);
      db.status = db.status ? { ...db.status, ...q.update } : { ...q.create };
    },
  },
  tripPlan: {
    async findUnique() { return db.trip; },
    async create() { return { id: "trip" }; },
  },
  async $queryRaw(strings, ...values) {
    assert.ok(db.inTransaction, "locks must be taken inside the transaction");
    db.log.push(`sql ${strings.join("?").replace(/\s+/g, " ")} [${values}]`);
    return [];
  },
  async $transaction(run) {
    if (db.broken) throw new Error("database unavailable");
    assert.equal(db.inTransaction, false);
    db.inTransaction = true;
    const before = structuredClone(db.status);
    try {
      return await run(db);
    } catch (error) {
      db.status = before;   // rolled back
      throw error;
    } finally {
      db.inTransaction = false;
    }
  },
};
globalThis.fakeDb = db;
globalThis.session = () => ({ user: { id: "alice" } });
const sources = new Map([
  ["@/lib/prisma", "export const prisma=globalThis.fakeDb"],
  ["@/lib/auth", "export const auth={api:{getSession:globalThis.session}}"],
  ["next/server", "export const NextRequest=Request,NextResponse=Response"],
]);
const hooks = registerHooks({ resolve(id, ctx, next) {
  if (id === "@/lib/plan-attempts") return { url: new URL("../lib/plan-attempts.ts", import.meta.url).href, shortCircuit: true };
  if (sources.has(id)) return { url: "data:text/javascript," + encodeURIComponent(sources.get(id)), shortCircuit: true };
  return next(id, ctx);
} });
const retry = await import("../app/api/plans/[id]/retry/route.ts");
const submit = await import("../app/api/plan/submit/route.ts");
hooks.deregister();

const LOCKS = [
  'sql SELECT "id" FROM "trip_plan" WHERE "id" = ? FOR NO KEY UPDATE [trip]',
  'sql SELECT "id" FROM "trip_plan_status" WHERE "tripPlanId" = ? FOR UPDATE [trip]',
  "newest attempt (locked)",
];
const ctx = { params: Promise.resolve({ id: "trip" }) };
const req = { headers: new Headers(), json: async () => ({ name: "x", destination: "y", startingLocation: "z", travelDates: { start: "today" } }) };
const routes = { retry: () => retry.POST(req, ctx), submit: () => submit.POST(req) };
const writes = () => db.log.filter((entry) => entry.startsWith("write"));

beforeEach(() => {
  db.reset();
  process.env.BACKEND_API_SECRET = "fixture";
  process.env.BACKEND_API_URL = "https://planner.invalid";
});

test("a failure is recorded only after both locks and the attempt check", async () => {
  assert.equal(await recordStartFailure(db, "trip", null), true);
  assert.deepEqual(db.log, [...LOCKS, "read status", "write failed"]);
  assert.equal(db.status.status, "failed");
  assert.equal(db.status.currentStep, "Could not start planning");
  assert.match(db.status.error, /did not accept/);
  assert.ok(db.status.completedAt instanceof Date);
});

test("a newer accepted attempt keeps its status", async () => {
  const seen = db.backendAccepts();
  db.backendFinishes(seen);
  db.backendAccepts();
  assert.equal(await recordStartFailure(db, "trip", seen), false);
  assert.deepEqual(db.log, LOCKS);
  assert.deepEqual([db.status.status, db.status.error], ["processing", null]);
});

test("the first accepted attempt of a new trip keeps its status", async () => {
  db.backendAccepts();
  assert.equal(await recordStartFailure(db, "trip", null), false);
  assert.equal(db.status.status, "processing");
  assert.deepEqual(writes(), []);
});

test("attempts for other trips do not count", async () => {
  db.backendAccepts("other-trip");
  assert.equal(await newestAttempt(db, "trip"), null);
  assert.equal(await newestAttempt(db, "other-trip"), 1);
  assert.equal(await recordStartFailure(db, "trip", null), true);
});

test("a completed plan is never marked failed", async () => {
  const seen = db.backendAccepts();
  db.backendFinishes(seen, "success");
  db.status = { ...db.status, status: "completed" };
  assert.equal(await recordStartFailure(db, "trip", seen), false);
  assert.equal(db.status.status, "completed");
  assert.deepEqual(writes(), []);
});

test("a finished attempt that was not replaced is marked failed", async () => {
  for (const taskStatus of ["error", "success"]) {
    for (const status of ["pending", "processing", "failed"]) {
      db.reset();
      const seen = db.backendAccepts();
      db.backendFinishes(seen, taskStatus);
      db.status = { ...db.status, status, error: "old error" };
      assert.equal(await recordStartFailure(db, "trip", seen), true, `${taskStatus}/${status}`);
      assert.deepEqual([db.status.status, db.status.currentStep], ["failed", "Could not start planning"]);
      assert.notEqual(db.status.error, "old error");
    }
  }
});

test("an attempt that is still queued or running keeps its status", async () => {
  for (const taskStatus of ["queued", "in_progress"]) {
    db.reset();
    const seen = db.backendAccepts();
    db.tasks[0].status = taskStatus;
    db.status = { ...db.status, currentStep: "Researching the destination" };
    const before = structuredClone(db.status);
    assert.equal(await recordStartFailure(db, "trip", seen), false, taskStatus);
    assert.deepEqual(db.log, LOCKS);
    assert.deepEqual(db.status, before);
  }
});

test("only the trip's own newest attempt decides whether one is active", async () => {
  const first = db.backendAccepts();
  db.backendFinishes(first);
  const seen = db.backendAccepts();
  db.backendFinishes(seen);
  db.tasks[0].status = "in_progress";   // an older row that was never closed
  db.backendAccepts("other-trip");      // another trip is generating
  assert.equal(await recordStartFailure(db, "trip", seen), true);
  assert.equal(db.status.currentStep, "Could not start planning");
});

test("a retry from a second tab that is rejected leaves the running plan alone", async (t) => {
  // Tab A's attempt is running; tab B retries the same trip.
  db.backendAccepts();
  db.tasks[0].status = "in_progress";
  db.status = { ...db.status, currentStep: "Researching the destination" };
  for (const failure of [async () => new Response("", { status: 503 }), async () => { throw new TypeError("fetch failed"); }]) {
    db.log.length = 0;
    const send = t.mock.method(globalThis, "fetch", failure);
    assert.equal((await routes.retry()).status, 500);
    assert.deepEqual(writes(), []);
    assert.deepEqual([db.status.status, db.status.currentStep, db.status.error],
      ["processing", "Researching the destination", null]);
    send.mock.restore();
  }
});

test("a rejected retry of a failed plan records the failed start", async (t) => {
  const seen = db.backendAccepts();
  db.backendFinishes(seen);
  t.mock.method(globalThis, "fetch", async () => new Response("", { status: 503 }));
  assert.equal((await routes.retry()).status, 500);
  assert.deepEqual([db.status.status, db.status.currentStep], ["failed", "Could not start planning"]);
  assert.match(db.status.error, /did not accept/);
});

test("retry does not touch the status when the backend accepts it", async (t) => {
  db.backendFinishes(db.backendAccepts());
  t.mock.method(globalThis, "fetch", async () => { db.backendAccepts(); return Response.json({ success: true }); });
  assert.equal((await routes.retry()).status, 200);
  assert.deepEqual(db.log, ["newest attempt"]);
  assert.deepEqual([db.status.status, db.status.error], ["processing", null]);
});

test("a rejected or unreachable backend marks the trip failed", async (t) => {
  for (const route of ["retry", "submit"]) {
    for (const failure of [async () => new Response("", { status: 503 }), async () => { throw new TypeError("fetch failed"); }]) {
      db.reset();
      const send = t.mock.method(globalThis, "fetch", failure);
      assert.equal((await routes[route]()).status, 500);
      assert.equal(db.status.status, "failed", route);
      assert.deepEqual(db.log.slice(-5), [...LOCKS, "read status", "write failed"]);
      send.mock.restore();
    }
  }
});

test("a request that times out after the backend accepted it leaves the attempt running", async (t) => {
  for (const route of ["retry", "submit"]) {
    db.reset();
    t.mock.method(globalThis, "fetch", async () => {
      db.backendAccepts();
      throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
    });
    assert.equal((await routes[route]()).status, 500);
    assert.deepEqual(writes(), [], route);
    assert.deepEqual([db.status.status, db.status.currentStep], ["processing", "Queued for planning"]);
  }
});

test("an earlier retry that fails after a newer retry completed cannot fail the trip", async (t) => {
  db.backendFinishes(db.backendAccepts());
  t.mock.method(globalThis, "fetch", async () => {
    // While this request is still waiting, a second retry is accepted and finishes.
    db.backendFinishes(db.backendAccepts(), "success");
    db.status = { ...db.status, status: "completed", currentStep: "Plan generated and saved" };
    throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
  });
  assert.equal((await routes.retry()).status, 500);
  assert.deepEqual([db.status.status, db.status.error], ["completed", null]);
  assert.deepEqual(writes(), []);
});

test("retrying a completed plan with the backend down keeps the plan", async (t) => {
  db.backendFinishes(db.backendAccepts(), "success");
  db.status = { ...db.status, status: "completed" };
  t.mock.method(globalThis, "fetch", async () => { throw new TypeError("fetch failed"); });
  assert.equal((await routes.retry()).status, 500);
  assert.equal(db.status.status, "completed");
});

test("a database failure while recording still answers the request", async (t) => {
  for (const route of ["retry", "submit"]) {
    db.reset();
    t.mock.method(globalThis, "fetch", async () => { db.broken = true; return new Response("", { status: 503 }); });
    const logged = t.mock.method(console, "error", () => {});
    assert.equal((await routes[route]()).status, 500);
    assert.equal(logged.mock.calls.length, 1);
    assert.equal(db.status, null);
    logged.mock.restore();
  }
});
