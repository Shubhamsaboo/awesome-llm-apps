import assert from "node:assert/strict";
import test from "node:test";
import { applySimpleUpdate, formatBoardText } from "../src/diagram-engine.mjs";

const box = (id, text, x) => ({ id, type: "rectangle", text, x, y: 0, width: 160, height: 70 });
const board = () => [
  box("a", "Redis", 0),
  box("b", "Postgres", 300),
  box("c", "Kafka", 600),
  { id: "ab", type: "arrow", points: [[0, 0], [140, 0]], x: 160, y: 35, startBinding: { elementId: "a" }, endBinding: { elementId: "b" } },
];
const left = (target, opts) => applySimpleUpdate(board(), { remove: [target] }, opts).elements.map((el) => el.id);

test("remove this: falls back to the box or arrow under the pointer", () => {
  assert.deepEqual(left("this", { selectedIds: new Set(), pointerId: "c" }), ["a", "b", "ab"]);
  assert.deepEqual(left("this", { selectedIds: new Set(), pointerId: "ab" }), ["a", "b", "c"]);
  assert.deepEqual(left("this", { selectedIds: new Set(), pointerId: null }), ["a", "b", "c", "ab"]);
});

test("remove this: a clicked box or arrow wins over the pointer", () => {
  assert.deepEqual(left("this", { selectedIds: new Set(["a"]), pointerId: "c" }), ["b", "c"]);
  assert.deepEqual(left("this", { selectedIds: new Set(["ab"]), pointerId: "c" }), ["a", "b", "c"]);
});

test("remove selected: never uses the pointer", () => {
  assert.deepEqual(left("selected", { selectedIds: new Set(), pointerId: "c" }), ["a", "b", "c", "ab"]);
});

const run = (elements, ...steps) => steps.reduce((els, step) => applySimpleUpdate(els, step).elements, elements);
const labels = (els, type = "rectangle") => els.filter((el) => el.type === type).map((el) => el.text);
const links = (els) => els.filter((el) => el.type === "arrow")
  .map((el) => [el.startBinding, el.endBinding].map((end) => els.find((box) => box.id === end.elementId).text).join("->"));
// "Queue" (id queue) becomes "Jobs", then a new "Queue" (id queue_2) is added.
const renamed = () => run([], { add: [{ label: "Queue" }] }, { rename: [{ target: "Queue", label: "Jobs" }] }, { add: [{ label: "Queue" }] });

test("a name means the box that shows it now, not a renamed box that used to", () => {
  assert.deepEqual(labels(run(renamed(), { remove: ["Queue"] })), ["Jobs"]);
  assert.deepEqual(labels(run(renamed(), { rename: [{ target: "Queue", label: "Queue\nretries" }] }, { remove: ["Queue"] })), ["Jobs"]);
});

test("a box added from a renamed box links to that box", () => {
  assert.deepEqual(links(run(renamed(), { add: [{ label: "Worker", from: "Jobs" }] })), ["Jobs->Worker"]);
});

test("two boxes can swap names in one call", () => {
  for (const [a, b] of [["Queue", "Cache"], ["API Gateway", "Load Balancer"]]) {
    const swap = { rename: [{ target: a, label: b }, { target: b, label: a }] };
    assert.deepEqual(labels(run([], { add: [{ label: a }, { label: b }] }, swap)), [b, a]);
  }
});

test("a rename can follow another one in the same call", () => {
  const chain = { rename: [{ target: "Queue", label: "Jobs" }, { target: "Jobs", label: "Tasks" }] };
  assert.deepEqual(labels(run([], { add: [{ label: "Queue" }] }, chain)), ["Tasks"]);
});

test("after a rename, the old name still means that box for the rest of the call", () => {
  const red = (els) => els.filter((el) => el.strokeColor === "#ef4444").map((el) => el.text);
  const edit = (names, target, label) => run([], { add: names.map((name) => ({ label: name })) },
    { rename: [{ target, label }], style: [{ target, color: "#ef4444" }] });
  assert.deepEqual(red(edit(["API Gateway", "API"], "API", "Backend")), ["Backend"]);
  assert.deepEqual(red(edit(["Load Balancer", "Load Balancer Pool"], "Load Balancer", "Edge")), ["Edge"]);
  assert.deepEqual(red(edit(["Worker", "Worker"], "worker", "Email Worker")), ["Email Worker"]);
});

