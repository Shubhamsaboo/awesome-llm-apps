import assert from "node:assert/strict";
import test from "node:test";
import { applySimpleUpdate, formatBoardText, resolveNodes, shownBoxIds } from "../src/diagram-engine.mjs";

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

// Redis (id redis) is linked to API and renamed Cache; a new Redis (id redis_2) is added.
const stale = () => run([], { add: [{ label: "Redis" }, { label: "API" }] }, { connect: [{ from: "Redis", to: "API" }] },
  { rename: [{ target: "Redis", label: "Cache" }] }, { add: [{ label: "Redis" }] });

test("a spoken name in any capitals means the box that shows it, not a hidden old id", () => {
  assert.doesNotMatch(formatBoardText(stale()), /\[/, "no id is printed on this board");
  for (const said of ["Redis", "REDIS", "redis", " rEdIs "]) {
    const left = run(stale(), { remove: [said] });
    assert.deepEqual(labels(left), ["Cache", "API"], `remove ${said}`);
    assert.deepEqual(links(left), ["Cache->API"], `remove ${said} keeps Cache's arrow`);
    assert.deepEqual(links(run(stale(), { connect: [{ from: "API", to: said }] })), ["Cache->API", "API->Redis"], `connect API to ${said}`);
    assert.deepEqual(links(run(stale(), { disconnect: [{ from: said, to: "API" }] })), ["Cache->API"], `disconnect ${said}`);
    const red = run(stale(), { style: [{ target: said, color: "#ef4444" }] }).filter((el) => el.strokeColor === "#ef4444");
    assert.deepEqual(labels(red), ["Redis"], `style ${said}`);
    assert.deepEqual(labels(run(stale(), { rename: [{ target: said, label: "Store" }] })), ["Cache", "API", "Store"], `rename ${said}`);
    assert.deepEqual(resolveNodes(said, stale()).map((el) => el.id), ["redis_2"], `resolveNodes ${said}`);
  }
  // The old name still reaches the renamed box once nothing shows it.
  assert.deepEqual(labels(run(stale(), { remove: ["redis"] }, { remove: ["redis"] })), ["API"]);
});

test("a rename that follows another is not caught by a longer label", () => {
  const chain = { rename: [{ target: "Queue", label: "Jobs" }, { target: "Jobs", label: "Tasks" }] };
  assert.deepEqual(labels(run([], { add: [{ label: "Queue" }, { label: "Jobs Pool" }] }, chain)), ["Tasks", "Jobs Pool"]);
  assert.deepEqual(labels(run([], { add: [{ label: "Jobs Pool" }, { label: "Queue" }] }, chain)), ["Jobs Pool", "Tasks"]);
  // Both names on the board before the call: each rename keeps its own box.
  assert.deepEqual(labels(run([], { add: [{ label: "Queue" }, { label: "Jobs" }] }, chain)), ["Jobs", "Tasks"]);
  const three = { rename: [{ target: "A", label: "B" }, { target: "B", label: "C" }, { target: "C", label: "A" }] };
  assert.deepEqual(labels(run([], { add: [{ label: "A" }, { label: "B" }, { label: "C" }] }, three)), ["B", "C", "A"]);
});

test("renames that name a kind of box, not one box, take them in turn", () => {
  const both = { rename: [{ target: "unlabeled", label: "First" }, { target: "unlabeled", label: "Second" }] };
  assert.deepEqual(labels(run([box("n1", "", 0), box("n2", "", 300)], both)).sort(), ["First", "Second"]);
  const twins = { rename: [{ target: "Worker", label: "Email" }, { target: "Worker", label: "SMS" }] };
  assert.deepEqual(labels(run([], { add: [{ label: "Worker" }, { label: "Worker" }] }, twins)), ["Email", "SMS"]);
});

test("a zone rename that follows another is not caught by a longer label", () => {
  const board = [box("a", "Redis", 0), box("b", "Kafka", 300)];
  const zones = run(board, { add_zones: [{ label: "Data", boxes: ["Redis"] }, { label: "Edge layer", boxes: ["Kafka"] }] });
  const chain = { update_zones: [{ target: "Data", label: "Edge" }, { target: "Edge", label: "Core" }] };
  assert.deepEqual(labels(run(zones, chain), "zone").sort(), ["Core", "Edge layer"]);
});

test("a link request cannot name its ends by id fields, and arrows only join boxes", () => {
  const board = () => run([box("api", "API", 0), box("redis", "Redis", 300), box("kafka", "Kafka", 600)],
    { connect: [{ from: "API", to: "Kafka" }] });
  const arrowId = board().find((el) => el.type === "arrow").id;
  const ends = (els) => els.filter((el) => el.type === "arrow").map((el) => `${el.startBinding.elementId}->${el.endBinding.elementId}`);
  assert.deepEqual(ends(board()), ["api->kafka"]);
  assert.deepEqual(ends(run(board(), { connect: [{ from: "API", to: "Redis", fromId: arrowId, toId: "kafka" }] })), ["api->kafka", "api->redis"]);
  assert.deepEqual(ends(run(board(), { connect: [{ from: "API", to: "Redis", fromId: "kafka", toId: "api" }] })), ["api->kafka", "api->redis"]);
  assert.deepEqual(ends(run(board(), { disconnect: [{ from: "API", to: "Redis", fromId: "api", toId: "kafka" }] })), ["api->kafka"]);
  assert.deepEqual(ends(run(board(), { connect: [{ from: arrowId, to: "Redis" }] })), ["api->kafka"], "an arrow is not a box");
});

test("links made while adding a box still use the box that was found", () => {
  // The new box's id equals another box's label: the link must reach the new box.
  const els = run([], { add: [{ label: "Queue" }] }, { rename: [{ target: "Queue", label: "Jobs" }] }, { add: [{ label: "queue_2" }] },
    { add: [{ label: "Queue", from: "Jobs" }] });
  assert.deepEqual(links(els), ["Jobs->Queue"]);
  const mid = run([box("a", "A", 0), box("b", "B", 600)], { connect: [{ from: "A", to: "B" }] }, { add: [{ label: "M", from: "A", to: "B" }] });
  assert.deepEqual(links(mid), ["A->M", "M->B"]);
});

test("the ids a name can reach are the ids the board prints", () => {
  const twins = run([], { add: [{ label: "Cache" }, { label: "Worker" }] }, { rename: [{ target: "Cache", label: "Worker" }] }, { add: [{ label: "Cache" }] });
  assert.match(formatBoardText(twins), /Worker \[cache\].*Worker \[worker\].*Cache \(/);
  // Printed id, written as printed.
  assert.deepEqual(run(twins, { remove: ["cache"] }).map((el) => el.id), ["worker", "cache_2"]);
  // The label, as shown or shouted.
  assert.deepEqual(run(twins, { remove: ["Cache"] }).map((el) => el.id), ["cache", "worker"]);
  assert.deepEqual(run(twins, { remove: ["CACHE"] }).map((el) => el.id), ["cache", "worker"]);
  const multi = [box("x", "API\nv2", 0), box("y", " api / V2 ", 300), box("z", "  ", 600)];
  assert.deepEqual(shownBoxIds(multi), new Set(["x", "y", "z"]));
  assert.match(formatBoardText(multi), /\[x\].*\[y\].*\[z\]/);
  for (const id of ["x", "y", "z"]) assert.deepEqual(resolveNodes(id, multi).map((el) => el.id), [id]);
});

test("printed ids survive a rename earlier in the same update", () => {
  const twins = [box("cache", "Worker", 0), box("worker", "Worker", 300), box("cache_2", "Cache", 600)];
  const result = run(twins, { rename: [{ target: "worker", label: "Queue" }], style: [{ target: "cache", color: "#ef4444" }] });
  assert.deepEqual(result.filter((el) => el.strokeColor === "#ef4444").map((el) => el.id), ["cache"]);
});

test("remove this still honors selection and pointer when a box is named This", () => {
  const els = [...board(), box("this", "This", 900)];
  const remove = (selectedIds) => applySimpleUpdate(els, { remove: ["this"] }, { selectedIds, pointerId: "ab" }).elements.map((e) => e.id);
  assert.deepEqual(remove(new Set()), ["a", "b", "c", "this"]);
  assert.deepEqual(remove(new Set(["b"])), ["a", "c", "this"]);
});
