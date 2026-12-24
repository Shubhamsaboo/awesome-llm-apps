import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { metrics, phase, Practice, previewRun, snapshot, validRun } from "../static/replay.mjs";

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

test("the same actor resumes on another worker after its slot is reused", () => {
  const demo = new Practice();
  assert.equal(demo.slots.filter(Boolean).length, 0);
  demo.send(1);
  demo.send(1);
  assert.deepEqual(demo.slots, [1, null, null, null, null]);
  demo.release(0);
  demo.send(6);
  demo.send(1);
  assert.deepEqual(demo.slots, [6, 1, null, null, null]);
  assert.equal(demo.saved.get(1), 0);
  assert.equal(demo.moved, 1);
});

test("a full pool queues each actor once and admits the next on release", () => {
  const demo = new Practice();
  for (let id = 1; id <= 7; id++) demo.send(id);
  demo.send(6);
  assert.deepEqual(demo.queue, [6, 7]);
  demo.release(2);
  assert.deepEqual(demo.slots, [1, 2, 6, 4, 5]);
  assert.deepEqual(demo.queue, [7]);
});

test("the interactive preview fills all five slots and counts handoffs as they finish", () => {
  const preview = previewRun();
  assert.ok(validRun(preview));
  assert.equal(preview.model, "simulation");
  assert.equal(preview.agents.length, 20);
  for (const time of [4, 14, 24, 34]) assert.equal(snapshot(preview, time).busy, 5);
  assert.equal(snapshot(preview, 24).done, 10);
  assert.equal(metrics(preview, 24).moved, 0);
  assert.equal(metrics(preview).moved, 2);
  assert.equal(snapshot(preview, preview.elapsed).done, 22);
  assert.equal(snapshot(preview, preview.elapsed).busy, 0);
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
