import assert from "node:assert/strict";
import test from "node:test";
import { applySimpleUpdate } from "../src/diagram-engine.mjs";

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
  const swap = { rename: [{ target: "Queue", label: "Cache" }, { target: "Cache", label: "Queue" }] };
  assert.deepEqual(labels(run([], { add: [{ label: "Queue" }, { label: "Cache" }] }, swap)), ["Cache", "Queue"]);
});

test("an id still finds its box", () => {
  assert.deepEqual(labels(run(renamed(), { remove: ["queue"] })), ["Queue"]);
  assert.deepEqual(labels(run(renamed(), { rename: [{ target: "Queue", label: "Topic" }] }, { remove: ["Queue"] })), ["Topic"]);
});

test("a zone name means the zone that shows it now", () => {
  const zones = run(board(), { add_zones: [{ label: "Data", boxes: ["Redis"] }] }, { update_zones: [{ target: "Data", label: "Storage" }] },
    { add_zones: [{ label: "Data", boxes: ["Kafka"] }] });
  assert.deepEqual(labels(run(zones, { remove_zones: ["Data"] }), "zone"), ["Storage"]);
  const swap = { update_zones: [{ target: "Edge", label: "Data" }, { target: "Data", label: "Edge" }] };
  const two = run(board(), { add_zones: [{ label: "Data", boxes: ["Redis"] }, { label: "Edge", boxes: ["Kafka"] }] });
  assert.deepEqual(labels(run(two, swap), "zone"), labels(two, "zone").reverse());
});
