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