test("an old name never beats a label, in any case or as part of a longer label", () => {
  const make = (first, now, next) => run([], { add: [{ label: first }] }, { rename: [{ target: first, label: now }] }, { add: [{ label: next }] });
  assert.deepEqual(labels(run(make("redis", "cache", "redis"), { remove: ["redis"] })), ["cache"]);
  assert.deepEqual(labels(run(make("Queue", "Jobs", "Message Queue"), { remove: ["Queue"] })), ["Jobs"]);
  assert.deepEqual(links(run(make("redis", "cache", "redis"), { add: [{ label: "api", from: "cache", to: "redis" }] })), ["cache->api", "api->redis"]);
});

test("an id finds the box the board shows it for", () => {
  const twins = run([], { add: [{ label: "Cache" }, { label: "Worker" }] }, { rename: [{ target: "Cache", label: "Worker" }] });
  assert.match(formatBoardText(twins), /Worker \[cache\].*Worker \[worker\]/);
  assert.deepEqual(run(twins, { remove: ["cache"] }).map((el) => el.id), ["worker"]);
  assert.deepEqual(run(twins, { remove: ["worker"] }).map((el) => el.id), ["cache"]);
  // The shown id still means its box when another box carries that word as its label.
  assert.deepEqual(run(twins, { add: [{ label: "Cache" }] }, { remove: ["cache"] }).map((el) => el.id), ["worker", "cache_2"]);
  assert.deepEqual(run(twins, { add: [{ label: "cache" }] }, { remove: ["cache"] }).map((el) => el.id), ["cache", "worker"]);
  assert.deepEqual(run([box("worker_2", "Worker", 0), box("worker", "Worker", 300)], { remove: ["Worker"] }).map((el) => el.id), ["worker_2"]);
  assert.deepEqual(run([box("queue", "", 0), box("queue_2", "Queue", 300)], { remove: ["queue"] }).map((el) => el.id), ["queue_2"]);
  assert.deepEqual(run([...board(), box("node_9", "", 900)], { remove: ["node_9"] }).map((el) => el.id), ["a", "b", "c", "ab"]);
});

test("a name that differs only in punctuation beats a longer label", () => {
  assert.deepEqual(labels(run([], { add: [{ label: "API Gateway" }, { label: "API!" }] }, { remove: ["API"] })), ["API Gateway"]);
});

test("an old name still works when nothing shows it", () => {
  assert.deepEqual(labels(run([], { add: [{ label: "Queue" }, { label: "API" }] }, { rename: [{ target: "Queue", label: "Jobs" }] }, { remove: ["Queue"] })), ["API"]);
});

test("a zone name means the zone that shows it now", () => {
  const zones = run(board(), { add_zones: [{ label: "Data", boxes: ["Redis"] }] }, { update_zones: [{ target: "Data", label: "Storage" }] },
    { add_zones: [{ label: "Data", boxes: ["Kafka"] }] });
  assert.deepEqual(labels(run(zones, { remove_zones: ["Data"] }), "zone"), ["Storage"]);
  const swap = { update_zones: [{ target: "Edge", label: "Data" }, { target: "Data", label: "Edge" }] };
  const two = run(board(), { add_zones: [{ label: "Data", boxes: ["Redis"] }, { label: "Edge", boxes: ["Kafka"] }] });
  assert.deepEqual(labels(run(two, swap), "zone"), labels(two, "zone").reverse());
  const layer = run(board(), { add_zones: [{ label: "Data", boxes: ["Redis"] }, { label: "Data layer", boxes: ["Kafka"] }] },
    { update_zones: [{ target: "Data", label: "Storage" }] }, { remove_zones: ["Data"] });
  assert.deepEqual(labels(layer, "zone"), ["Storage"]);
});
