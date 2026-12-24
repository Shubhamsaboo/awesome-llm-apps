import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { metrics, phase, newLocalRun, snapshot, validRun } from "../static/replay.mjs";

const run = JSON.parse(readFileSync(new URL("../static/sample.json", import.meta.url)));

test("recording and aggregate numbers agree", () => {
  assert.ok(validRun(run));
  assert.equal(new Set(run.agents).size, 100);
  assert.equal(run.workers, 20);
  assert.equal(run.turns.length, 110);
  const { median, moved, followups } = metrics(run);
  assert.equal(median.toFixed(2), "0.44");
  assert.deepEqual([moved, followups], [8, 10]);
  const end = snapshot(run, run.elapsed);
  assert.deepEqual([end.done, end.busy, end.queued], [110, 0, 0]);
});

test("no double assignment at any worker boundary", () => {
  for (const t of run.turns) {
    assert.ok(
      t.queued <= t.start &&
        t.start <= t.assigned &&
        t.assigned <= t.tool &&
        t.tool <= t.end &&
        t.end <= t.released,
    );
    const expected = run.turns.filter((other) => other.assigned <= t.assigned && t.assigned < other.released);
    const frame = snapshot(run, t.assigned);
    assert.equal(frame.busy, expected.length);
    assert.equal(new Set(expected.map((x) => x.agent)).size, expected.length);
    assert.equal(frame.slots[t.worker - 1], t);
  }
});

test("the file follows Sofia, not the agent who took her first worker", () => {
  const sofia = run.agents.indexOf("Sofia") + 1;
  const [first, next] = run.turns.filter((t) => t.agent === sofia);
  assert.deepEqual([first.worker, next.worker], [11, 16]);
  assert.equal(first.file, next.file);
  assert.deepEqual(next.counts, [1, 3, 2, 1, 4]);
  assert.equal(phase([first, next], next.assigned), "resumed");
  assert.equal(phase([first, next], next.tool), "read");
  assert.equal(phase([first, next], next.end), "result");
  const { slots } = snapshot(run, next.end);
  assert.equal(run.agents[slots[10].agent - 1], "Daniel");
  assert.equal(slots[15], next);
  assert.equal(snapshot(run, next.released).slots[15], null);
});

test("only a new running driver takes over the recorded replay", () => {
  const running = { status: "running", workers: 5, elapsed: 10 };
  const complete = { ...running, status: "complete" };
  assert.equal(newLocalRun(null, complete), false);
  assert.equal(newLocalRun(null, running), true);
  assert.equal(newLocalRun(complete, running), true);
  assert.equal(newLocalRun(running, { ...running, elapsed: 11 }), false);
  assert.equal(newLocalRun(running, { ...running, elapsed: 0 }), true);
  assert.equal(newLocalRun(running, complete), false);
});

test("live data may be pending, assigned or failed without an answer", () => {
  const turn = { agent: 1, start: 0, file: "signup_clean.csv", turn: 1 };
  const live = { agents: ["Agent 001"], workers: 2, elapsed: 2, status: "running", turns: [turn] };
  assert.ok(validRun(live));
  assert.equal(snapshot(live, 0).busy, 0);
  Object.assign(turn, { worker: 1, assigned: 1 });
  assert.equal(snapshot(live, 1).busy, 1);
  turn.released = 2;
  live.status = "failed";
  assert.deepEqual([snapshot(live, 2).busy, snapshot(live, 2).done], [0, 0]);
  assert.equal(metrics(live).median, null);
  assert.equal(phase([turn], 2), "failed");
  assert.equal(
    phase(
      [
        { start: 0, end: 1 },
        { start: 2, assigned: 3, released: 4 },
      ],
      4,
    ),
    "failed",
  );
  turn.worker = 3;
  assert.ok(!validRun(live));
});
